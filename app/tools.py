"""What Claude can do: look at the logs held locally. Every tool is read-only."""

import re
from datetime import datetime

from .collector import Collector
from .db import Database
from .docker_api import DockerError
from .logstore import LogStore
from .parsing import INFO, LEVEL_NAMES, LEVELS

MAX_LINES = 200
MAX_CHARS = 24_000
LINE_CHARS = 600

_WHEN = {
    "type": "string",
    "description": "Either relative to now, like '30m', '6h' or '2d', or a local time like '2026-01-31T14:05'.",
}
_SOURCES = {"type": "array", "items": {"type": "string"}, "description": "Source names. Leave out for all of them."}
_LEVEL = {"type": "string", "enum": ["info", "warning", "error", "critical"], "description": "Lowest level to include."}


def _tool(name, description, properties, required=()):
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False,
        },
    }


TOOLS = [
    _tool(
        "overview",
        "Start here for most questions. Per source: line, warning and error counts, how far back the logs go, whether "
        "collection is working, and the container's state, exit code, restarts and out-of-memory kills.",
        {"since": _WHEN},
        ["since"],
    ),
    _tool(
        "find_problems",
        "Warnings and errors grouped by pattern, with counts, first and last time, one example each, and whether the "
        "pattern is new. The cheapest way to see what is wrong before reading single lines.",
        {"since": _WHEN, "until": _WHEN, "sources": _SOURCES, "min_level": _LEVEL},
        ["since"],
    ),
    _tool(
        "search_logs",
        "Find lines containing any of the given texts (case-insensitive, plain text and not regex). Says how many "
        "matched in total, so a cut-off result is never mistaken for the whole.",
        {
            "terms": {"type": "array", "items": {"type": "string"}, "description": "A line matches if it contains any of these."},
            "exclude": {"type": "array", "items": {"type": "string"}, "description": "Skip lines containing any of these."},
            "since": _WHEN,
            "until": _WHEN,
            "sources": _SOURCES,
            "min_level": _LEVEL,
            "limit": {"type": "integer", "description": f"Up to {MAX_LINES}. Default 60. The newest matches are kept."},
        },
        ["terms", "since"],
    ),
    _tool(
        "read_logs",
        "Read every line around one moment, across sources in time order. Use it to see what led up to an error and "
        "what else happened at that time.",
        {
            "around": {"type": "string", "description": "Local time like '2026-01-31T14:05:10'."},
            "minutes": {"type": "number", "description": "Minutes to read on each side. Default 2."},
            "sources": _SOURCES,
        },
        ["around"],
    ),
    _tool(
        "timeline",
        "Count matching lines over time. Use it to find when something started, stopped, or whether it repeats on a schedule.",
        {
            "since": _WHEN,
            "until": _WHEN,
            "terms": {"type": "array", "items": {"type": "string"}, "description": "Only count lines containing any of these."},
            "sources": _SOURCES,
            "min_level": _LEVEL,
        },
        ["since"],
    ),
]


class ToolError(Exception):
    """Shown to Claude so it can correct the call."""


def parse_when(text: str, now_ms: int) -> int:
    text = text.strip()
    if text.lower() == "now":
        return now_ms
    if m := re.fullmatch(r"-?(\d+(?:\.\d+)?)\s*([mhdw])(?:\s*ago)?", text, re.I):
        return now_ms - int(float(m[1]) * {"m": 60, "h": 3600, "d": 86400, "w": 604800}[m[2].lower()] * 1000)
    try:
        return int(datetime.fromisoformat(text).timestamp() * 1000)
    except (ValueError, OverflowError):
        raise ToolError(f"Could not read the time {text!r}. Use '6h', '2d' or '2026-01-31T14:05'.") from None


