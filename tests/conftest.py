import json
import time

import anthropic
import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app

from .fake_claude import FakeClaude


@pytest.fixture
def logdir(tmp_path):
    d = tmp_path / "files"
    d.mkdir()
    return d


@pytest.fixture
def cfg(tmp_path, logdir):
    return Config(db_path=tmp_path / "data" / "conversations.db", api_key="sk-ant-from-env-123456", model="", password="",
                  docker_host=f"unix://{tmp_path}/docker.sock", file_roots=[logdir], backfill_hours=72)  # fmt: skip


@pytest.fixture
def claude():
    server = FakeClaude()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def app(cfg, claude):
    return create_app(cfg, collect=False,
                      client_factory=lambda key: anthropic.AsyncAnthropic(api_key=key, base_url=claude.url, max_retries=0))  # fmt: skip


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def seed(app):
    """seed("nginx", [(minutes_ago, "text"), ...])"""

    def add(source, lines):
        app.state.db.add_source(source, f"docker:{source}", True)
        now = int(time.time() * 1000)
        app.state.store.append(source, [(now - int(m * 60_000), text) for m, text in lines], "1")

    return add


def ask(client, message, conversation_id=None):
    r = client.post("/api/ask", json={"message": message, "conversation_id": conversation_id})
    assert r.status_code == 200, r.text
    return [json.loads(e[6:]) for e in r.text.split("\n\n") if e.startswith("data: ")]
