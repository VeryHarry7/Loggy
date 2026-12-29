from datetime import datetime, timezone

import pytest

from app.parsing import CRITICAL, DEBUG, ERROR, INFO, WARN, clean, detect_level, parse_time, pattern_of


@pytest.mark.parametrize("line, level", [
    ("[Error] MediaBrowser: Failed to start ffmpeg", ERROR),
    ("[2026-01-02 10:00:00] [INFO] Scan finished, no errors", INFO),
    ("[Info] Import failed files list cleared", INFO),
    ('{"level":"warn","msg":"slow query"}', WARN),
    ("time=2026-01-02 level=debug msg=error handler ready", DEBUG),
    ("Dec 29 01:02:03 Tower kernel: ata3.00: failed command: READ FPDMA QUEUED", ERROR),
    ("2026-01-02 FATAL: database files are incompatible", CRITICAL),
    ("ERROR: relation does not exist", ERROR),
    ("completed with 0 errors", INFO),
    ("errors: 0, warnings: 0", INFO),
    ("connection refused by 10.0.0.2", WARN),
    ("Information about the error-handler plugin", ERROR),
    ("Server started on port 8080", INFO),
])  # fmt: skip
def test_level(line, level):
    assert detect_level(line) == level


@pytest.mark.parametrize("secret, line", [
    ("abcdef0123456789", "GET /api/v3/movie?apikey=abcdef0123456789&x=1"),
    ("abcdef0123456789", "GET /library?X-Plex-Token=abcdef0123456789"),
    ("hunter2!", "login with password=hunter2! failed"),
    ("hunter 2", 'config: {"password": "hunter 2", "user": "bob"}'),
    ("s3cret", "connecting to postgres://bob:s3cret@db:5432/app"),
    ("eyJhbGciOi", "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig"),
    ("dXNlcjpwYXNz", "authorization: Basic dXNlcjpwYXNz"),
    ("sk-ant-api03-abc", "key sk-ant-api03-abcdefghijklmnop was used"),
    ("ghp_", "cloning with ghp_abcdefghijklmnopqrstuvwxyz0123"),
    ("0123abcd", "SONARR__API_KEY: 0123abcd0123abcd"),
    ("0123abcd", "DB_PASSWORD=0123abcd0123abcd"),
])  # fmt: skip
def test_secrets_are_removed(secret, line):
    cleaned = clean(line)
    assert secret not in cleaned and "[redacted]" in cleaned


@pytest.mark.parametrize("line", [
    "tokenizer loaded in 3s", "Invalid password for user bob", "monkey: banana", "https://example.com:8080/path@v2",
])  # fmt: skip
def test_ordinary_text_is_left_alone(line):
    assert clean(line) == line


def test_a_secret_at_the_cut_is_still_removed():
    assert "abcdef" not in clean("x" * 3985 + " password=abcdefghijklmnop")


def test_repeats_share_a_pattern():
    a = pattern_of("2026-01-02 10:00:00 Failed to reach 10.0.0.2:8080 after 3 tries, id 5f2b1c3d-0000-4000-8000-123456789abc")
    b = pattern_of("2026-01-03 11:30:09 Failed to reach 10.0.0.9:9000 after 12 tries, id 6f2b1c3d-0000-4000-8000-123456789abd")
    assert a == b == "Failed to reach <ip> after <n> tries, id <id>"


def test_times():
    ms = lambda *a, tz=None: int(datetime(*a, tzinfo=tz).timestamp() * 1000)  # noqa: E731
    assert parse_time("2026-01-02T03:04:05.678Z hi") == ms(2026, 1, 2, 3, 4, 5, 678000, tz=timezone.utc)
    assert parse_time("2026-01-02 03:04:05,1 hi") == ms(2026, 1, 2, 3, 4, 5, 100000)
    assert parse_time("[2026-01-02T03:04:05+02:00] hi") == ms(2026, 1, 2, 1, 4, 5, tz=timezone.utc)
    assert parse_time('1.2.3.4 - - [02/Jan/2026:03:04:05 +0000] "GET /"') == ms(2026, 1, 2, 3, 4, 5, tz=timezone.utc)
    assert parse_time("    at com.example.Foo(Foo.java:12)") is None
    assert parse_time("2026-13-45 99:99:99") is None


def test_syslog_picks_the_right_year():
    new_year = datetime(2027, 1, 1, 0, 5)
    assert parse_time("Dec 31 23:59:58 Tower kernel: x", new_year) == int(datetime(2026, 12, 31, 23, 59, 58).timestamp() * 1000)
    assert parse_time("Jan  1 00:01:00 Tower kernel: x", new_year) == int(datetime(2027, 1, 1, 0, 1).timestamp() * 1000)
