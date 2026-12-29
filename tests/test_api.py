import sqlite3
import stat
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.db import Database
from app.main import create_app

from .conftest import ask


def test_key_is_checked_then_used_and_never_shown(client, claude):
    assert client.put("/api/settings", json={"api_key": "nonsense"}).status_code == 400
    r = client.put("/api/settings", json={"api_key": "sk-ant-bad-0000000000"})
    assert r.status_code == 400 and "not saved" in r.json()["detail"]
    assert client.get("/api/settings").json()["key_from"] == "environment"
    r = client.put("/api/settings", json={"api_key": " sk-ant-good-000000WXYZ "})
    assert r.json()["key_hint"] == "…WXYZ" and r.json()["key_from"] == "settings"
    assert "sk-ant" not in r.text


def test_starts_without_a_key(cfg):
    cfg.api_key = ""
    with TestClient(create_app(cfg, collect=False)) as c:
        assert c.get("/api/overview").json()["has_key"] is False
        assert "Settings" in c.post("/api/ask", json={"message": "hi"}).json()["detail"]


def test_password_covers_everything_but_health(cfg):
    cfg.password = "pässword"
    with TestClient(create_app(cfg, collect=False)) as c:
        for path in ("/", "/api/settings", "/static/app.js", "/api/logs"):
            assert c.get(path).status_code == 401
        assert c.get("/api/health").status_code == 200
        assert c.get("/", auth=("x", "wrong")).status_code == 401
        assert c.get("/", auth=("x", "pässword".encode())).status_code == 200


def test_other_websites_cannot_write(client):
    for headers in ({"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "null"}):
        assert client.put("/api/settings", json={"budget_usd": 5}, headers=headers).status_code == 403
    assert client.put("/api/settings", json={"budget_usd": 5}, headers={"Origin": "http://testserver"}).status_code == 200


def test_file_sources_stay_in_their_folder(client, logdir):
    (logdir / "ok.log").write_text("x\n")
    assert client.post("/api/sources", json={"name": "ok", "path": f"{logdir}/ok.log"}).status_code == 201
    assert client.post("/api/sources", json={"name": "ok", "path": f"{logdir}/ok.log"}).status_code == 409
    assert client.post("/api/sources", json={"name": "no", "path": f"{logdir}/../data/conversations.db"}).status_code == 400


def test_log_search_treats_wildcards_as_text(client, seed):
    seed("a", [(3, "100% done"), (2, "100 done"), (1, "a_b")])
    find = lambda q: [x["msg"] for x in client.get("/api/logs", params={"q": q}).json()["lines"]]  # noqa: E731
    assert find("100%") == ["100% done"]
    assert find("A_B") == ["a_b"]
    assert len(find("")) == 3


def test_stop_and_double_ask(client, claude, app):
    claude.delay = 0.2
    claude.turns = ["word " * 200]
    out = []
    t = threading.Thread(target=lambda: out.extend(ask(client, "q")))
    t.start()
    while not claude.requests:
        time.sleep(0.02)
    assert client.post("/api/ask", json={"message": "again", "conversation_id": 1}).status_code == 409
    assert client.delete("/api/conversations/1").status_code == 409
    client.post("/api/conversations/1/stop")
    t.join(5)
    assert out[-1] == {"type": "error", "message": "Stopped."}
    assert client.get("/api/conversations/1").json()["running"] is False


OLD = """
CREATE TABLE conversations (id INTEGER PRIMARY KEY AUTOINCREMENT, title VARCHAR(200) NOT NULL, created_at VARCHAR NOT NULL,
  updated_at VARCHAR NOT NULL, is_archived BOOLEAN NOT NULL, total_tokens INTEGER NOT NULL, total_cost FLOAT NOT NULL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role VARCHAR(20) NOT NULL, content TEXT NOT NULL, timestamp VARCHAR NOT NULL, tokens_used INTEGER NOT NULL, cost FLOAT NOT NULL,
  CONSTRAINT check_role CHECK (role IN ('user','assistant')));
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, category TEXT NOT NULL, data_type TEXT NOT NULL, updated_at TEXT NOT NULL,
  description TEXT, CHECK (category IN ('service','context','app','ai')), CHECK (data_type IN ('string','boolean','json','integer','float')));
CREATE TABLE monitored_services (name TEXT PRIMARY KEY, display_name TEXT NOT NULL, log_source TEXT NOT NULL, enabled BOOLEAN DEFAULT 0,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
INSERT INTO conversations VALUES (1,'It&#x27;s down','2025-11-08T10:00:00','2025-11-08T10:01:00',0,2000,0.02);
INSERT INTO messages VALUES (1,1,'user','It&#x27;s down &amp; out','2025-11-08T10:00:00',0,0), (2,1,'assistant','a &amp; b','2025-11-08T10:01:00',1000,0.01);
INSERT INTO settings VALUES ('anthropic_api_key','sk-ant-old-key-1234','ai','string','2025-11-08',NULL),
  ('anthropic_model','claude-sonnet-4-5-20250929','ai','string','2025-11-08',NULL), ('user_context','Unraid box','context','string','2025-11-08',NULL);
INSERT INTO monitored_services (name,display_name,log_source,enabled) VALUES ('jellyfin','Jellyfin','docker:jellyfin',1);
"""


def test_old_database_is_upgraded_once(cfg):
    cfg.db_path.parent.mkdir(parents=True)
    old = sqlite3.connect(cfg.db_path)
    old.executescript(OLD)
    old.close()
    cfg.model = "claude-sonnet-4-20250514"  # the old template's default
    for _ in range(2):  # a second start must not unescape again
        with TestClient(create_app(cfg, collect=False)) as c:
            conversation = c.get("/api/conversations").json()[0]
            assert conversation["title"] == "It's down"
            assert conversation["total_cost"] == pytest.approx(0.01) and conversation["total_tokens"] == 1000
            assert [m["content"] for m in c.get("/api/conversations/1").json()["messages"]] == ["It's down & out", "a &amp; b"]
            s = c.get("/api/settings").json()
            assert (s["key_hint"], s["model"], s["user_context"], s["auto_enable"]) == ("…1234", "claude-sonnet-5-6", "Unraid box", False)
            assert c.get("/api/sources").json()["sources"][0]["enabled"] is True
            c.put("/api/settings", json={"budget_usd": 0.5})
    backup = cfg.db_path.with_name("conversations.db.pre-v2.bak")
    assert sqlite3.connect(backup).execute("SELECT title FROM conversations").fetchone()[0] == "It&#x27;s down"
    assert stat.S_IMODE(backup.stat().st_mode) == stat.S_IMODE(cfg.db_path.stat().st_mode) == 0o600


def test_failed_upgrade_leaves_the_old_data_alone(cfg, monkeypatch):
    cfg.db_path.parent.mkdir(parents=True)
    old = sqlite3.connect(cfg.db_path)
    old.executescript(OLD)
    old.close()
    monkeypatch.setattr(Database, "_repair_legacy_rows", staticmethod(lambda conn: 1 / 0))
    with pytest.raises(ZeroDivisionError):
        Database(cfg.db_path)
    db = sqlite3.connect(cfg.db_path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == 0
    assert "summary" not in [r[1] for r in db.execute("PRAGMA table_info(conversations)")]
