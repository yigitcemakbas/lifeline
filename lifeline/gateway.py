"""Run Lifeline in the call path of a real SIP network.

    python -m lifeline.gateway --listen 192.0.2.10:5060 --next-hop 192.0.2.20:5060

Phones (or the operator's access proxy) send calls to `--listen`; Lifeline sends them on to
`--next-hop`. Set each station's channels with `--station` or, while running, over HTTP.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from lifeline.ai.groq import LLMError
from lifeline.line.api import Api
from lifeline.line.core import PLACE_S, POPUP_WAIT_S, Line, Read
from lifeline.line.priority import LEVELS
from lifeline.line.reader import AnswerReader
from lifeline.line.reading import AnswerAI, GroqAnswers
from lifeline.line.store import Store
from lifeline.models import SourceRole
from lifeline.sip.message import address, identity
from lifeline.sip.server import Server

log = logging.getLogger("lifeline")


@dataclass
class Config:
    listen: tuple[str, int]
    next_hop: tuple[str, int]
    channels: int = 60
    stations: dict[str, int] = field(default_factory=dict)
    known_lines: dict[str, SourceRole] = field(default_factory=dict)
    popup_wait: float = POPUP_WAIT_S
    place: float = PLACE_S
    domain: str = ""
    trust_identity: bool = False
    api: tuple[str, int] | None = ("127.0.0.1", 8060)
    api_token: str = ""
    state: Path | None = None


class Gateway:
    """Everything wired together; also used by the tests with real sockets."""

    def __init__(self, config: Config, ai: AnswerAI) -> None:
        self.config = config
        self.line = Line(
            config.channels, config.stations, config.known_lines, config.popup_wait, config.place
        )
        self.store = Store(config.state) if config.state else None
        self.reader = AnswerReader(ai, self.line, on_change=self._save)
        self.server = Server(
            self.line,
            config.next_hop,
            *config.listen,
            domain=config.domain,
            trust_identity=config.trust_identity,
            on_read=self._answered,
        )
        self.api: Api | None = None
        self._tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        if self.store and (n := self.store.restore(self.line, time.time())):
            log.info("restored %d place(s) in line", n)
        await loop.create_datagram_endpoint(lambda: self.server, local_addr=self.config.listen)
        if self.config.api:
            self.api = Api(
                *self.config.api, loop, self.view, self.set_channels, self.config.api_token
            )
        self._tasks = [
            loop.create_task(self.server.run()),
            loop.create_task(self.reader.run()),
            loop.create_task(self._keep()),
        ]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.gather(*self._tasks, return_exceptions=True)
        if self.server.transport:
            self.server.transport.close()
        if self.api:
            await asyncio.to_thread(self.api.close)

    async def _keep(self) -> None:
        """Save waiting places every few seconds, so a restart loses nobody's place."""
        while self.store:
            await asyncio.sleep(5.0)
            now = time.time()
            try:
                for c in list(self.line.callers):
                    self.store.save(self.line, c, now)
                self.store.expire(self.line, now)
            except sqlite3.Error:  # a full disk must not stop calls or later saves
                log.exception("places not saved; trying again")

    def _save(self, caller: str) -> None:
        if self.store:
            self.store.save(self.line, caller, time.time())

    def _answered(self, d: Read) -> None:
        self._save(d.caller)
        self.reader.submit(d)

    # ------------------------------------------------------------------ operator

    def set_channels(self, station: str, channels: int) -> None:
        log.info("station %s: %d channels", station, channels)
        self.server.apply(self.line.set_channels(station, channels, time.time()))

    def view(self) -> dict[str, Any]:
        """The state of every station, with callers under a reference, not their number."""
        now = time.time()
        line = self.line
        stations = sorted({c.station for c in line.calls.values()} | set(line.channels))
        return {
            "stations": [
                {
                    "station": s,
                    "channels": line.channels.get(s, line.default_channels),
                    "in_use": len(line.in_use.get(s, ())),
                    "waiting": [
                        {
                            "place": i,
                            "caller": line.callers[c.caller].ref,
                            "level": c.level,
                            "level_name": LEVELS[c.level],
                            "why": c.why,
                            "review": c.review,
                            "phone_silent": c.silent_since is not None,
                            "emergency_number": c.emergency,
                            "waiting_s": round(now - c.placed, 1),
                            "in_line_since_s": round(now - line.callers[c.caller].since, 1),
                            "answered": line.callers[c.caller].answered_t is not None,
                            "said": line.callers[c.caller].words,
                            "chose": line.callers[c.caller].choice,
                            "read_by_ai": line.callers[c.caller].reading is not None,
                        }
                        for i, c in enumerate(line.order(s), 1)
                    ],
                }
                for s in stations
            ],
            "ai": {
                "answers_read": self.reader.read,
                "answers_waiting": len(self.reader.pending),
                "last_error": self.reader.last_error,
            },
            "dropped_messages": self.server.dropped,
        }


