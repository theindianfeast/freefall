"""One authenticated, loopback-only brain per Windows desktop task."""

import asyncio
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import threading
from pathlib import Path

from websockets.asyncio.server import serve

from .config import Config
from .redact import redact
from .server import Hub, Session


def notify(kind, value):
    try:
        print(json.dumps({"kind": kind, "value": value}), flush=True)
    except OSError:
        pass  # the UI exited; stdin EOF will stop the client


class DesktopSession(Session):
    async def emit(self, kind, **data):
        await super().emit(kind, **data)
        if kind == "say":
            notify("reply", redact(data["text"]))
        elif kind == "computer.label.updated":
            notify("status", data["label"])
        elif kind == "error":
            notify("error", redact(data["message"]))
        elif kind == "task.updated" and data.get("state") == "done" and data.get("notes"):
            notify("detail", redact(str(data["notes"])))


class DesktopHub(Hub):
    session_type = DesktopSession

    def __init__(self, cfg):
        super().__init__(cfg)
        self.token = secrets.token_hex(32)
        self.connected = asyncio.Event()

    async def websocket(self, ws):
        headers = ws.request.headers.get_all("Authorization")
        if (
            self.connected.is_set()
            or len(headers) != 1
            or not hmac.compare_digest(headers[0].encode(), self.token.encode())
        ):
            await ws.close(1008, "Unauthorized")
            return
        self.connected.set()
        await super().websocket(ws)


def configure(request):
    vendor = request["vendor"]
    mode = request["mode"]
    model = request["model"].strip()
    app = request["app"].strip()
    if vendor not in {"fake", "openai", "anthropic", "gemini", "openrouter"}:
        raise ValueError("Select a provider.")
    if mode not in {"dry-run", "guide", "background", "drive"}:
        raise ValueError("Select a mode.")
    if vendor == "fake" and (model != "demo" or mode != "dry-run"):
        raise ValueError("Demo supports Dry run only.")
    if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,200}", model):
        raise ValueError("Enter the provider's model ID.")
    if not request["text"].strip() or len(request["text"]) > 8000:
        raise ValueError("Enter a task of up to 8000 characters.")
    if mode in {"background", "drive"} and not app:
        raise ValueError("Select a private application for actions.")
    if app and not re.fullmatch(r"[\w. -]{1,128}", app):
        raise ValueError("Use an executable name without a path.")
    if vendor != "fake" and not request.get("key", "").strip():
        raise ValueError("Save an API key for this provider first.")
    return Config(provider=f"{vendor}:{model}", decider="local", app_notes=False, confirmations=True)


async def points(stream):
    while line := await stream.readline():
        if line.strip() == b"STOPPED":
            notify("stopped", "Stopped by user")
        fields = line.split()
        if len(fields) == 3 and fields[0] == b"POINT":
            notify("point", [float(fields[1]), float(fields[2])])


async def run(request, client, stop, smoke=False):
    cfg = configure(request)
    hub = DesktopHub(cfg)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "PATH", "LANG"}
    }
    env["FREEFALL_SESSION"] = hub.token
    env["FREEFALL_REQUEST"] = request["text"]
    if request["vendor"] != "fake":
        os.environ["FREEFALL_DESKTOP_KEY"] = request["key"]
        cfg.set_key_env(request["vendor"], "FREEFALL_DESKTOP_KEY")
    async with serve(hub.websocket, "127.0.0.1", 0, origins=[None], max_size=8 << 20, close_timeout=2) as server:
        port = server.sockets[0].getsockname()[1]
        args = ["--desktop", str(port), request["mode"], request["app"].strip()]
        if smoke:
            args = ["--fake", "--brain", f"ws://127.0.0.1:{port}/v1/session", "--text", "demo"]
        proc = await asyncio.create_subprocess_exec(
            str(client),
            *args,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        finished = asyncio.create_task(proc.wait())
        cancel = asyncio.create_task(stop.wait())
        output = asyncio.create_task(points(proc.stdout))
        errors = asyncio.create_task(proc.stderr.read())
        try:
            done, _ = await asyncio.wait([finished, cancel], timeout=210, return_when=asyncio.FIRST_COMPLETED)
            if finished not in done:
                notify("status", "Stopping" if cancel in done else "Timed out")
                return 2
            await output
            if proc.returncode:
                notify("error", redact((await errors).decode(errors="replace").strip()[:500]) or "Client failed")
            return proc.returncode
        finally:
            # EOF trips the same release path as losing the keyboard hooks.
            proc.stdin.close()
            cancel.cancel()
            server.close()
            await finished
            await asyncio.gather(output, errors, return_exceptions=True)


async def main():
    request = json.loads(sys.stdin.buffer.readline().decode("utf-8-sig"))
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()

    def watch():
        # Read the raw handle so interpreter shutdown never waits on a buffered reader lock.
        os.read(0, 1)
        if not loop.is_closed():
            loop.call_soon_threadsafe(stop.set)

    threading.Thread(target=watch, daemon=True).start()
    client = Path(sys.executable).parents[2] / "bin" / "freefall-windows.exe"
    return await run(request, client, stop, sys.argv[1:] == ["--smoke"])


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except ValueError as exc:
        notify("error", redact(str(exc)))
        sys.exit(1)
    except Exception:
        notify("error", "Could not start or connect to Freefall. Check the installation.")
        sys.exit(1)
