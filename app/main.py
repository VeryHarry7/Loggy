"""HTTP API and wiring."""

import asyncio
import base64
import json
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

import anthropic
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, agent
from .collector import Collector, SourceError
from .config import Config
from .db import Database
from .docker_api import Docker
from .logstore import LogStore
from .parsing import LEVEL_NAMES, LEVELS
from .tools import Toolbox

log = logging.getLogger("loggy")
STATIC = Path(__file__).resolve().parent.parent / "static"
KEY_PATTERN = r"^sk-ant-[A-Za-z0-9_-]{10,}$"


class Ask(BaseModel):
    conversation_id: int | None = None
    # Empty means: try the last question again.
    message: str = Field("", max_length=20_000)


class SourceIn(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
    path: str = Field(min_length=2, max_length=500)


class SourcePatch(BaseModel):
    enabled: bool


class ConversationPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    is_archived: bool | None = None


class SettingsIn(BaseModel):
    api_key: str | None = Field(None, max_length=300)  # "" removes the stored key
    model: str | None = None
    budget_usd: float | None = Field(None, ge=0.01, le=20)
    retention_days: int | None = Field(None, ge=1, le=365)
    auto_enable: bool | None = None
    user_context: str | None = Field(None, max_length=10_000)


class Run:
    """One question being answered. It keeps going if the browser goes away."""

    def __init__(self):
        self.events: list[dict] = []
        self.changed = asyncio.Condition()
        self.done = False
        self.task: asyncio.Task | None = None

    async def emit(self, event: dict) -> None:
        async with self.changed:
            self.events.append(event)
            self.changed.notify_all()

    async def finish(self) -> None:
        async with self.changed:
            self.done = True
            self.changed.notify_all()

    async def stream(self):
        sent = 0
        while True:
            async with self.changed:
                if sent == len(self.events) and not self.done:
                    try:
                        await asyncio.wait_for(self.changed.wait(), 15)
                    except TimeoutError:
                        pass
                fresh, done = self.events[sent:], self.done
            sent += len(fresh)
            if not fresh and not done:
                yield ": still working\n\n"  # keeps reverse proxies from closing the connection
            for event in fresh:
                yield f"data: {json.dumps(event)}\n\n"
            if done and sent == len(self.events):
                return


def create_app(cfg: Config | None = None, collect: bool = True, client_factory=None) -> FastAPI:
    cfg = cfg or Config()
    make_client = client_factory or (lambda key: anthropic.AsyncAnthropic(api_key=key, timeout=180))
    db = Database(cfg.db_path)
    store = LogStore(cfg.logs_db_path)
    collector = Collector(cfg, db, store, Docker(cfg.docker_host))
    toolbox = Toolbox(db, store, collector)
    runs: dict[int, Run] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if collect:
            collector.start()
        yield
        for run in list(runs.values()):
            if run.task:
                run.task.cancel()
        await asyncio.to_thread(collector.stop)

    app = FastAPI(title="Loggy", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db, app.state.store, app.state.collector, app.state.runs = db, store, collector, runs

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.url.path != "/api/health":
            if cfg.password and not _password_ok(request, cfg.password):
                return Response("Password needed", 401, {"WWW-Authenticate": 'Basic realm="Loggy", charset="UTF-8"'})
            if request.method not in ("GET", "HEAD") and not _same_origin(request):
                return JSONResponse({"detail": "This request came from another website."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
            "manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/static/icon"):
            response.headers["Cache-Control"] = "no-cache" if request.url.path.startswith("/static") else "no-store"
        return response

    def api_key() -> str:
        return db.get_setting("anthropic_api_key").strip() or cfg.api_key

    def model() -> str:
        return agent.pick_model(db.get_setting("model"), cfg.model)

    def need_conversation(cid: int) -> dict:
        found = db.conversation(cid)
        if not found:
            raise HTTPException(404, "That conversation does not exist.")
        return found

    # ---- pages and status -------------------------------------------------

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/health")
    def health():
        return {"status": "healthy", "version": __version__}

    @app.get("/api/overview")
    def overview(hours: Annotated[int, Query(ge=1, le=720)] = 24):
        now = int(time.time() * 1000)
        since = now - hours * 3_600_000
        enabled = [s["name"] for s in db.sources(enabled_only=True)]
        counts = {k: v for k, v in store.summary(since, now + 1).items() if k in enabled}
        return {
            "version": __version__,
            "has_key": bool(api_key()),
            "docker_error": collector.docker_error,
            "sources": len(enabled),
            "lines": sum(c["lines"] for c in counts.values()),
            "errors": sum(c["errors"] for c in counts.values()),
            "warnings": sum(c["warnings"] for c in counts.values()),
            "problems": store.patterns(since, now + 1, enabled, limit=12),
            "stopped": [
                {"name": c["name"], "status": c["status"]}
                for c in collector.containers
                if c["state"] in ("restarting", "dead") or re.match(r"Exited \((?!0\)|143\))", c["status"])
            ],
        }

    @app.get("/api/logs")
    def logs(
        q: str = "",
        source: str = "",
        level: Literal["", "info", "warning", "error", "critical"] = "",
        hours: Annotated[float, Query(gt=0, le=8760)] = 24,
        limit: Annotated[int, Query(ge=1, le=1000)] = 300,
    ):
        now = int(time.time() * 1000)
        rows, total = store.search(
            now - int(hours * 3_600_000), now + 1, [source] if source else None, LEVELS.get(level, 0), [q] if q else None, limit=limit
        )
        return {"total": total, "lines": [{**r, "level": LEVEL_NAMES[r["level"]]} for r in rows]}

    # ---- sources ----------------------------------------------------------

    @app.get("/api/sources")
    def sources():
        now, coverage = int(time.time() * 1000), store.coverage()
        counts = store.summary(now - 86_400_000, now + 1)
        states = {c["name"]: c for c in collector.containers}
        out = []
        for s in db.sources():
            kind, _, target = s["log_source"].partition(":")
            held = coverage.get(s["name"], {})
            out.append(
                {
                    "name": s["name"],
                    "kind": kind,
                    "target": target,
                    "enabled": bool(s["enabled"]),
                    "status": states.get(target, {}).get("status", "") if kind == "docker" else "",
                    "error": held.get("error", "") if s["enabled"] else "",
                    "last_ts": held.get("last_ts"),
                    "lines_24h": counts.get(s["name"], {}).get("lines", 0),
                }
            )
        return {
            "sources": out,
            "docker_error": collector.docker_error,
            "file_roots": [str(r) for r in cfg.file_roots],
            "used_mb": round(store.used_bytes() / 1024 / 1024, 1),
        }

    @app.post("/api/sources", status_code=201)
    def add_source(body: SourceIn):
        try:
            collector.resolve_file(body.path)
        except SourceError as e:
            raise HTTPException(400, str(e)) from None
        if not db.add_source(body.name, f"file:{body.path}", enabled=True):
            raise HTTPException(409, "There is already a source with that name.")
        collector.nudge()
        return {"ok": True}

    @app.patch("/api/sources/{name}")
    def patch_source(name: str, body: SourcePatch):
        with db.tx() as c:
            if not c.execute("UPDATE monitored_services SET enabled=? WHERE name=?", (int(body.enabled), name)).rowcount:
                raise HTTPException(404, "That source does not exist.")
        collector.nudge()
        return {"ok": True}

    @app.delete("/api/sources/{name}")
    def delete_source(name: str):
        with db.tx() as c:
            c.execute("DELETE FROM monitored_services WHERE name=?", (name,))
        store.forget(name)
        return {"ok": True}

    # ---- settings ---------------------------------------------------------

    @app.get("/api/settings")
    def get_settings():
        key, stored = api_key(), db.get_setting("anthropic_api_key").strip()
        usage = db.query(
            """SELECT COALESCE(SUM(cost),0) total, COALESCE(SUM(CASE WHEN timestamp >= ? THEN cost END),0) month
               FROM messages""",
            (time.strftime("%Y-%m-01"),),
        )[0]
        return {
            "key_hint": f"…{key[-4:]}" if key else "",
            "key_from": "settings" if stored else "environment" if key else "",
            "model": model(),
            "models": [{"id": i, "name": m["name"], "hint": m["hint"]} for i, m in agent.MODELS.items()],
            "budget_usd": float(db.get_setting("budget_usd", "0.25")),
            "retention_days": collector.retention_days(),
            "auto_enable": db.get_setting("auto_enable", "true") == "true",
            "user_context": db.get_setting("user_context"),
            "spent_total": usage["total"],
            "spent_month": usage["month"],
        }

    @app.put("/api/settings")
    async def put_settings(body: SettingsIn):
        if body.model is not None and body.model not in agent.MODELS:
            raise HTTPException(400, "Loggy does not know that model.")
        if body.api_key:
            key = body.api_key.strip()
            if not re.match(KEY_PATTERN, key):
                raise HTTPException(400, "That does not look like an Anthropic API key. They start with sk-ant-.")
            try:
                # Listing models checks the key without spending anything.
                await make_client(key).models.list(limit=1)
            except anthropic.AuthenticationError:
                raise HTTPException(400, "Anthropic did not accept this key, so it was not saved.") from None
            except anthropic.APIError as e:
                raise HTTPException(502, f"The key could not be checked, so it was not saved. {agent.explain(e)}") from None
            body.api_key = key
        names = {"api_key": "anthropic_api_key"}
        for field, value in body.model_dump(exclude_none=True).items():
            db.set_setting(names.get(field, field), str(value).lower() if isinstance(value, bool) else str(value))
        return get_settings()

    # ---- conversations ----------------------------------------------------

    @app.get("/api/conversations")
    def list_conversations():
        return [{**c, "is_archived": bool(c["is_archived"])} for c in db.conversations()]

    @app.get("/api/conversations/{cid}")
    def get_conversation(cid: int):
        conversation = need_conversation(cid)
        keys = ("id", "role", "content", "timestamp", "cost", "meta")
        return {
            "id": cid,
            "title": conversation["title"],
            "is_archived": bool(conversation["is_archived"]),
            "running": cid in runs,
            "messages": [{k: m[k] for k in keys} for m in db.messages(cid)],
        }

    @app.patch("/api/conversations/{cid}")
    def patch_conversation(cid: int, body: ConversationPatch):
        need_conversation(cid)
        with db.tx() as c:
            if body.title is not None:
                c.execute("UPDATE conversations SET title=? WHERE id=?", (body.title, cid))
            if body.is_archived is not None:
                c.execute("UPDATE conversations SET is_archived=? WHERE id=?", (int(body.is_archived), cid))
        return {"ok": True}

    @app.delete("/api/conversations/{cid}")
    async def delete_conversation(cid: int):
        if cid in runs:
            raise HTTPException(409, "Stop the answer first.")
        with db.tx() as c:
            c.execute("DELETE FROM conversations WHERE id=?", (cid,))
        return {"ok": True}

    @app.get("/api/conversations/{cid}/export")
    def export(cid: int):
        conversation = need_conversation(cid)
        parts = [f"# {conversation['title']}\n"]
        for m in db.messages(cid):
            parts.append(f"## {'You' if m['role'] == 'user' else 'Loggy'} ({m['timestamp'][:16].replace('T', ' ')} UTC)\n\n{m['content']}\n")
            if steps := m["meta"].get("steps"):
                parts.append("What Loggy looked at:\n\n" + "\n".join(f"- {s['note']}" for s in steps) + "\n")
        return PlainTextResponse(
            "\n".join(parts), media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="loggy-{cid}.md"'}
        )

    # ---- asking -----------------------------------------------------------

    def usable(cid: int) -> list[dict]:
        """Failed attempts stay visible to the user, but are not part of what Claude is told."""
        return [m for m in db.messages(cid) if not m["meta"].get("error")]

    @app.post("/api/ask")
    async def ask(body: Ask):
        key, text = api_key(), body.message.strip()
        if not key:
            raise HTTPException(400, "Add your Anthropic API key under Settings first.")
        cid = body.conversation_id
        if cid is not None:
            need_conversation(cid)
            if cid in runs:
                raise HTTPException(409, "Loggy is still answering the last question.")
        if not text:
            earlier = usable(cid) if cid is not None else []
            if not earlier or earlier[-1]["role"] != "user":
                raise HTTPException(400, "Type a question first.")
        else:
            if cid is None:
                title = " ".join(text.split())
                cid = db.create_conversation(title if len(title) <= 70 else title[:69] + "…")
            db.add_message(cid, "user", text)
        run = runs[cid] = Run()
        await run.emit({"type": "start", "conversation_id": cid})
        run.task = asyncio.create_task(work(cid, key, run))
        return StreamingResponse(run.stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    async def work(cid: int, key: str, run: Run) -> None:
        result: dict = {}
        error = ""
        try:
            async with make_client(key) as client:
                await agent.answer(
                    client, model(), usable(cid), db.get_setting("user_context"), toolbox,
                    float(db.get_setting("budget_usd", "0.25")), run.emit, result,
                )  # fmt: skip
        except agent.AskError as e:
            error = str(e)
        except asyncio.CancelledError:
            error = "Stopped."
        except Exception:
            log.exception("Answering failed")
            error = "Something went wrong inside Loggy. The container log has the details."
        text, usage = result.get("text", "").strip(), result.get("usage", {})
        meta = {"steps": result.get("steps", []), "model": result.get("model", "")}
        if error:
            meta["error"] = error
        try:
            # A failed attempt that cost money or found something is still recorded.
            if text or (error and usage.get("cost")):
                db.add_message(cid, "assistant", text or f"*{error}*", usage, meta)
        except Exception:
            log.exception("Could not save the answer")
            error = error or "The answer could not be saved."
        runs.pop(cid, None)
        await run.emit({"type": "error", "message": error} if error else {"type": "done"})
        await run.finish()

    @app.post("/api/conversations/{cid}/stop")
    async def stop(cid: int):
        if (run := runs.get(cid)) and run.task:
            run.task.cancel()
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def _password_ok(request: Request, password: str) -> bool:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        given = base64.b64decode(value).partition(b":")[2]
    except ValueError:
        return False
    return secrets.compare_digest(given, password.encode())


def _same_origin(request: Request) -> bool:
    """Browsers always say where a cross-site write comes from. Tools like curl send nothing, and that is fine."""
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return False
    origin = request.headers.get("origin")
    return not origin or urlparse(origin).netloc in (request.headers.get("host"), request.headers.get("x-forwarded-host"))
