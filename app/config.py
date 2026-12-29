"""Settings that come from the environment. Everything the user edits lives in the database."""

import os
from dataclasses import dataclass, field
from pathlib import Path


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


@dataclass
class Config:
    # DATABASE_PATH is the name Loggy 0.9 used, so old installs keep working.
    db_path: Path = field(
        default_factory=lambda: Path(os.environ.get("DATABASE_PATH") or "/app/data/conversations.db")
    )
    api_key: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", "").strip())
    model: str = field(default_factory=lambda: os.environ.get("CLAUDE_MODEL", "").strip())
    password: str = field(default_factory=lambda: os.environ.get("LOGGY_PASSWORD", ""))
    docker_host: str = field(
        default_factory=lambda: os.environ.get("DOCKER_HOST") or "unix:///var/run/docker.sock"
    )
    # File sources may only point inside these folders.
    file_roots: list[Path] = field(
        default_factory=lambda: [
            Path(p) for p in (os.environ.get("LOG_FILE_ROOTS") or "/var/log:/logs").split(":") if p
        ]
    )
    poll_seconds: int = field(default_factory=lambda: max(5, _int("POLL_SECONDS", 30)))
    backfill_hours: int = field(default_factory=lambda: _int("BACKFILL_HOURS", 72))
    max_log_db_mb: int = field(default_factory=lambda: _int("MAX_LOG_DB_MB", 2048))

    @property
    def logs_db_path(self) -> Path:
        return self.db_path.parent / "logs.db"
