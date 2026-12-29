"""A stand-in for the Anthropic API that speaks its real streaming format, so tests use the real SDK."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def tool(name, **args):
    return {"type": "tool_use", "name": name, "input": args}


class FakeClaude(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, turns=(), port=0, delay=0.0):
        super().__init__(("127.0.0.1", port), _Handler)
        self.turns = turns if callable(turns) else list(turns)  # each turn: a text, a list of tool() calls, or an int HTTP status
        self.requests, self.delay = [], delay
        self.usage = {"input_tokens": 1000, "output_tokens": 100, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"

    def next_turn(self, body):
        if callable(self.turns):
            return self.turns(body)
        return self.turns.pop(0) if self.turns else "Nothing more to say."


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _error(self, status):
        kind = {401: "authentication_error", 404: "not_found_error", 400: "invalid_request_error"}.get(status, "api_error")
        self._json(status, {"type": "error", "error": {"type": kind, "message": "from the fake"}})

    def _json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if "bad" in str(self.headers.get("authorization")) + str(self.headers.get("x-api-key")):
            return self._error(401)
        self._json(200, {"data": [], "has_more": False, "first_id": None, "last_id": None})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(body)
        turn = self.server.next_turn(body)
        if isinstance(turn, int):
            return self._error(turn)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        calls = isinstance(turn, list)
        usage = self.server.usage
        self._event("message_start", message={
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {**usage, "output_tokens": 1}})  # fmt: skip
        for i, block in enumerate(turn if calls else [turn]):
            if calls:
                self._event("content_block_start", index=i, content_block={**block, "id": f"toolu_{len(self.server.requests)}_{i}", "input": {}})
                self._event("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": json.dumps(block["input"])})
            else:
                self._event("content_block_start", index=i, content_block={"type": "text", "text": ""})
                for at in range(0, len(block), 24):
                    threading.Event().wait(self.server.delay)
                    self._event("content_block_delta", index=i, delta={"type": "text_delta", "text": block[at : at + 24]})
            self._event("content_block_stop", index=i)
        self._event("message_delta", delta={"stop_reason": "tool_use" if calls else "end_turn", "stop_sequence": None},
                    usage={"output_tokens": usage["output_tokens"]})  # fmt: skip
        self._event("message_stop")

    def _event(self, kind, **data):
        try:
            self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode())
            self.wfile.flush()
        except OSError:
            pass
