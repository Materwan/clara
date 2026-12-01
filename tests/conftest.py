from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx
import pytest

from clara.app import build_services, create_app, extend, open_database
from clara.gate.modes import builtin_default, to_toml
from clara.services import Services
from clara.settings import load_settings
from fakes import FakeLLM, FakeTranscriber
from mailworld import World

KEY = "ab" * 32


@pytest.fixture
def environ(tmp_path) -> dict[str, str]:
    (tmp_path / "default-mode.toml").write_text(to_toml(builtin_default()), encoding="utf-8")  # as installed by deploy/install.sh
    return {
        "CLARA_DEFAULT_MODE_FILE": str(tmp_path / "default-mode.toml"),
        "CLARA_DATA_DIR": str(tmp_path / "data"),
        "CLARA_SECRET_KEY": KEY,
        "CLARA_TIMEZONE": "Europe/Paris",
        "CLARA_TAILSCALE": "off",
        "CLARA_RUN": "off",
        "CLARA_CHECK_PERMISSIONS": "false",
        "CLARA_OLLAMA_HOSTS": "local=http://127.0.0.1:9,pc=http://127.0.0.1:8",
        "CLARA_REMINDER_AI_TIMEOUT": "5",
        "CLARA_APPROVAL_WAIT": "2",
        "CLARA_WORKSPACE": str(tmp_path / "workspace"),
    }


@pytest.fixture
def settings(environ):
    return load_settings(environ, use_file=False)


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def services(settings, llm) -> Services:
    db = open_database(settings)
    s = build_services(settings, db, provider_factory=llm.factory)
    extend(s)
    s.runtime.set("default_model", "local:fake")
    s.runtime.set("reader", False)  # on by default: tests/test_firewall.py turns it on; elsewhere a script of replies is not its
    yield s
    s.traffic.close()
    db.close()


@pytest.fixture
def everything(environ, tmp_path, llm):
    """Services with every optional part on (the vault too), as on a configured machine."""
    (tmp_path / "vault").mkdir()
    settings = load_settings({**environ, "CLARA_VAULT_PATH": str(tmp_path / "vault")}, use_file=False)
    db = open_database(settings)
    s = build_services(settings, db, provider_factory=llm.factory)
    extend(s)
    yield s
    s.traffic.close()
    db.close()


@pytest.fixture
def transcriber(services) -> FakeTranscriber:
    """The dictation service with a scripted transcriber instead of the child process."""
    services.dictation.engine = FakeTranscriber()
    return services.dictation.engine


@pytest.fixture
def token(services) -> str:
    return services.tokens.create("tester", "cli")[1]


@pytest.fixture
async def client(services, token) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(services)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://clara.test",
                                 headers={"Authorization": f"Bearer {token}"}) as http:
        yield http


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


@pytest.fixture
def world(monkeypatch):
    """Gmail and its token endpoint as stand-ins: every Google client the server makes talks to them."""
    from clara.connectors.drive import GoogleAuth
    from clara.connectors.gmail import Gmail

    found = World()
    transport = found.transport()
    for cls in (GoogleAuth, Gmail):
        real = cls.__init__

        def init(self, *args, _real=real, **kwargs):
            kwargs["transport"] = transport
            _real(self, *args, **kwargs)

        monkeypatch.setattr(cls, "__init__", init)
    return found


