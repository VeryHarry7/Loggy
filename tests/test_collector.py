import json
import socketserver
import struct
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

import pytest

from app.collector import docker_time_ns


def rfc(ns):
    return datetime.fromtimestamp(ns // 10**9, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{ns % 10**9:09d}Z"


class FakeDocker(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path):
        self.containers, self.lines, self.tty, self.error, self.sinces = [], {}, False, None, []

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def address_string(self):
                return "test"

            def do_GET(self):
                url = urlparse(self.path)
                if outer.error and url.path.endswith("/logs"):
                    return self.reply(500, json.dumps({"message": outer.error}).encode())
                if url.path == "/containers/json":
                    return self.reply(200, json.dumps(outer.containers).encode())
                cid = url.path.split("/")[2]
                if url.path.endswith("/json"):
                    return self.reply(200, json.dumps({"Config": {"Tty": outer.tty}, "State": {}, "RestartCount": 2}).encode())
                since = parse_qs(url.query)["since"][0]
                outer.sinces.append(since)
                whole, _, frac = since.partition(".")
                floor = int(whole) * 10**9 + int(frac or 0)
                out = b""
                for i, (ns, text) in enumerate(x for x in outer.lines.get(cid, []) if x[0] >= floor):
                    data = f"{rfc(ns)} {text}\n".encode()
                    # Split every other line over two frames, as Docker is allowed to.
                    parts = [data] if outer.tty or i % 2 else [data[:40], data[40:]]
                    for p in parts:
                        out += p if outer.tty else struct.pack(">BxxxI", 1 + i % 2 if len(parts) == 1 else 1, len(p)) + p
                self.reply(200, out)

            def reply(self, status, body):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        super().__init__(str(path), Handler)
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    def add(self, name, status="Up 2 hours", state="running"):
        self.containers.append({"Id": name * 4, "Names": [f"/{name}"], "Image": "x", "State": state, "Status": status})


@pytest.fixture
def docker(cfg):
    d = FakeDocker(cfg.docker_host.removeprefix("unix://"))
    yield d
    d.shutdown()
    d.server_close()


def messages(app, **kw):
    rows, _ = app.state.store.search(0, 2**62, limit=10_000, **kw)
    return [r["msg"] for r in rows]


@pytest.mark.parametrize("tty", [False, True])
def test_docker_lines_arrive_once_with_dockers_own_times(app, docker, tty):
    now = time.time_ns()
    docker.tty = tty
    docker.add("nginx")
    docker.lines["nginx" * 4] = [(now - 5_000_000_300, "one"), (now - 5_000_000_200, "two"), (now - 10**9, "three €")]
    c = app.state.collector
    c.run_once()
    c.run_once()
    assert messages(app) == ["one", "two", "three €"]
    # Two lines in the same microsecond, right after the last one seen.
    docker.lines["nginx" * 4] += [(now - 10**9 + 1, "four"), (now - 10**9 + 2, "five")]
    c.run_once()
    assert messages(app) == ["one", "two", "three €", "four", "five"]
    row = app.state.store.search(0, 2**62)[0][0]
    assert row["ts"] == (now - 5_000_000_300) // 10**6


def test_syslog_is_found_only_in_the_allowed_folders(app, docker, logdir):
    app.state.collector.run_once()
    assert app.state.db.sources() == []
    (logdir / "syslog").write_text("Dec 28 10:00:00 tower kernel: hello\n")
    app.state.collector.run_once()
    app.state.collector.run_once()
    assert [s["log_source"] for s in app.state.db.sources()] == [f"file:{logdir}/syslog"]


def test_new_containers_are_found_and_choices_are_kept(app, docker):
    docker.add("a")
    c = app.state.collector
    c.run_once()
    with app.state.db.tx() as t:
        t.execute("UPDATE monitored_services SET enabled=0")
    docker.add("b")
    c.run_once()
    assert [(s["name"], s["enabled"]) for s in app.state.db.sources()] == [("a", 0), ("b", 1)]
    app.state.db.set_setting("auto_enable", "false")
    docker.add("c")
    c.run_once()
    assert app.state.db.sources()[-1]["enabled"] == 0


def test_problems_are_reported_per_source(app, docker, logdir):
    docker.add("a")
    docker.error = "configured logging driver does not support reading"
    app.state.db.add_source("gone", "docker:gone", True)
    app.state.db.add_source("outside", "file:/etc/passwd", True)
    (logdir / "link.log").symlink_to("/etc/passwd")
    app.state.db.add_source("link", f"file:{logdir}/link.log", True)
    app.state.collector.run_once()
    errors = {k: v["error"] for k, v in app.state.store.coverage().items()}
    assert "does not support reading" in errors["a"]
    assert "no container called gone" in errors["gone"]
    assert "have to be inside" in errors["outside"] and "have to be inside" in errors["link"]
    docker.error = None
    app.state.collector.run_once()
    assert app.state.store.coverage()["a"]["error"] == ""


def test_no_docker_socket_is_explained(app):
    app.state.collector.run_once()
    assert "not mounted" in app.state.collector.docker_error


def test_files_are_followed_through_rotation(app, logdir):
    f = logdir / "app.log"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    f.write_text(f"2001-01-01 00:00:00 ancient\n{stamp} first\n  at Foo.bar\n{stamp} half a li")
    app.state.db.add_source("app", f"file:{f}", True)
    run = app.state.collector.run_once
    run()
    assert messages(app) == [f"{stamp} first", "  at Foo.bar"]
    with f.open("a") as h:
        h.write("ne\nlast before rotation\n")
    f.rename(logdir / "app.log.1")
    f.write_text("after rotation\n")
    run()
    run()
    assert messages(app)[2:] == [f"{stamp} half a line", "last before rotation", "after rotation"]
    f.write_text("x\n")  # truncated in place
    run()
    assert messages(app)[-1] == "x"


def test_lines_from_the_future_can_still_be_found(app, logdir):
    (logdir / "a.log").write_text("2099-01-01 00:00:00 hello\n")
    app.state.db.add_source("a", f"file:{logdir}/a.log", True)
    app.state.collector.run_once()
    assert app.state.store.search(0, int(time.time() * 1000) + 1)[1] == 1


def test_docker_time_keeps_nanoseconds():
    assert docker_time_ns("1970-01-01T00:00:01.000000001Z") == 1_000_000_001
    assert docker_time_ns("1970-01-01T00:00:01Z") == 1_000_000_000
    assert docker_time_ns("1970-01-01T00:00:01.5Z") == 1_500_000_000


def test_prune_by_age_and_by_size(app, seed):
    seed("a", [(60 * 24 * 30, "old"), (1, "new")])
    app.state.store.prune(14, 1000)
    assert messages(app) == ["new"]
    seed("a", [(i / 1000, "y" * 1500) for i in range(3000)])
    app.state.store.prune(14, 1)
    assert app.state.store.used_bytes() <= 1024 * 1024
