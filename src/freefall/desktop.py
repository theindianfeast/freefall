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
from io import BytesIO
from pathlib import Path

from websockets.asyncio.server import serve

from .config import Config
from .providers import Frame, Message, get_provider
from .redact import redact
from .server import Hub, Session


def notify(kind, value):
    try:
        print(json.dumps({"kind": kind, "value": value}), flush=True)
    except OSError:
        pass  # the UI exited; stdin EOF will stop the client


def diagnostic(error):
    """Only fixed strings may enter the Windows diagnostic log. Bodies can echo private input."""
    text = str(error).lower()
    if any(
        x in text
        for x in (
            "api key not valid",
            "api_key_invalid",
            "api key expired",
            "unauthenticated",
            "http 401",
            "invalid_api_key",
        )
    ):
        return "Authentication failed. Replace the API key for this provider and test again."
    if "http 403" in text or "permission_denied" in text:
        return "Access denied (403). Check API key restrictions, project permissions and region."
    if "http 429" in text or "resource_exhausted" in text or "quota" in text:
        return "Quota or rate limit reached (429). Check project limits and free-tier availability before retrying."
    if any(x in text for x in ("http 404", "not_found", "model_not_found", "not supported", "unsupported model")):
        return "Model unavailable or unsupported. Check the model ID and choose a model with image input and streaming."
    if "http 400" in text or "invalid_argument" in text:
        return "Request rejected (400). Check the model ID, image support and API key."
    if "http 5" in text or "unavailable" in text:
        return "Provider service unavailable. Retry later."
    if "timeout" in text or "timed out" in text:
        return "Connection timed out. Check connectivity and retry."
    if "certificate" in text or "ssl" in text:
        return "TLS verification failed. Check the system clock, certificates and network proxy."
    if any(
        x in text for x in ("connecterror", "networkerror", "proxyerror", "readerror", "protocolerror", "writeerror")
    ):
        return "Network error. Check connectivity, DNS, firewall and proxy settings."
    if "no frames captured" in text:
        return "No screen frames received. Check the capture target and Windows permissions."
    return "Task or provider request failed. Test the connection in Settings and check the capture target."


class DesktopSession(Session):
    async def emit(self, kind, **data):
        if kind == "error":
            # Report before writing to a client which may already have disconnected.
            message = {
                "timeout": "Task exceeded its time limit.",
                "max_turns": "Task reached the turn limit.",
                "stuck": "The same actions kept repeating.",
                "stopped": "Task stopped by a safety or user control.",
                "unverified": "Task ended without verification.",
            }.get(data["code"], diagnostic(data["message"]))
            notify("error", message)
            data["message"] = message
        await super().emit(kind, **data)
        if kind == "say":
            notify("reply", redact(data["text"]))
        elif kind == "computer.label.updated":
            notify("status", data["label"])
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


class SettingsError(ValueError):
    pass


def configure(request):
    vendor = request["vendor"]
    mode = request["mode"]
    model = request["model"].strip()
    app = request["app"].strip()
    if vendor not in {"fake", "openai", "anthropic", "gemini", "openrouter"}:
        raise SettingsError("Select a provider.")
    if mode not in {"dry-run", "guide", "background", "drive"}:
        raise SettingsError("Select a mode.")
    if vendor == "fake" and (model != "demo" or mode != "dry-run"):
        raise SettingsError("Demo supports Dry run only.")
    if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,200}", model):
        raise SettingsError("Enter the provider's model ID.")
    if vendor == "gemini" and not re.fullmatch(r"(?:models/)?[A-Za-z0-9][A-Za-z0-9._-]*", model):
        raise SettingsError("Use a Gemini model ID without a provider prefix or URL.")
    if not request["text"].strip() or len(request["text"]) > 8000:
        raise SettingsError("Enter a task of up to 8000 characters.")
    if mode in {"background", "drive"} and not app:
        raise SettingsError("Select a private application for actions.")
    if app and not re.fullmatch(r"[\w. -]{1,128}", app):
        raise SettingsError("Use an executable name without a path.")
    if vendor != "fake" and not request.get("key", "").strip():
        raise SettingsError("Save an API key for this provider first.")
    return Config(provider=f"{vendor}:{model}", decider="local", app_notes=False, confirmations=True)


def authenticated_config(request):
    cfg = configure(request)
    vendor = request["vendor"]
    if vendor != "fake":
        # One broker per invocation. Never pass the credential to the capture process.
        key = request["key"].strip()
        if not key.isascii() or not key.isprintable() or " " in key:
            raise SettingsError("Check the API key for spaces or invalid characters.")
        os.environ["FREEFALL_DESKTOP_KEY"] = key
        cfg.set_key_env(vendor, "FREEFALL_DESKTOP_KEY")
    return cfg


async def test_connection(request):
    """Exercise the same image and streaming path without starting a desktop session."""
    from PIL import Image

    cfg = authenticated_config(
        dict(vendor=request["vendor"], model=request["model"], key=request["key"], text="test", mode="dry-run", app="")
    )
    if request["vendor"] == "fake":
        notify("status", "Local demo needs no connection.")
        return 0
    buf = BytesIO()
    Image.new("RGB", (64, 64), "white").save(buf, "JPEG")
    try:
        async with asyncio.timeout(30):
            provider = get_provider(cfg.provider, cfg)
            stream = provider.stream(
                [Message("user", "Reply only OK.")], images=[Frame(buf.getvalue(), 64, 64, 0)], max_tokens=256
            )
            received = False
            async for chunk in stream:
                received |= bool(chunk.strip())
    except Exception as exc:
        notify("error", diagnostic(f"{type(exc).__name__}: {exc}"))
        return 1
    if not received:
        notify("error", "No text returned. Check model output limits and image support.")
        return 1
    notify("status", "Connected. The model accepted image input and returned text.")
    return 0


async def points(stream):
    while line := await stream.readline():
        if line.strip() == b"STOPPED":
            notify("stopped", "Stopped by user")
        fields = line.split()
        if len(fields) == 3 and fields[0] == b"POINT":
            notify("point", [float(fields[1]), float(fields[2])])


async def run(request, client, stop, smoke=False):
    cfg = authenticated_config(request)
    hub = DesktopHub(cfg)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "PATH", "LANG"}
    }
    env["FREEFALL_SESSION"] = hub.token
    env["FREEFALL_REQUEST"] = request["text"]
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
                # Rust reports "task stopped" after the session has already sent the cause.
                notify("client_error", "Windows client stopped. Check the target window and capture permissions.")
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
    if sys.argv[1:] == ["--test-connection"]:
        return await test_connection(request)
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
    except SettingsError as exc:
        notify("error", redact(str(exc)))
        sys.exit(1)
    except Exception:
        notify("error", "Could not start or connect to Freefall. Check the installation.")
        sys.exit(1)
