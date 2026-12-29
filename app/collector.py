"""Background thread that copies new log lines from Docker and from files into the local store."""

import json
import logging
import os
import socket
import threading
import time
from calendar import timegm
from pathlib import Path

from .config import Config
from .db import Database
from .docker_api import Docker, DockerError
from .logstore import LogStore
from .parsing import parse_time

log = logging.getLogger("loggy.collector")

BATCH = 2000
# One very chatty source must not starve the others. The rest is picked up on the next pass.
MAX_LINES_PER_PASS = 200_000
MAX_FILE_LINE = 64 * 1024


class SourceError(Exception):
    pass


def docker_time_ns(stamp: str) -> int:
    """2026-01-02T03:04:05.123456789Z in nanoseconds. datetime only keeps microseconds."""
    whole, _, fraction = stamp.rstrip("Z").partition(".")
    seconds = timegm(time.strptime(whole, "%Y-%m-%dT%H:%M:%S"))
    return seconds * 1_000_000_000 + int(fraction[:9].ljust(9, "0") or 0)


class Collector:
    def __init__(self, cfg: Config, db: Database, store: LogStore, docker: Docker):
        self.cfg, self.db, self.store, self.docker = cfg, db, store, docker
        self.docker_error = ""
        self.containers: list[dict] = []
        self._details: dict[str, dict] = {}
        self._stop, self._wake = threading.Event(), threading.Event()
        self._pass_lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="collector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=10)

    def nudge(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        last_prune = 0.0
        while not self._stop.is_set():
            try:
                self.run_once()
                if time.monotonic() - last_prune > 3600 or not last_prune:
                    self.store.prune(self.retention_days(), self.cfg.max_log_db_mb)
                    last_prune = time.monotonic()
            except Exception:
                log.exception("Collection pass failed")
            self._wake.wait(self.cfg.poll_seconds)
            self._wake.clear()

    def retention_days(self) -> int:
        return int(self.db.get_setting("retention_days", "14"))

    # ---- one pass ---------------------------------------------------------

    def run_once(self) -> None:
        with self._pass_lock:
            self.discover()
            for source in self.db.sources(enabled_only=True):
                if self._stop.is_set():
                    return
                name, (kind, _, target) = source["name"], source["log_source"].partition(":")
                try:
                    if kind == "docker":
                        self._collect_container(name, target)
                    else:
                        self._collect_file(name, target)
                    self.store.mark(name)
                except (SourceError, DockerError) as e:
                    self.store.mark(name, str(e))
                except Exception as e:
                    log.exception("Could not collect %s", name)
                    self.store.mark(name, f"{type(e).__name__}: {e}")

    def discover(self) -> None:
        """Every container shows up as a source without anyone typing its name."""
        try:
            self.containers = self.docker.containers()
            self.docker_error = ""
        except DockerError as e:
            self.containers, self.docker_error = [], str(e)
        auto = self.db.get_setting("auto_enable", "true") == "true"
        rows = self.db.sources()
        known, names = {s["log_source"] for s in rows}, {s["name"] for s in rows}
        me = socket.gethostname()
        for c in self.containers:
            source = f"docker:{c['name']}"
            if source in known:
                continue
            name = c["name"] if c["name"] not in names else f"{c['name']}-container"
            # Reading its own output would feed Loggy's log lines back into Loggy.
            itself = c["id"].startswith(me) and len(me) >= 12
            self.db.add_source(name, source, enabled=auto and not itself)
        syslog = next((p for root in self.cfg.file_roots if (p := root / "syslog").exists()), None)
        if syslog and f"file:{syslog}" not in known:
            self.db.add_source("syslog", f"file:{syslog}", enabled=auto)

    # ---- docker -----------------------------------------------------------

    def container_details(self, container_id: str, fresh: bool = False) -> dict:
        if fresh or container_id not in self._details:
            self._details[container_id] = self.docker.details(container_id)
        return self._details[container_id]

    def _collect_container(self, name: str, target: str) -> None:
        if self.docker_error:
            raise SourceError(self.docker_error)
        container = next((c for c in self.containers if c["name"] == target), None)
        if not container:
            raise SourceError(f"There is no container called {target} right now.")
        last = int(self.store.position(name) or 0) or (time.time_ns() - self.cfg.backfill_hours * 3600 * 10**9)
        tty = self.container_details(container["id"])["tty"]
        rows, seen = [], 0
        since = f"{last // 10**9}.{last % 10**9:09d}"
        for raw in self.docker.logs(container["id"], since, tty):
            stamp, _, text = raw.decode("utf-8", "replace").partition(" ")
            try:
                ns = docker_time_ns(stamp)
            except ValueError:
                continue
            if ns <= last:
                continue  # `since` is inclusive
            newest = max(newest, ns) if rows else ns
            rows.append((ns // 1_000_000, text))
            seen += 1
            if len(rows) >= BATCH:
                self.store.append(name, rows, str(newest))
                rows = []
                if seen >= MAX_LINES_PER_PASS or self._stop.is_set():
                    return
        if rows:
            self.store.append(name, rows, str(newest))

    # ---- files ------------------------------------------------------------

    def resolve_file(self, target: str) -> Path:
        path = Path(os.path.realpath(target))
        if not any(path.is_relative_to(os.path.realpath(root)) for root in self.cfg.file_roots):
            allowed = " or ".join(str(r) for r in self.cfg.file_roots)
            raise SourceError(f"Log files have to be inside {allowed}.")
        return path

    def _collect_file(self, name: str, target: str) -> None:
        path = self.resolve_file(target)
        state = json.loads(self.store.position(name) or "{}")
        try:
            inode = path.stat().st_ino
            if state and state["inode"] != inode:
                # The file was rotated. Finish the old one first if it is still beside the new one.
                rotated = path.with_name(path.name + ".1")
                if rotated.exists() and rotated.stat().st_ino == state["inode"]:
                    self._read_file(name, rotated, state)
                state = {}
            elif state and path.stat().st_size < state["offset"]:
                state = {}  # truncated in place
            self._read_file(name, path, {"offset": 0, "ts": 0, **state, "inode": inode})
        except FileNotFoundError:
            raise SourceError(f"{path} does not exist inside the Loggy container.") from None
        except PermissionError:
            raise SourceError(f"Loggy is not allowed to read {path}.") from None
        except IsADirectoryError:
            raise SourceError(f"{path} is a folder, not a log file.") from None

    def _read_file(self, name: str, path: Path, state: dict) -> None:
        cutoff = int((time.time() - self.cfg.backfill_hours * 3600) * 1000)
        first_read = state["offset"] == 0
        fallback = state["ts"] or int(path.stat().st_mtime * 1000)
        rows, seen, start = [], 0, state["offset"]
        with open(path, "rb") as f:
            f.seek(state["offset"])
            while line := f.readline(MAX_FILE_LINE):
                if not line.endswith(b"\n") and len(line) < MAX_FILE_LINE:
                    break  # still being written
                text = line.decode("utf-8", "replace")
                # A line with no time of its own (a stack trace) belongs to the line before it.
                # A wrong TZ setting could put lines in the future, where no search would find them.
                ts = fallback = min(parse_time(text) or fallback, int(time.time() * 1000))
                state.update(offset=f.tell(), ts=ts)
                if first_read and ts < cutoff:
                    continue
                rows.append((ts, text))
                seen += 1
                if len(rows) >= BATCH:
                    self.store.append(name, rows, json.dumps(state))
                    rows = []
                    if seen >= MAX_LINES_PER_PASS:
                        return
        if rows or state["offset"] != start:
            self.store.append(name, rows, json.dumps(state))
