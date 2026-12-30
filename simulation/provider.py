"""Local, scripted HTTP provider simulator for offline end-to-end tests.

This simulates an HTTP model endpoint. It is not a real provider, makes no
external connection and uses no credential. It binds to 127.0.0.1 only. The
test and smoke results it produces describe the harness against this
simulator, and must never be presented as evidence about a real provider.

Requests are routed by the ``model`` field of the JSON body. Each model has a
script of steps consumed in order; when the script is empty the simulator
answers with a valid success response. Every request is recorded so tests can
assert exactly how many requests reached the endpoint, and with which headers.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

HOST = "127.0.0.1"
GENERATE_PATH = "/v1/generate"


@dataclass(frozen=True)
class Respond:
    """Send a status code and a body (bytes) with optional headers."""
    status: int
    body: bytes = b""
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Success:
    """A valid success response; any field can be overridden to build malformed bodies."""
    output: str = "answer"
    input_tokens: int = 2
    output_tokens: int = 3
    cost: Any = 0.01
    cost_source: str = "simulated"

    def as_response(self) -> Respond:
        payload = {
            "output": self.output,
            "usage": {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens},
            "cost": self.cost,
            "cost_source": self.cost_source,
        }
        return Respond(200, json.dumps(payload).encode("utf-8"), (("Content-Type", "application/json"),))


@dataclass(frozen=True)
class Hang:
    """Accept the request and do not answer until ``release`` is set (or the server stops)."""
    release: threading.Event


@dataclass(frozen=True)
class Drop:
    """Close the connection without writing any response (an interrupted provider)."""


Step = Respond | Success | Hang | Drop


@dataclass(frozen=True)
class RecordedRequest:
    model: str | None
    authorization: str | None
    body: Any


@dataclass
class _State:
    lock: threading.Lock = field(default_factory=threading.Lock)
    scripts: dict[str, list[Step]] = field(default_factory=dict)
    requests: list[RecordedRequest] = field(default_factory=list)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # keep test output quiet
        return

    def do_POST(self):  # noqa: N802 - http.server naming
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body: Any = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = None
        model = body.get("model") if isinstance(body, dict) else None
        state: _State = self.server.state  # type: ignore[attr-defined]

        if self.path != GENERATE_PATH:
            return self._send(Respond(404, b'{"error":"not found"}', (("Content-Type", "application/json"),)))
        authorization = self.headers.get("Authorization")
        expected = self.server.expected_authorization  # type: ignore[attr-defined]
        with state.lock:
            state.requests.append(RecordedRequest(model, authorization, body))
        if expected is not None and authorization != expected:
            # Authentication is checked before any scripted step is consumed.
            return self._send(Respond(401, b'{"error":"invalid credentials"}', (("Content-Type", "application/json"),)))
        with state.lock:
            script = state.scripts.get(model, [])
            step = script.pop(0) if script else None
        if step is None:
            step = Success(output=f"{model}-answer")
        if isinstance(step, Hang):
            step.release.wait(timeout=30)
            return self._drop()
        if isinstance(step, Drop):
            return self._drop()
        if isinstance(step, Success):
            step = step.as_response()
        return self._send(step)

    def _send(self, response: Respond) -> None:
        self.send_response(response.status)
        for name, value in response.headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(response.body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(response.body)

    def _drop(self) -> None:
        self.close_connection = True
        try:
            self.connection.shutdown(2)
        except OSError:
            pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class FakeProvider:
    """Context manager around the scripted server. Port 0 picks a free ephemeral port."""

    def __init__(self, *, expected_authorization: str | None = None) -> None:
        self._server = _Server((HOST, 0), _Handler)
        self._server.state = _State()  # type: ignore[attr-defined]
        self._server.expected_authorization = expected_authorization  # type: ignore[attr-defined]
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        if isinstance(host, bytes):
            host = host.decode("ascii")
        return f"http://{host}:{port}"

    def script(self, model: str, steps: list[Step]) -> None:
        state: _State = self._server.state  # type: ignore[attr-defined]
        with state.lock:
            state.scripts[model] = list(steps)

    def requests(self, model: str | None = None) -> list[RecordedRequest]:
        state: _State = self._server.state  # type: ignore[attr-defined]
        with state.lock:
            return [r for r in state.requests if model is None or r.model == model]

    def __enter__(self) -> "FakeProvider":
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01},
                                        name="fake-provider", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=10)
