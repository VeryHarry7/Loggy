"""The three read-only Docker Engine calls Loggy needs. It never creates, changes or stops anything."""

import http.client
import json
import socket
import struct
from collections.abc import Iterator
from urllib.parse import quote, urlencode, urlparse


class DockerError(Exception):
    pass


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


class Docker:
    def __init__(self, host: str, timeout: float = 30):
        self.host, self.timeout = host, timeout

    def _get(self, path: str, **params) -> http.client.HTTPResponse:
        url = urlparse(self.host)
        if url.scheme == "unix":
            conn = _UnixConnection(url.path, self.timeout)
        elif url.scheme in ("tcp", "http"):
            conn = http.client.HTTPConnection(url.hostname, url.port or 2375, timeout=self.timeout)
        else:
            raise DockerError(f"DOCKER_HOST {self.host!r} is not supported. Use unix:// or tcp://.")
        try:
            conn.request("GET", path + ("?" + urlencode(params) if params else ""))
            response = conn.getresponse()
        except FileNotFoundError:
            raise DockerError("The Docker socket is not mounted into the Loggy container.") from None
        except PermissionError:
            raise DockerError("Loggy is not allowed to read the Docker socket.") from None
        except (OSError, http.client.HTTPException) as e:
            raise DockerError(f"Could not reach Docker: {e}") from None
        if response.status != 200:
            body = response.read(2000).decode("utf-8", "replace")
            conn.close()
            try:
                body = json.loads(body)["message"]
            except (ValueError, KeyError, TypeError):
                pass
            raise DockerError(f"Docker said {response.status}: {body.strip()[:200]}")
        return response

    def _json(self, path: str, **params):
        with self._get(path, **params) as r:
            return json.load(r)

    def containers(self) -> list[dict]:
        return [
            {
                "id": c["Id"],
                "name": (c.get("Names") or [c["Id"][:12]])[0].lstrip("/"),
                "image": c.get("Image", ""),
                "state": c.get("State", ""),  # running, exited, restarting...
                "status": c.get("Status", ""),  # "Exited (137) 2 hours ago"
            }
            for c in self._json("/containers/json", all=1)
        ]

    def details(self, container_id: str) -> dict:
        d = self._json(f"/containers/{quote(container_id)}/json")
        state = d.get("State", {})
        return {
            "tty": bool(d.get("Config", {}).get("Tty")),
            "restart_count": d.get("RestartCount", 0),
            "oom_killed": state.get("OOMKilled", False),
            "exit_code": state.get("ExitCode"),
            "started_at": state.get("StartedAt"),
            "finished_at": state.get("FinishedAt"),
            "health": (state.get("Health") or {}).get("Status"),
        }

    def logs(self, container_id: str, since: str, tty: bool) -> Iterator[bytes]:
        """Raw lines, each starting with the RFC 3339 timestamp Docker recorded."""
        path = f"/containers/{quote(container_id)}/logs"
        with self._get(path, stdout=1, stderr=1, timestamps=1, since=since) as r:
            try:
                if tty:
                    yield from _lines(iter(lambda: r.read1(65536), b""))
                else:
                    yield from _demultiplex(r)
            except (OSError, http.client.HTTPException) as e:
                raise DockerError(f"The log stream stopped early: {e}") from None


def _lines(chunks, tail: bytes = b"") -> Iterator[bytes]:
    for chunk in chunks:
        *whole, tail = (tail + chunk).split(b"\n")
        yield from whole
    if tail:
        yield tail


def _demultiplex(r) -> Iterator[bytes]:
    """Docker frames output as [stream, 0, 0, 0, big-endian length] + payload. A line can span frames."""
    tails = {1: b"", 2: b""}
    while header := _read_exactly(r, 8):
        stream, size = header[0], struct.unpack(">I", header[4:])[0]
        *whole, tails[stream] = (tails.get(stream, b"") + _read_exactly(r, size)).split(b"\n")
        yield from whole
    yield from (t for t in tails.values() if t)


def _read_exactly(r, n: int) -> bytes:
    data = b""
    while len(data) < n:
        part = r.read(n - len(data))
        if not part:
            if data:
                raise http.client.IncompleteRead(data)
            return b""
        data += part
    return data
