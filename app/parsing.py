"""Turn a raw log line into (time, level, message, pattern), and strip secrets on the way in."""

import re
from datetime import datetime, timedelta, timezone

DEBUG, INFO, WARN, ERROR, CRITICAL = 10, 20, 30, 40, 50
LEVEL_NAMES = {DEBUG: "debug", INFO: "info", WARN: "warning", ERROR: "error", CRITICAL: "critical"}
LEVELS = {v: k for k, v in LEVEL_NAMES.items()}
MAX_LINE = 4000

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

# ---- secrets --------------------------------------------------------------

_SECRET_KEY = (
    r"(?:x-)?(?:api[-_]?key|apikey|access[-_]?key|secret[-_]?key|client[-_]?secret|(?:plex|access|refresh|auth|id|bearer|session)?[-_]?token"
    r"|passw(?:or)?d|passphrase|passkey|secret|authkey|torrent_pass|rsskey)"
)
SECRETS = [
    (re.compile(r"\b(authorization[\"']?\s*[:=]\s*[\"']?(?:basic|bearer|token)?\s*)[^\s\"',;]{6,}", re.I), r"\1[redacted]"),
    (re.compile(r"\b(bearer\s+)[A-Za-z0-9._~+/=-]{12,}", re.I), r"\1[redacted]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"), "[redacted]"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|xox[abprs]-[\w-]{10,}|AKIA[0-9A-Z]{16})"), "[redacted]"),
    (re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s/:@\"']*:)[^\s/@\"']+(@)", re.I), r"\1[redacted]\2"),
    # key=value, key: value, "key": "value"
    (re.compile(r"((?<![A-Za-z])" + _SECRET_KEY + r"[\"']?\s*(?:=|:)\s*)(\"[^\"]{3,}\"|'[^']{3,}'|[^\s\"'&,;)}\]]{3,})", re.I), r"\1[redacted]"),
]


def redact(text: str) -> str:
    for pattern, replacement in SECRETS:
        text = pattern.sub(replacement, text)
    return text


# ---- level ----------------------------------------------------------------

_WORDS = {
    CRITICAL: "FATAL|CRITICAL|CRIT|EMERG|EMERGENCY|PANIC|ALERT",
    ERROR: "ERROR|ERR|SEVERE|EROR",
    WARN: "WARNING|WARN|WRN",
    INFO: "INFORMATION|INFO|INF|NOTICE",
    DEBUG: "DEBUG|DBG|TRACE|TRC|VERBOSE|VRB",
}
_BY_WORD = {w: lvl for lvl, words in _WORDS.items() for w in words.split("|")}
_ANY = "|".join(sorted(_BY_WORD, key=len, reverse=True))
# An explicit level: level=error, "level":"warn", [Error], |Warn|, or a bare capitalised ERROR.
EXPLICIT = re.compile(
    rf"(?:\b(?:level|lvl|severity|loglevel)[\"']?\s*[=:]\s*[\"']?(?P<kv>{_ANY})\b)"
    rf"|(?:[\[|<(]\s*(?P<br>{_ANY})\s*[\]|>):])"
    rf"|(?:(?:^|\s)(?P<colon>{_ANY}):)",
    re.I,
)
BARE = re.compile(rf"(?<![\w-])(?P<w>{_ANY})(?![\w-])")
HARMLESS = re.compile(r"\b(?:no|0|zero|without(?: any)?)\s+(?:errors?|failures?|warnings?)\b|\b(?:errors?|failed|failures?|warnings?)\s*[:=]\s*(?:0|none|null|false)\b", re.I)
LOOKS_BAD = re.compile(
    r"\b(?:errors?|exception|traceback|fail(?:ed|ure|s)?|segfault|out of memory|oom-kill\w*|i/o error|unrecoverable"
    r"|corrupt(?:ed|ion)?|no space left|killed process|cannot|unable to)\b", re.I)
LOOKS_ODD = re.compile(r"\b(?:warn(?:ing)?|timed? ?out|timeout|refused|denied|unauthori[sz]ed|unreachable|retry(?:ing)?|deprecated)\b", re.I)