def stamp(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


_TYPES = {"string": str, "integer": int, "number": (int, float), "array": list}


def validate(name: str, args) -> dict:
    schema = next((t["input_schema"] for t in TOOLS if t["name"] == name), None)
    if schema is None:
        raise ToolError(f"There is no tool called {name}.")
    if not isinstance(args, dict):
        raise ToolError("The arguments have to be an object.")
    for key in schema["required"]:
        if key not in args:
            raise ToolError(f"{key} is required.")
    for key, value in args.items():
        spec = schema["properties"].get(key)
        if spec is None:
            raise ToolError(f"{name} does not take {key}.")
        if not isinstance(value, _TYPES[spec["type"]]) or isinstance(value, bool):
            raise ToolError(f"{key} has to be a {spec['type']}.")
        if spec["type"] == "array" and not all(isinstance(v, str) and v for v in value):
            raise ToolError(f"{key} has to be a list of non-empty texts.")
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError(f"{key} has to be one of {', '.join(spec['enum'])}.")
    return args


class Toolbox:
    def __init__(self, db: Database, store: LogStore, collector: Collector):
        self.db, self.store, self.collector = db, store, collector

    def run(self, name: str, args: dict, now_ms: int) -> tuple[str, str]:
        """Returns (text for Claude, a short line telling the user what was looked at)."""
        validate(name, args)
        return getattr(self, "_" + name)(args, now_ms)

    # ---- shared -----------------------------------------------------------

    def _sources(self, args) -> list[str]:
        # Only what the user switched on. Turning a source off keeps it away from Claude at once.
        enabled = [s["name"] for s in self.db.sources(enabled_only=True)]
        wanted = args.get("sources")
        if not wanted:
            return enabled
        by_lower = {n.lower(): n for n in enabled}
        unknown = [w for w in wanted if w.lower() not in by_lower]
        if unknown:
            raise ToolError(f"Not a source: {', '.join(unknown)}. The sources are: {', '.join(enabled) or 'none'}.")
        return [by_lower[w.lower()] for w in wanted]

    @staticmethod
    def _range(args, now_ms):
        since = parse_when(args["since"], now_ms)
        until = parse_when(args["until"], now_ms) if args.get("until") else now_ms + 1
        if since >= until:
            raise ToolError("since has to be before until.")
        return since, until

    @staticmethod
    def _label(sources, args) -> str:
        return ", ".join(sources) if args.get("sources") else "all sources"

    @staticmethod
    def _render(rows, total) -> str:
        lines, size = [], 0
        for r in rows:
            msg = r["msg"] if len(r["msg"]) <= LINE_CHARS else r["msg"][:LINE_CHARS] + " …[cut]"
            line = f"{stamp(r['ts'])} [{r['source']}] {LEVEL_NAMES[r['level']]}: {msg}"
            size += len(line) + 1
            if size > MAX_CHARS:
                break
            lines.append(line)
        head = f"Showing {len(lines)} of {total} matching lines."
        if len(lines) < total:
            head += " This is NOT everything. Narrow the time, sources or terms to see the rest."
        return head + "\n" + "\n".join(lines)

    # ---- tools ------------------------------------------------------------

    def _overview(self, args, now_ms):
        since = parse_when(args["since"], now_ms)
        counts, coverage = self.store.summary(since, now_ms + 1), self.store.coverage()
        containers = {c["name"]: c for c in self.collector.containers}
        out = [f"From {stamp(since)} to {stamp(now_ms)} (local time)."]
        if self.collector.docker_error:
            out.append(f"Docker is not reachable: {self.collector.docker_error}")
        for s in self.db.sources(enabled_only=True):
            name, (kind, _, target) = s["name"], s["log_source"].partition(":")
            n, held = counts.get(name, {}), coverage.get(name, {})
            line = f"- {name}: {n.get('lines', 0)} lines, {n.get('errors', 0)} errors, {n.get('warnings', 0)} warnings"
            line += f"; logs held since {stamp(held['first_ts'])}" if held.get("first_ts") else "; no logs held"
            if held.get("error"):
                line += f"; COLLECTION PROBLEM: {held['error']}"
            if kind == "docker" and (c := containers.get(target)):
                line += f"; container {c['status']}"
                try:
                    d = self.collector.container_details(c["id"], fresh=True)
                    if d["restart_count"]:
                        line += f", restarted {d['restart_count']} times"
                    if d["oom_killed"]:
                        line += ", KILLED FOR RUNNING OUT OF MEMORY"
                    if d["health"] and d["health"] != "none":
                        line += f", health {d['health']}"
                except DockerError:
                    pass
            out.append(line)
        return "\n".join(out), f"Checked every source since {stamp(since)}"

    def _find_problems(self, args, now_ms):
        since, until = self._range(args, now_ms)
        sources = self._sources(args)
        rows = self.store.patterns(since, until, sources, LEVELS[args.get("min_level", "warning")], limit=30)
        note = f"Grouped problems in {self._label(sources, args)} since {stamp(since)}"
        if not rows:
            return "No warnings or errors in that range.", note
        out = [f"{len(rows)} patterns" + (" (the top 30, there may be more)" if len(rows) == 30 else "") + ":"]
        for r in rows:
            out.append(
                f"- [{r['source']}] {LEVEL_NAMES[r['level']]} ×{r['count']}{' NEW' if r['is_new'] else ''}, "
                f"{stamp(r['first_ts'])} to {stamp(r['last_ts'])}: {r['example'][:LINE_CHARS]}"
            )
        return "\n".join(out), note

    def _search_logs(self, args, now_ms):
        since, until = self._range(args, now_ms)
        sources = self._sources(args)
        if not args["terms"]:
            raise ToolError("Give at least one term.")
        limit = max(1, min(args.get("limit", 60), MAX_LINES))
        level = LEVELS[args["min_level"]] if "min_level" in args else 0
        rows, total = self.store.search(since, until, sources, level, args["terms"], args.get("exclude"), limit)
        terms = ", ".join(f"“{t}”" for t in args["terms"])
        note = f"Searched {self._label(sources, args)} for {terms}: {total} matches"
        return (self._render(rows, total) if rows else "Nothing matched."), note

    def _read_logs(self, args, now_ms):
        middle = parse_when(args["around"], now_ms)
        half = int(max(0.1, min(args.get("minutes", 2), 720)) * 60_000)
        sources = self._sources(args)
        # Half from each side, so a busy period cannot push out the moment that was asked for.
        before, n1 = self.store.search(middle - half, middle, sources, limit=MAX_LINES // 2)
        after, n2 = self.store.search(middle, middle + half, sources, limit=MAX_LINES // 2, newest=False)
        note = f"Read {self._label(sources, args)} around {stamp(middle)}"
        if not before and not after:
            return "No lines in that window.", note
        while sum(min(len(r["msg"]), LINE_CHARS) + 60 for r in before + after) > MAX_CHARS:
            if len(before) >= len(after):
                before.pop(0)
            else:
                after.pop()
        return self._render(before + after, n1 + n2), note

    def _timeline(self, args, now_ms):
        since, until = self._range(args, now_ms)
        sources = self._sources(args)
        steps = [60, 300, 900, 1800, 3600, 10800, 21600, 86400]
        bucket = next((s for s in steps if (until - since) / 1000 / s <= 48), steps[-1])
        level = LEVELS[args.get("min_level", "info")]
        rows = self.store.histogram(since, until, bucket * 1000, sources, 0 if level == INFO else level, args.get("terms"))
        note = f"Counted lines over time in {self._label(sources, args)}"
        if not rows:
            return "No matching lines in that range.", note
        out, cut = [f"Lines per {bucket // 60} minutes. Periods with none are left out."], rows[:400]
        for start in dict.fromkeys(r["bucket"] for r in cut):
            out.append(f"{stamp(start)}: " + ", ".join(f"{r['source']} {r['count']}" for r in cut if r["bucket"] == start))
        if len(rows) > len(cut):
            out.append("Cut off here. Ask for fewer sources or a shorter time to see the rest.")
        return "\n".join(out), note
