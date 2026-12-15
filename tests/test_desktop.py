"""Portable desktop protocol tests. No microphone, display or OS input."""

import asyncio
import json

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from freefall.desktop import DesktopHub, configure, run

DEMO = dict(vendor="fake", model="demo", app="", mode="dry-run", text="hi")


@pytest.mark.parametrize(
    "fields",
    [
        {"vendor": "unknown"},
        {"mode": "drive", "app": "editor"},
        {"mode": "background"},
        {"app": "../editor"},
        {"text": " "},
        {"model": "script"},
        {"vendor": "openai"},
        {"vendor": "openai", "key": "placeholder", "mode": "drive"},
        {"vendor": "openai", "key": "placeholder", "mode": "background"},
    ],
)
def test_invalid_desktop_request(fields):
    with pytest.raises(ValueError):
        configure(DEMO | fields)


def test_provider_configuration_keeps_confirmations():
    cfg = configure(DEMO | dict(vendor="openai", key="placeholder", mode="drive", app="editor"))
    assert cfg.confirmations and not cfg.log_sessions and not cfg.app_notes
    assert cfg.provider == "openai:demo"


def test_desktop_pairing_rejects_strangers_and_replays():
    async def exercise():
        hub = DesktopHub(configure(DEMO))
        async with serve(hub.websocket, "127.0.0.1", 0) as server:
            url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1/session"

            async def denied(token):
                async with connect(url, additional_headers={"Authorization": token}, proxy=None) as ws:
                    with pytest.raises(ConnectionClosed):
                        await ws.recv()
                    assert ws.close_code == 1008

            await denied("wrong")
            assert not hub.connected.is_set()
            async with connect(url, additional_headers={"Authorization": hub.token}, proxy=None) as ws:
                await ws.send(json.dumps(dict(type="session.create", data={"mode": "dry-run"})))
                assert json.loads(await ws.recv())["type"] == "session.created"
                await denied(hub.token)
        assert not hub.sessions

    asyncio.run(asyncio.wait_for(exercise(), 10))


def test_cancel_closes_child_pipe_and_waits(monkeypatch):
    class Child:
        returncode = 0

        def __init__(self):
            self.stdin = self
            self.stdout = asyncio.StreamReader()
            self.stderr = asyncio.StreamReader()
            self.closed = asyncio.Event()

        def close(self):
            self.stdout.feed_eof()
            self.stderr.feed_eof()
            self.closed.set()

        async def wait(self):
            await self.closed.wait()
            self.waited = True

    async def exercise():
        child = Child()
        stop = asyncio.Event()

        async def launch(*args, **kwargs):
            assert "FREEFALL_SESSION" in kwargs["env"]
            assert "FREEFALL_DESKTOP_KEY" not in kwargs["env"]
            stop.set()
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
        assert await run(DEMO, "simulated", stop) == 2
        assert child.waited

    asyncio.run(asyncio.wait_for(exercise(), 5))
