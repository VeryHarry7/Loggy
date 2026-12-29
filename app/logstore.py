"""Local, searchable log storage. Nothing in here talks to the internet."""

import logging
import os
import threading
import time
from pathlib import Path

from . import parsing
from .db import open_db
from .parsing import WARN

log = logging.getLogger("loggy.logstore")

SCHEMA = """
CREATE TABLE IF NOT EXISTS lines (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    ts INTEGER NOT NULL,
    level INTEGER NOT NULL,
    msg TEXT NOT NULL,
    pattern TEXT
);
CREATE INDEX IF NOT EXISTS idx_lines_source_ts ON lines(source, ts);
CREATE INDEX IF NOT EXISTS idx_lines_ts ON lines(ts);
CREATE INDEX IF NOT EXISTS idx_lines_bad ON lines(ts, source, level) WHERE level >= 30;
CREATE TABLE IF NOT EXISTS cursors (
    source TEXT PRIMARY KEY,
    position TEXT NOT NULL DEFAULT '',
    checked_at INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);
"""


def _escape(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class LogStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        conn = open_db(self.path)
        conn.execute("PRAGMA auto_vacuum = INCREMENTAL")  # only takes effect on a new file
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.close()
        os.chmod(self.path, 0o600)

    def _query(self, sql: str, args=()) -> list[dict]:
        conn = open_db(self.path)
        try:
            return [dict(r) for r in conn.execute(sql, args)]
        finally:
            conn.close()

    # ---- writing ----------------------------------------------------------

    def append(self, source: str, rows: list[tuple[int, str]], position: str) -> None:
        """Store lines and the read position together, so a crash never repeats or skips lines."""
        prepared = []
        for ts, text in rows:
            msg = parsing.clean(text)
            if not msg:
                continue
            level = parsing.detect_level(msg)
            prepared.append((source, ts, level, msg, parsing.pattern_of(msg) if level >= WARN else None))
        with self._write_lock:
            conn = open_db(self.path)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.executemany("INSERT INTO lines (source,ts,level,msg,pattern) VALUES (?,?,?,?,?)", prepared)
                conn.execute(
                    """INSERT INTO cursors (source,position,checked_at) VALUES (?,?,?)
                       ON CONFLICT(source) DO UPDATE SET position=excluded.position""",
                    (source, position, int(time.time() * 1000)),
                )
                conn.execute("COMMIT")
            finally:
                conn.close()

    def position(self, source: str) -> str:
        rows = self._query("SELECT position FROM cursors WHERE source=?", (source,))
        return rows[0]["position"] if rows else ""

    def _write(self, sql: str, args=()) -> int:
        with self._write_lock:
            conn = open_db(self.path)
            try:
                return conn.execute(sql, args).rowcount
            finally:
                conn.close()

    def mark(self, source: str, error: str = "") -> None:
        self._write(
            """INSERT INTO cursors (source,checked_at,error) VALUES (?,?,?)
               ON CONFLICT(source) DO UPDATE SET checked_at=excluded.checked_at, error=excluded.error""",
            (source, int(time.time() * 1000), error[:300]),
        )

    def forget(self, source: str) -> None:
        self._write("DELETE FROM lines WHERE source=?", (source,))
        self._write("DELETE FROM cursors WHERE source=?", (source,))

    def prune(self, retention_days: int, max_mb: int) -> int:
        removed = self._write("DELETE FROM lines WHERE ts < ?", (int((time.time() - retention_days * 86400) * 1000),))
        while self.used_bytes() > max_mb * 1024 * 1024:
            n = self._write("DELETE FROM lines WHERE id IN (SELECT id FROM lines ORDER BY ts LIMIT 50000)")
            removed += n
            if not n:
                break
        if removed:
            with self._write_lock:
                conn = open_db(self.path)
                try:
                    conn.execute("PRAGMA incremental_vacuum").fetchall()
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
                finally:
                    conn.close()
        return removed

    def used_bytes(self) -> int:
        conn = open_db(self.path)
        try:
            pages, free, size = (
                conn.execute(f"PRAGMA {p}").fetchone()[0] for p in ("page_count", "freelist_count", "page_size")
            )
            return (pages - free) * size
        finally:
            conn.close()

    # ---- reading ----------------------------------------------------------

    @staticmethod
    def _where(since: int, until: int, sources=None, min_level: int = 0, terms=None, exclude=None):
        sql, args = ["ts >= ? AND ts < ?"], [since, until]
        if sources is not None:
            sql.append(f"source IN ({','.join('?' * len(sources))})")
            args += list(sources)
        if min_level:
            sql.append(f"level >= {int(min_level)}")  # a literal lets SQLite use the partial index
        if terms:
            sql.append("(" + " OR ".join(["msg LIKE ? ESCAPE '\\'"] * len(terms)) + ")")
            args += [_escape(t) for t in terms]
        for t in exclude or []:
            sql.append("msg NOT LIKE ? ESCAPE '\\'")
            args.append(_escape(t))
        return " AND ".join(sql), args

    def search(self, since, until, sources=None, min_level=0, terms=None, exclude=None, limit=100, newest=True):
        """Returns (lines in time order, how many matched in total)."""
        where, args = self._where(since, until, sources, min_level, terms, exclude)
        order = "DESC" if newest else "ASC"
        rows = self._query(
            f"SELECT source, ts, level, msg FROM lines WHERE {where} ORDER BY ts {order}, id {order} LIMIT ?", [*args, limit]
        )
        total = len(rows)
        if total == limit:
            total = self._query(f"SELECT COUNT(*) n FROM lines WHERE {where}", args)[0]["n"]
        return (rows[::-1] if newest else rows), total

    def patterns(self, since, until, sources=None, min_level=WARN, limit=30):
        """Repeated problems, grouped. `is_new` means it never appeared before `since`."""
        where, args = self._where(since, until, sources, max(min_level, WARN))
        rows = self._query(
            f"""SELECT source, pattern, MAX(level) level, COUNT(*) count, MIN(ts) first_ts, MAX(ts) last_ts, MAX(id) sample
                FROM lines WHERE {where} GROUP BY source, pattern ORDER BY MAX(level) DESC, count DESC LIMIT ?""",
            [*args, limit],
        )
        oldest = {r["source"]: r["t"] for r in self._query("SELECT source, MIN(ts) t FROM lines GROUP BY source")}
        for r in rows:
            r["example"] = self._query("SELECT msg FROM lines WHERE id=?", (r.pop("sample"),))[0]["msg"]
            # Only claim "new" when there is at least an hour of older history to compare with.
            r["is_new"] = oldest[r["source"]] < since - 3_600_000 and not self._query(
                "SELECT 1 FROM lines WHERE ts < ? AND source=? AND level >= 30 AND pattern=? LIMIT 1",
                (since, r["source"], r["pattern"]),
            )
        return rows

    def histogram(self, since, until, bucket_ms, sources=None, min_level=0, terms=None):
        where, args = self._where(since, until, sources, min_level, terms)
        return self._query(
            f"""SELECT source, ? + ((ts - ?) / ?) * ? AS bucket, COUNT(*) count FROM lines
                WHERE {where} GROUP BY source, bucket ORDER BY bucket, source""",
            [since, since, bucket_ms, bucket_ms, *args],
        )

    def summary(self, since, until):
        rows = self._query(
            """SELECT source, COUNT(*) lines, SUM(level=30) warnings, SUM(level>=40) errors
               FROM lines WHERE ts >= ? AND ts < ? GROUP BY source""",
            (since, until),
        )
        return {r["source"]: r for r in rows}

    def coverage(self):
        """Per source: collection status, and the first and last line held."""
        out = {r["source"]: r for r in self._query("SELECT source, checked_at, error FROM cursors")}
        for name, r in out.items():
            r.update(self._query("SELECT MIN(ts) first_ts, MAX(ts) last_ts FROM lines WHERE source=?", (name,))[0])
        return out