# --------------------------------------------------------------------------- command line


def _addr(s: str) -> tuple[str, int]:
    a = address(s)
    if a is None:
        raise argparse.ArgumentTypeError(f"{s!r} is not an IPv4 address with an optional port")
    return a


def _pair(s: str) -> tuple[str, str]:
    name, eq, value = s.rpartition("=")
    if not eq or not name:
        raise argparse.ArgumentTypeError(f"{s!r} should look like name=value")
    return name, value


def _config(argv: list[str]) -> Config:
    p = argparse.ArgumentParser(prog="lifeline-gateway", description=__doc__.split("\n")[0])
    p.add_argument("--listen", type=_addr, default=("127.0.0.1", 5060), help="address for phones")
    p.add_argument("--next-hop", type=_addr, required=True, help="the operator's SIP server")
    p.add_argument("--channels", type=int, default=60, help="calls a station carries, by default")
    p.add_argument(
        "--station", type=_pair, action="append", default=[], help="<cell id>=<channels>; repeat"
    )
    p.add_argument(
        "--known-line",
        type=_pair,
        action="append",
        default=[],
        help="<sip uri>=facility or <sip uri>=responder; repeat",
    )
    p.add_argument("--popup-wait", type=float, default=POPUP_WAIT_S, help="seconds before the text")
    p.add_argument("--place", type=float, default=PLACE_S, help="seconds a place is kept")
    p.add_argument("--domain", default="", help="domain in Lifeline's own SIP address")
    p.add_argument(
        "--trust-identity",
        action="store_true",
        help="believe P-Asserted-Identity (only behind the operator's own proxy)",
    )
    p.add_argument("--api", type=_addr, default=("127.0.0.1", 8060), help="operator HTTP address")
    p.add_argument("--state", type=Path, help="file that keeps places across a restart")
    a = p.parse_args(argv)
    if a.channels < 0 or any(not v.isdigit() for _, v in a.station):
        p.error("channels must be whole numbers")
    try:
        known = {identity(k): SourceRole(v) for k, v in a.known_line}
    except ValueError:
        p.error("known lines are 'facility' or 'responder'")
    token = os.getenv("LIFELINE_API_TOKEN", "")
    if not a.api[0].startswith("127.") and not token:
        p.error("set LIFELINE_API_TOKEN before opening the HTTP interface to other machines")
    return Config(
        listen=a.listen,
        next_hop=a.next_hop,
        channels=a.channels,
        stations={k: int(v) for k, v in a.station},
        known_lines=known,
        popup_wait=a.popup_wait,
        place=a.place,
        domain=a.domain,
        trust_identity=a.trust_identity,
        api=a.api,
        api_token=token,
        state=a.state,
    )


async def _serve(config: Config, ai: AnswerAI) -> None:
    gateway = Gateway(config, ai)
    await gateway.start()
    log.info(
        "calls in on %s:%d, out to %s:%d; operator interface on http://%s:%d",
        *config.listen,
        *config.next_hop,
        *(config.api or ("-", 0)),
    )
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    await stop.wait()
    await gateway.stop()


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    config = _config(sys.argv[1:] if argv is None else argv)
    try:
        ai = GroqAnswers()
    except LLMError as e:
        print(f"Lifeline needs its AI: {e}. See .env.example.", file=sys.stderr)
        return 1
    asyncio.run(_serve(config, ai))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
