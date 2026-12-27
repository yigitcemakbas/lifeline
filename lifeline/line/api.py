"""The operator's interface to a running gateway: JSON over HTTP, on localhost by default.

    GET  /line                      who is waiting, in order, for every station
    GET  /health
    PUT  /active                    {"active": true}   switch the waiting line on or off
    PUT  /stations/<id>             {"channels": 60}   how many calls it can carry; 0 = down
    PUT  /map                       cells, roads and where help comes from (help.py)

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

from lifeline.line.help import MAX_MAP_BYTES, Distances, read_map

MAX_BODY = 4096


class Api:
    def __init__(
        self,
        host: str,
        port: int,
        loop: asyncio.AbstractEventLoop,
        view: Callable[[], dict[str, Any]],
        set_channels: Callable[[str, int], None],
        set_map: Callable[[bytes, Distances], None],
        set_active: Callable[[bool], None],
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

        one_map = threading.Lock()

        class Handler(BaseHTTPRequestHandler):
            timeout = 10  # a connection that says nothing must not hold a thread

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
                is_map, is_switch = self.path == "/map", self.path == "/active"
                known = is_map or is_switch
                if not known and (not self.path.startswith(prefix) or not station):
                    return self._send(404, {"error": "not found"})
                most = MAX_MAP_BYTES if is_map else MAX_BODY
                if not (length.isascii() and length.isdigit()) or int(length) > most:
                    return self._send(400, {"error": "bad length"})
                body = self.rfile.read(int(length))
                if is_map:
                    with one_map:  # the last map sent is the one that stays
                        try:
                            distances = read_map(body)  # in this thread: calls go on meanwhile
                        except ValueError as e:
                            return self._send(400, {"error": str(e)})
                        on_loop(lambda: set_map(body, distances))
                    stated = distances.stated
                    n = {"cells": len(stated.cells), "help_open": sum(h.open for h in stated.help)}
                    return self._send(200, n)
                if is_switch:
                    try:
                        active = json.loads(body)["active"]
                        if not isinstance(active, bool):
                            raise ValueError
                    except (ValueError, KeyError, TypeError):
                        return self._send(400, {"error": 'send {"active": true} or false'})
                    on_loop(lambda: set_active(active))
                    return self._send(200, {"active": active})
                try:
                    channels = json.loads(body)["channels"]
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
