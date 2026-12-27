"""Run Lifeline in the call path of a real SIP network.

    python -m lifeline.gateway --listen 192.0.2.10:5060 --next-hop 192.0.2.20:5060

Phones (or the operator's access proxy) send calls to `--listen`; Lifeline sends them on to
`--next-hop`. Set each station's channels with `--station` or, while running, over HTTP.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import logging
import os
import signal
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from lifeline.ai.groq import LLMError
from lifeline.line.api import Api
from lifeline.line.core import PLACE_S, POPUP_WAIT_S, Line, Read
from lifeline.line.help import Distances, read_map
from lifeline.line.priority import LEVELS
from lifeline.line.reader import AnswerReader
from lifeline.line.reading import AnswerAI, GroqAnswers
from lifeline.line.store import Store, Talk
from lifeline.models import SourceRole
from lifeline.sip.message import address, identity
from lifeline.sip.server import EMERGENCY_NUMBERS, GIVE_UP, MAX_CALLS, Leg, Server, steady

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
    emergency_numbers: frozenset[str] = EMERGENCY_NUMBERS
    max_calls: int = MAX_CALLS
    learn_channels: bool = True
    help_map: bytes = b""
    standby: bool = False
    parallel_reads: int = 1


class Gateway:
    """Everything wired together; also used by the tests with real sockets."""

    def __init__(self, config: Config, ai: AnswerAI) -> None:
        self.config = config
        self.line = Line(
            config.channels, config.stations, config.known_lines, config.popup_wait, config.place
        )
        self.line.active = not config.standby
        if config.help_map:
            self.line.set_distances(read_map(config.help_map))
        self._map_stated = hashlib.sha256(config.help_map).hexdigest()
        self.store = Store(config.state) if config.state else None
        self.reader = AnswerReader(
            ai, self.line, steady, on_change=self._save, parallel=config.parallel_reads
        )
        self.server = Server(
            self.line,
            config.next_hop,
            *config.listen,
            domain=config.domain,
            trust_identity=config.trust_identity,
            emergency_numbers=config.emergency_numbers,
            max_calls=config.max_calls,
            learn_channels=config.learn_channels,
            on_read=self._answered,
            on_up=self._up,
            on_over=self._over,
        )
        self.api: Api | None = None
        self._told = 0.0  # when a storage failure was last logged
        self._tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        if self.store:
            self._keeping(self._restore)
        await loop.create_datagram_endpoint(lambda: self.server, local_addr=self.config.listen)
        if self.config.api:
            self.api = Api(
                *self.config.api,
                loop,
                self.view,
                self.set_channels,
                self.set_map,
                self.set_active,
                self.config.api_token,
            )
        self._tasks = [
            loop.create_task(self.server.run()),
            loop.create_task(self.reader.run()),
            loop.create_task(self._keep()),
        ]

    def _restore(self) -> None:
        assert self.store
        for station, channels, stated in self.store.stations():
            if self.config.stations.get(station) != stated:
                continue  # started with a new number since, which is the operator's latest word
            self.line.channels[station] = channels
            log.info("station %s: %d channels, as set before the restart", station, channels)
        if (switch := self.store.active()) and switch[1] == (not self.config.standby):
            self.line.active = switch[0]
            log.info("the line is %s, as set before the restart", "on" if switch[0] else "off")
        if (kept := self.store.map()) and kept[0] == self._map_stated:
            try:
                self.line.set_distances(read_map(kept[1]))
                log.info("using the map that was set before the restart")
            except ValueError:
                log.exception("the saved map cannot be used")
        if n := self.store.restore(self.line, steady()):
            log.info("restored %d place(s) in line", n)
        for t in self.store.talks(steady(), GIVE_UP):
            try:
                self.server.resume(t)
            except ValueError:
                log.exception("a call in progress could not be restored")
        if n := len(self.server.by_id):
            log.info("%d call(s) still in progress", n)
        self.store.alive(steady())  # a crash right after the start must not lose them either

    def _keeping(self, save: Callable[[], None]) -> None:
        """Saving is second to the calls: a full disk must not stop them."""
        try:
            save()
        except (sqlite3.Error, ValueError):
            now = steady()
            if now - self._told > 60.0:
                self._told = now
                log.exception("places are not being saved; calls go on")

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
            self._keeping(self._save_all)

    def _save_all(self) -> None:
        assert self.store
        now = steady()
        self.store.alive(now)
        self.store.save(self.line, list(self.line.callers), now)
        self.store.expire(self.line, now)

    def _save(self, caller: str) -> None:
        if store := self.store:
            self._keeping(lambda: store.save(self.line, [caller], steady()))

    def _up(self, leg: Leg) -> None:
        call = self.line.calls.get(leg.id)
        if (store := self.store) and call and call.connected is not None:
            invite, at = leg.invite.encode(), call.connected
            who = (leg.id, leg.caller, call.station, at, invite, *leg.phone)
            self._keeping(lambda: store.save_talk(Talk(*who, leg.branch, leg.responds)))

    def _over(self, leg: Leg) -> None:
        if store := self.store:
            self._keeping(lambda: store.drop_talk(leg.id))

    def _answered(self, d: Read) -> None:
        self._save(d.caller)
        self.reader.submit(d)

    # ------------------------------------------------------------------ operator

    def set_channels(self, station: str, channels: int) -> None:
        log.info("station %s: %d channels", station, channels)
        self.server.apply(self.line.set_channels(station, channels, steady()))
        if store := self.store:
            stated = self.config.stations.get(station)
            self._keeping(lambda: store.save_station(station, channels, stated))

    def set_active(self, active: bool) -> None:
        log.warning("the waiting line was switched %s", "on" if active else "off")
        self.server.apply(self.line.set_active(active, steady()))
        if store := self.store:
            self._keeping(lambda: store.save_active(active, not self.config.standby))

    def set_map(self, body: bytes, distances: Distances) -> None:
        stated = distances.stated
        log.info("new map: %d cells", len(stated.cells))
        if not any(h.open for h in stated.help):
            log.warning("no help is open on the map, so distance makes no difference")
        if unstated := {c.station for c in stated.cells} - {"", *self.line.channels}:
            n = self.line.default_channels
            log.warning("no channels stated for %s: using %d", ", ".join(sorted(unstated)), n)
        moved = self.line.set_distances(distances, steady(), self.server.line_of)
        self.server.apply(moved)
        if store := self.store:
            self._keeping(lambda: store.save_map(body, self._map_stated))

    def view(self) -> dict[str, Any]:
        """The state of every station, with callers under a reference, not their number."""
        now = steady()
        line = self.line
        stations = sorted({c.station for c in line.calls.values()} | set(line.channels))
        return {
            "active": line.active,
            "stations": [
                {
                    "station": s,
                    "channels": line.channels.get(s, line.default_channels),
                    "limit_learned": line.rooms[s].limit if s in line.rooms else None,
                    "in_use": len(line.in_use.get(s, ())),
                    "waiting": [
                        {
                            "place": i,
                            "caller": line.callers[c.caller].ref,
                            "level": c.level,
                            "level_name": LEVELS[c.level],
                            "why": c.why,
                            "review": c.review,
                            "help": {
                                "minutes": None if h.minutes is None else round(h.minutes, 1),
                                "from": h.site,
                                "based_on": h.based_on,
                            }
                            if (h := c.help)
                            else None,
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
                "answers_unreadable": self.reader.unreadable,
                "last_error": self.reader.last_error,
            },
            "next_hop_silent_s": round(now - since)
            if (since := self.server.no_answer_since) is not None
            else None,
            "places_without_call": line.without_call(now),
            "calls_turned_away": self.server.turned_away,
            "errors": self.server.errors,
            "dropped_messages": self.server.dropped,
            "radio_reserved_early": self.server.reserved_early,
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
    p.add_argument(
        "--emergency-number",
        action="append",
        default=[],
        help="a number to treat like 112, 911 and 999; repeat",
    )
    p.add_argument(
        "--standby",
        action="store_true",
        help="start switched off: calls pass straight through until PUT /active switches it on",
    )
    p.add_argument(
        "--parallel-reads",
        type=int,
        help="requests to the AI at the same time (default: 4 on your own server, 1 on Groq)",
    )
    p.add_argument("--max-calls", type=int, default=MAX_CALLS, help="calls held at once")
    p.add_argument(
        "--fixed-channels",
        action="store_true",
        help="trust the stated channels and pass a refusal (503) on to the caller, instead of "
        "working out from refusals how many calls a station carries and whether it is down",
    )
    p.add_argument(
        "--help-map",
        type=Path,
        help="JSON file with cells, roads and hospitals: callers far from help get a head start",
    )
    p.add_argument("--api", type=_addr, default=("127.0.0.1", 8060), help="operator HTTP address")
    p.add_argument("--state", type=Path, help="file that keeps places across a restart")
    a = p.parse_args(argv)
    if a.channels < 0 or a.max_calls < 1 or any(not v.isdigit() for _, v in a.station):
        p.error("channels must be whole numbers")
    try:
        known = {identity(k): SourceRole(v) for k, v in a.known_line}
    except ValueError:
        p.error("known lines are 'facility' or 'responder'")
    help_map = b""
    if a.help_map:
        try:
            help_map = a.help_map.read_bytes()
            read_map(help_map)
        except (OSError, ValueError) as e:
            p.error(f"the map cannot be used: {e}")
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
        emergency_numbers=EMERGENCY_NUMBERS | set(a.emergency_number),
        max_calls=a.max_calls,
        learn_channels=not a.fixed_channels,
        help_map=help_map,
        standby=a.standby,
        parallel_reads=a.parallel_reads or (4 if os.getenv("LIFELINE_AI_URL") else 1),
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
