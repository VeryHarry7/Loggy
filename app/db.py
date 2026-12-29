"""SQLite access, schema, and the upgrade path from Loggy 0.9 databases."""

import html
import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("loggy.db")

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    is_archived BOOLEAN NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    total_cost REAL NOT NULL DEFAULT 0,
    summary TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_creation_input_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read_input_tokens INTEGER NOT NULL DEFAULT 0,
    log_files_included TEXT,
    cost REAL NOT NULL DEFAULT 0,
    analysis_metadata TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, timestamp);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    category TEXT NOT NULL,
    data_type TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    description TEXT
);
CREATE TABLE IF NOT EXISTS monitored_services (
    name TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    log_source TEXT NOT NULL,
    description TEXT,
    enabled BOOLEAN NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

# Columns that 0.9 added over time without ever running a migration for them.
LATE_COLUMNS = {
    "messages": {
        "input_tokens": "INTEGER NOT NULL DEFAULT 0",
        "output_tokens": "INTEGER NOT NULL DEFAULT 0",
        "cache_creation_input_tokens": "INTEGER NOT NULL DEFAULT 0",
        "cache_read_input_tokens": "INTEGER NOT NULL DEFAULT 0",
        "log_files_included": "TEXT",
        "analysis_metadata": "TEXT",
    },
    "conversations": {"summary": "TEXT"},
    "monitored_services": {"description": "TEXT"},
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def open_db(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn


class Database:
    """Conversations, sources and settings. One short-lived connection per call, so it is thread-safe."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()
        os.chmod(self.path, 0o600)  # it holds the API key

    @contextmanager
    def tx(self):
        conn = open_db(self.path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def query(self, sql: str, args=()) -> list[dict]:
        conn = open_db(self.path)
        try:
            return [dict(r) for r in conn.execute(sql, args)]
        finally:
            conn.close()

    # ---- schema -----------------------------------------------------------

    def _migrate(self) -> None:
        conn = open_db(self.path)
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version >= SCHEMA_VERSION:
                return
            legacy = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversations'"
            ).fetchone()
            if legacy:
                self._backup(conn)
            conn.execute("BEGIN IMMEDIATE")
            try:
                if legacy:
                    self._add_late_columns(conn)
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        conn.execute(statement)
                if legacy:
                    self._repair_legacy_rows(conn)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            if legacy:
                log.info("Upgraded the Loggy 0.9 database")
        finally:
            conn.close()

    def _backup(self, conn: sqlite3.Connection) -> None:
        target = self.path.with_name(self.path.name + ".pre-v2.bak")
        if target.exists():
            return
        partial = target.with_suffix(".partial")
        partial.unlink(missing_ok=True)
        copy = sqlite3.connect(partial)
        try:
            conn.backup(copy)
        finally:
            copy.close()
        os.chmod(partial, 0o600)
        partial.rename(target)
        log.info("Saved a copy of the old database to %s", target)

    @staticmethod
    def _add_late_columns(conn: sqlite3.Connection) -> None:
        for table, columns in LATE_COLUMNS.items():
            existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if not existing:
                continue  # the whole table is missing and SCHEMA will create it
            for name, kind in columns.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

    @staticmethod
    def _repair_legacy_rows(conn: sqlite3.Connection) -> None:
        # 0.9 stored what the user typed HTML-escaped ("it&#x27;s").
        for row in conn.execute("SELECT id, content FROM messages WHERE role='user'").fetchall():
            conn.execute("UPDATE messages SET content=? WHERE id=?", (html.unescape(row["content"]), row["id"]))
        for row in conn.execute("SELECT id, title FROM conversations").fetchall():
            conn.execute("UPDATE conversations SET title=? WHERE id=?", (html.unescape(row["title"]), row["id"]))
        # 0.9 added every reply to the conversation totals twice.
        conn.execute(
            """UPDATE conversations SET
                 total_tokens = (SELECT COALESCE(SUM(tokens_used),0) FROM messages m WHERE m.conversation_id=conversations.id),
                 total_cost = (SELECT COALESCE(SUM(cost),0) FROM messages m WHERE m.conversation_id=conversations.id)"""
        )
        # Someone who already chose their sources should not get every container switched on.
        if conn.execute("SELECT 1 FROM monitored_services").fetchone():
            conn.execute(
                "INSERT OR IGNORE INTO settings VALUES ('auto_enable','false','app','string',?,NULL)", (now(),)
            )

    # ---- settings ---------------------------------------------------------

    def get_setting(self, key: str, default: str = "") -> str:
        rows = self.query("SELECT value FROM settings WHERE key=?", (key,))
        return rows[0]["value"] if rows else default

    def set_setting(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute(
                """INSERT INTO settings (key,value,category,data_type,updated_at) VALUES (?,?,'app','string',?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
                (key, value, now()),
            )

    # ---- conversations ----------------------------------------------------

    def create_conversation(self, title: str) -> int:
        with self.tx() as c:
            return c.execute(
                "INSERT INTO conversations (title,created_at,updated_at,is_archived,total_tokens,total_cost) VALUES (?,?,?,0,0,0)",
                (title[:200], now(), now()),
            ).lastrowid

    def conversations(self) -> list[dict]:
        return self.query(
            """SELECT id, title, created_at, updated_at, is_archived, total_tokens, total_cost
               FROM conversations c WHERE EXISTS (SELECT 1 FROM messages WHERE conversation_id=c.id)
               ORDER BY updated_at DESC LIMIT 500"""
        )

    def conversation(self, cid: int) -> dict | None:
        rows = self.query("SELECT * FROM conversations WHERE id=?", (cid,))
        return rows[0] if rows else None

    def messages(self, cid: int) -> list[dict]:
        rows = self.query("SELECT * FROM messages WHERE conversation_id=? ORDER BY id", (cid,))
        for r in rows:
            try:
                r["meta"] = json.loads(r.pop("analysis_metadata") or "{}")
            except ValueError:
                r["meta"] = {}
        return rows

    def add_message(self, cid: int, role: str, content: str, usage: dict | None = None, meta: dict | None = None) -> int:
        u = usage or {}
        parts = [u.get(k, 0) for k in ("input", "output", "cache_write", "cache_read")]
        with self.tx() as c:
            mid = c.execute(
                """INSERT INTO messages (conversation_id,role,content,timestamp,tokens_used,input_tokens,output_tokens,
                     cache_creation_input_tokens,cache_read_input_tokens,cost,analysis_metadata)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (cid, role, content, now(), sum(parts), *parts, u.get("cost", 0.0), json.dumps(meta) if meta else None),
            ).lastrowid
            c.execute(
                "UPDATE conversations SET updated_at=?, total_tokens=total_tokens+?, total_cost=total_cost+? WHERE id=?",
                (now(), sum(parts), u.get("cost", 0.0), cid),
            )
        return mid

    # ---- sources ----------------------------------------------------------

    def sources(self, enabled_only: bool = False) -> list[dict]:
        where = "WHERE enabled=1" if enabled_only else ""
        return self.query(
            f"SELECT name, display_name, log_source, enabled FROM monitored_services {where} ORDER BY name COLLATE NOCASE"
        )

    def add_source(self, name: str, log_source: str, enabled: bool) -> bool:
        with self.tx() as c:
            return (
                c.execute(
                    """INSERT OR IGNORE INTO monitored_services (name,display_name,log_source,enabled,created_at,updated_at)
                       VALUES (?,?,?,?,?,?)""",
                    (name, name, log_source, int(enabled), now(), now()),
                ).rowcount
                > 0
            )