def detect_level(text: str) -> int:
    head = text[:200]
    m = EXPLICIT.search(head)
    if m:
        return _BY_WORD[(m["kv"] or m["br"] or m["colon"]).upper()]
    m = BARE.search(head)
    if m:
        return _BY_WORD[m["w"]]
    text = HARMLESS.sub("", text)
    if LOOKS_BAD.search(text):
        return ERROR
    if LOOKS_ODD.search(text):
        return WARN
    return INFO


# ---- pattern --------------------------------------------------------------

_LEADING_TIME = re.compile(
    r"^[\[(]?(?:\d{4}[-/]\d\d[-/]\d\d[T ]\d\d:\d\d:\d\d(?:[.,]\d+)?(?:Z|\s?[+-]\d\d:?\d\d)?|[A-Z][a-z]{2}\s+\d{1,2}\s\d\d:\d\d:\d\d|\d\d:\d\d:\d\d(?:[.,]\d+)?)[\])]?\s*"
)
_NORMALISE = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<id>"),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"), "<ip>"),
    (re.compile(r"\b(?:0x)?(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b", re.I), "<hex>"),
    (re.compile(r"\d{4}[-/]\d\d[-/]\d\d(?:[T ]\d\d:\d\d(?::\d\d)?(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?)?"), "<time>"),
    (re.compile(r"\d+(?:[.,:]\d+)*"), "<n>"),
    (re.compile(r"\s+"), " "),
]


def pattern_of(message: str) -> str:
    """Collapse the parts that vary, so repeats of one problem group together."""
    text = _LEADING_TIME.sub("", message)
    for pattern, replacement in _NORMALISE:
        text = pattern.sub(replacement, text)
    return text.strip()[:240]


# ---- time -----------------------------------------------------------------

_ISO = re.compile(r"(\d{4})[-/](\d\d)[-/](\d\d)[T ](\d\d):(\d\d):(\d\d)(?:[.,](\d{1,9}))?\s?(Z|[+-]\d\d:?\d\d)?")
_SYSLOG = re.compile(r"^(?:<\d+>)?([A-Z][a-z]{2})\s+(\d{1,2})\s(\d\d):(\d\d):(\d\d)")
_CLF = re.compile(r"\[(\d\d)/([A-Z][a-z]{2})/(\d{4}):(\d\d):(\d\d):(\d\d) ([+-]\d{4})\]")
_MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def _zone(text: str | None):
    if not text:
        return None
    if text == "Z":
        return timezone.utc
    digits = text[1:].replace(":", "")
    delta = timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return timezone(-delta if text[0] == "-" else delta)


def parse_time(line: str, reference: datetime | None = None) -> int | None:
    """Milliseconds since the epoch, or None. A time with no zone is in the server's TZ."""
    head = line[:120]
    try:
        if m := _SYSLOG.match(head):
            if m[1] not in _MONTHS:
                return None
            ref = reference or datetime.now()
            # Syslog has no year. Pick the one that doesn't put the line in the future.
            for year in (ref.year, ref.year - 1):
                try:
                    t = datetime(year, _MONTHS[m[1]], int(m[2]), int(m[3]), int(m[4]), int(m[5]))
                except ValueError:
                    continue  # 29 Feb
                if t <= ref + timedelta(days=1):
                    return int(t.timestamp() * 1000)
            return None
        if m := _ISO.search(head):
            t = datetime(*(int(m[i]) for i in range(1, 7)), tzinfo=_zone(m[8]))
            return int(t.timestamp()) * 1000 + int((m[7] or "0").ljust(3, "0")[:3])
        if (m := _CLF.search(head)) and m[2] in _MONTHS:
            t = datetime(int(m[3]), _MONTHS[m[2]], int(m[1]), int(m[4]), int(m[5]), int(m[6]), tzinfo=_zone(m[7]))
            return int(t.timestamp() * 1000)
    except (ValueError, OverflowError):
        pass
    return None


def clean(text: str) -> str:
    text = CONTROL.sub("", ANSI.sub("", text)).rstrip()
    # Redact before truncating, or a secret cut in half would slip through.
    text = redact(text[: MAX_LINE * 4])
    return text if len(text) <= MAX_LINE else text[:MAX_LINE] + " …[cut]"
