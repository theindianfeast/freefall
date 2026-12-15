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


@pytest.mark.parametrize(
    "model", ["gemini-2.5-flash", "models/gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-4-hydrogen"]
)
def test_desktop_gemini_probe(monkeypatch, capsys, model):
    import httpx
    from freefall import desktop
    from freefall.providers import _http

    monkeypatch.setenv("GEMINI_API_KEY", "wrong-key")
    monkeypatch.setenv("FREEFALL_DESKTOP_KEY", "old-key")
    monkeypatch.delenv("FREEFALL_GEMINI_BASE_URL", raising=False)
    seen = []

    def respond(req):
        seen.append(req)
        return httpx.Response(200, text='data: {"candidates":[{"content":{"parts":[{"text":"private reply"}]}}]}\n\n')

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            monkeypatch.setattr(_http, "client", lambda base_url: client)
            return await desktop.test_connection(
                dict(vendor="gemini", key=" saved-key ", model=model, text="private task")
            )

    assert asyncio.run(check()) == 0
    (req,) = seen
    assert req.headers["x-goog-api-key"] == "saved-key"
    assert (
        str(req.url)
        == f"https://generativelanguage.googleapis.com/v1beta/models/{model.removeprefix('models/')}:streamGenerateContent?alt=sse"
    )
    thinking = json.loads(req.content)["generationConfig"]["thinkingConfig"]
    if model == "gemini-4-hydrogen":
        assert thinking == {"thinkingLevel": "low"}
    elif "flash-lite" in model:
        assert thinking == {"thinkingLevel": "minimal"}
    else:
        assert thinking == {"thinkingBudget": 0}
    assert b"private task" not in req.content and b"saved-key" not in req.content
    assert json.loads(req.content)["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "image/jpeg"
    output = capsys.readouterr().out
    assert "Connected" in output and "private" not in output and "saved-key" not in output


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("HTTP 400 API key not valid", "Authentication"),
        ("HTTP 401", "Authentication"),
        ("HTTP 403", "Access denied"),
        ("HTTP 404", "Model unavailable"),
        ("HTTP 429", "Quota"),
        ("RESOURCE_EXHAUSTED", "Quota"),
        ("HTTP 503", "unavailable"),
        ("ConnectError", "Network"),
        ("ReadTimeout", "timed out"),
        ("certificate verify failed", "TLS"),
    ],
)
def test_desktop_safe_errors(reason, expected, capsys):
    from freefall.desktop import DesktopSession

    session = DesktopSession(configure(DEMO))
    asyncio.run(session.emit("error", code="error", message=reason + " private prompt x-goog-api-key: sensitive"))
    output = capsys.readouterr().out
    assert expected in output and "private" not in output and "sensitive" not in output


def test_connection_rejects_quota_without_echoing_body(monkeypatch, capsys):
    import httpx
    from freefall import desktop
    from freefall.providers import _http

    monkeypatch.setenv("FREEFALL_DESKTOP_KEY", "old-key")

    def quota(req):
        return httpx.Response(429, json={"error": {"message": "private account: abc123 secret-key"}})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(quota)) as client:
            monkeypatch.setattr(_http, "client", lambda base_url: client)
            return await desktop.test_connection(dict(vendor="gemini", key="secret-key", model="gemini-3.5-flash-lite"))

    assert asyncio.run(check()) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["kind"] == "error" and "429" in result["value"]
    assert "abc123" not in result["value"] and "secret-key" not in result["value"]


def test_description_recovers_from_summary_only_and_hides_completion(capsys):
    from freefall.desktop import DesktopSession
    from freefall.providers.fake import FakeProvider
    from freefall.types import Frame

    async def exercise():
        session = DesktopSession(configure(DEMO))
        session.platform = "windows"
        session.ring.push(Frame(b"fake", 640, 480, session.clock.now()))
        provider = FakeProvider(
            script=[
                'done "Described what is visible on the screen"\n',
                'say "A blank Notepad document is open."\nsay "The File menu is visible."\ndone "Described it"\n',
            ]
        )
        brain = session.brain(planning=True, model=provider)
        task = session.tasks.add("Describe my screen", activate=True)
        session.user_tasks.add(task.id)
        await session.plan(brain, task)
        assert len(provider.calls) == 2

    asyncio.run(exercise())
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [e["value"] for e in events if e["kind"] in ("reply", "detail", "error")] == [
        "A blank Notepad document is open.",
        "The File menu is visible.",
    ]


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("off_target_window: the target app is not in front", "Typing blocked"),
        ("off_target_window", "outside the private app"),
        ("bad_command: release Shift, Ctrl, Alt and Win", "Release Shift"),
        ("stale_target", "screen changed"),
        ("input: Windows blocked input", "Windows blocked"),
    ],
)
def test_drive_reports_safe_client_reason(reason, expected, capsys, monkeypatch):
    from freefall.desktop import DesktopSession, Session

    async def reject(*args, **kwargs):
        return {"ok": False, "error": reason + ": secret sentence"}

    monkeypatch.setattr(Session, "request", reject)

    async def exercise():
        session = DesktopSession(configure(DEMO))
        session.mode = "drive"
        await session.request("c_1", "computer.commands", 30)
        await session.emit("error", code="stopped", message="private title")

    asyncio.run(exercise())
    output = capsys.readouterr().out
    assert expected in output and "secret sentence" not in output and "private title" not in output


def test_drive_declined_confirmation_is_distinct(monkeypatch, capsys):
    from freefall.desktop import DesktopSession, Session

    async def decline(*args, **kwargs):
        return False

    monkeypatch.setattr(Session, "request", decline)

    async def exercise():
        session = DesktopSession(configure(DEMO))
        await session.request("x", "confirm.request", 60)
        await session.emit("error", code="instant", message="secret text")

    asyncio.run(exercise())
    output = capsys.readouterr().out
    assert "not confirmed" in output and "secret text" not in output
