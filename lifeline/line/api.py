"""The operator's interface to a running gateway: JSON over HTTP, on localhost by default.

    GET  /line                      who is waiting, in order, for every station
    GET  /health
    PUT  /stations/<id>             {"channels": 60}   how many calls it can carry; 0 = down

With a token set, every request needs `Authorization: Bearer <token>`.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import threading
from collections.abc import Callable
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote

MAX_BODY = 4096


class Api:
    def __init__(
        self,
        host: str,
        port: int,
        loop: asyncio.AbstractEventLoop,
        view: Callable[[], dict[str, Any]],
        set_channels: Callable[[str, int], None],
        token: str = "",
    ) -> None:
        def on_loop(fn: Callable[[], Any]) -> Any:
            """The line belongs to the event loop's thread; run everything there."""
            done: Future[Any] = Future()

            def call() -> None:
                try:
                    done.set_result(fn())
                except Exception as e:  # noqa: BLE001 - reported to the HTTP client
                    done.set_exception(e)

            loop.call_soon_threadsafe(call)
            return done.result(timeout=5)

        class Handler(BaseHTTPRequestHandler):
            def _send(self, code: int, body: dict[str, Any]) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def _allowed(self) -> bool:
                sent = self.headers.get("Authorization", "")
                if token and not hmac.compare_digest(sent.encode(), f"Bearer {token}".encode()):
                    self._send(401, {"error": "token required"})
                    return False
                return True

            def do_GET(self) -> None:
                if not self._allowed():
                    return
                if self.path == "/health":
                    self._send(200, {"ok": True})
                elif self.path == "/line":
                    self._send(200, on_loop(view))
                else:
                    self._send(404, {"error": "not found"})

            def do_PUT(self) -> None:
                if not self._allowed():
                    return
                prefix = "/stations/"
                station = unquote(self.path[len(prefix) :])
                length = self.headers.get("Content-Length", "")
                if not self.path.startswith(prefix) or not station:
                    return self._send(404, {"error": "not found"})
                if not length.isdigit() or int(length) > MAX_BODY:
                    return self._send(400, {"error": "bad length"})
                try:
                    channels = json.loads(self.rfile.read(int(length)))["channels"]
                    if isinstance(channels, bool) or not isinstance(channels, int) or channels < 0:
                        raise ValueError
                except (ValueError, KeyError, TypeError):
                    return self._send(400, {"error": 'send {"channels": <whole number>}'})
                on_loop(lambda: set_channels(station, channels))
                self._send(200, {"station": station, "channels": channels})

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
