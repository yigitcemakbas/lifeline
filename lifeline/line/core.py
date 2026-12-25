"""The line itself: who is waiting for a station, what they said, and who connects next.

Pure logic with no network and no clock of its own: every method takes the current time in
seconds and returns the decisions to carry out. The SIP server (`lifeline.sip`) carries them
out on real calls.

How a call moves through it:

* A call to a station with a free channel and nobody waiting connects at once. Nobody is asked
  anything when there is room.
* Otherwise it waits. The caller is asked what is wrong: a pop-up first, then, if that is not
  answered in `POPUP_WAIT_S`, a text that can be answered at any time.
* Whenever a channel frees up, or an answer is read, the most urgent caller waiting for that
  station connects, by the rules in `priority.py`, then by who has waited longest.
* Connected calls are never cut off.
* A phone that is silent when its turn comes is passed over, not removed: it is back in its place
  as soon as it is heard again.
* A caller who hangs up or whose phone gives up keeps their place, and what they said, for
  `PLACE_S`. Calling again returns them to it.

A station that is down has zero channels: calls that still reach Lifeline for it wait, and
connect in order when channels are opened.
"""

from __future__ import annotations

import heapq
import itertools
import re
from dataclasses import dataclass
from typing import Literal

from lifeline.ingestion.pretriage import LIFE_SAFETY_TERMS
from lifeline.line.priority import Reading, place
from lifeline.models import SourceRole

POPUP_WAIT_S = 30.0
PLACE_S = 30 * 60.0
MAX_WORDS = 500  # longest answer kept per caller
QUESTION = (
    "The network is busy, but you are in line and your call will connect. What is wrong? "
    "Reply 1: a life is in danger, 2: someone is injured or ill, 3: something else. "
    "Add a few words if you can."
)
REMINDER = (
    "You are still in line. Reply when you can: 1, 2 or 3, and a few words about what is wrong. "
    "People in danger connect first."
)
OPTIONS = {1: "a life is in danger", 2: "someone is injured or ill", 3: "something else"}


@dataclass(frozen=True)
class Connect:
    call: str


@dataclass(frozen=True)
class Ask:
    call: str
    step: Literal["popup", "text"]
    message: str


@dataclass(frozen=True)
class Read:
    """The AI should read this caller's words."""

    caller: str
    ref: str
    words: str
    revision: int


Decision = Connect | Ask | Read
State = Literal["waiting", "connected", "ended", "left"]


@dataclass
class Caller:
    """What is known about one person, kept across redials."""

    id: str
    ref: str  # short id used towards the AI instead of the phone number
    role: SourceRole
    since: float  # start of their place in line
    left: float | None = None
    popup_t: float | None = None
    text_t: float | None = None
    choice: int | None = None
    words: str = ""
    answered_t: float | None = None
    reading: Reading | None = None
    revision: int = 0  # bumped by every answer, so a late reading of old words is ignored


@dataclass
class Call:
    id: str
    caller: str
    station: str
    emergency: bool
    placed: float
    state: State = "waiting"
    connected: float | None = None
    ended: float | None = None
    level: int = 4
    why: str = ""
    review: str = ""
    key: tuple[float, ...] = ()
    silent_since: float | None = None  # its phone does not respond, so it cannot connect

    def wait(self, now: float) -> float:
        end = self.connected if self.connected is not None else self.ended or now
        return end - self.placed


def parse_answer(text: str) -> tuple[int | None, str]:
    """ "1 my dad is not breathing" -> (1, "my dad is not breathing"). "10 people hurt" has no
    option: the number belongs to the words."""
    clean = re.sub(r"\s+", " ", text).strip()[:MAX_WORDS]
    m = re.match(r"([123])(?!\d)\s*[).:,;-]?\s*(.*)$", clean)
    return (int(m.group(1)), m.group(2)) if m else (None, clean)


def danger_words(text: str) -> list[str]:
    """Words that mean danger in almost any sentence: believed until the AI has read it."""
    low = text.lower()
    return [t for t in LIFE_SAFETY_TERMS if re.search(rf"\b{re.escape(t)}\b", low)]


class Line:
    def __init__(
        self,
        default_channels: int = 60,
        channels: dict[str, int] | None = None,
        known_lines: dict[str, SourceRole] | None = None,
        popup_wait: float = POPUP_WAIT_S,
        place: float = PLACE_S,
    ) -> None:
        self.default_channels = default_channels
        self.channels: dict[str, int] = dict(channels or {})
        self.known_lines = known_lines or {}
        self.popup_wait = popup_wait
        self.place = place
        self.callers: dict[str, Caller] = {}
        self.calls: dict[str, Call] = {}
        self.in_use: dict[str, set[str]] = {}
        self._calls_of: dict[str, set[str]] = {}
        self._heaps: dict[str, list[tuple[tuple[float, ...], int, str]]] = {}
        self._seq = itertools.count(1)
        self._refs = itertools.count(1)

    def new_ref(self) -> str:
        return f"C{next(self._refs)}"

    # ------------------------------------------------------------------ calls

    def request(
        self, call: str, caller: str, station: str, now: float, emergency: bool = False
    ) -> list[Decision]:
        """Someone pressed call."""
        if call in self.calls:
            return []
        person = self.callers.get(caller)
        if person is None or (person.left is not None and now - person.left > self.place):
            role = self.known_lines.get(caller, SourceRole.CITIZEN)
            person = Caller(caller, self.new_ref(), role, now)
            self.callers[caller] = person
        person.left = None
        self.calls[call] = Call(call, caller, station, emergency, now)
        self._calls_of.setdefault(caller, set()).add(call)
        self._rank(self.calls[call])
        out = self._pump(station, now)
        waiting = self.calls[call].state == "waiting"
        if waiting and person.popup_t is None and person.answered_t is None:
            person.popup_t = now
            out.append(Ask(call, "popup", QUESTION))
        return out

    def leave(self, call: str, now: float) -> list[Decision]:
        """The caller hung up, or their phone gave up, before connecting."""
        c = self.calls.get(call)
        if c is None or c.state != "waiting":
            return []
        c.state, c.ended = "left", now
        self.callers[c.caller].left = now
        return []

    def end(self, call: str, now: float, completed: bool = True) -> list[Decision]:
        """A connected call is over and its channel is free. If it was never completed (busy,
        no answer, network fault) the caller keeps their place for the next attempt."""
        c = self.calls.get(call)
        if c is None or c.state != "connected":
            return []
        c.state, c.ended = "ended", now
        self.in_use[c.station].discard(call)
        self.callers[c.caller].left = now - self.place - 1 if completed else now
        return self._pump(c.station, now)

    def silent(self, call: str, now: float) -> list[Decision]:
        """Its turn came but the phone does not respond: the next caller goes instead."""
        c = self.calls.get(call)
        if c is None or c.state != "connected":
            return []
        c.state, c.connected, c.silent_since = "waiting", None, now
        self.in_use[c.station].discard(call)
        return self._pump(c.station, now)

    def heard(self, call: str, now: float) -> list[Decision]:
        """A silent phone is back, and so is its place."""
        c = self.calls.get(call)
        if c is None or c.state != "waiting" or c.silent_since is None:
            return []
        c.silent_since = None
        self._rank(c)
        return self._pump(c.station, now)

    def set_channels(self, station: str, channels: int, now: float) -> list[Decision]:
        """The operator reports how many calls a station can carry (0: it is down)."""
        if channels < 0:
            raise ValueError("channels cannot be negative")
        self.channels[station] = channels
        return self._pump(station, now)

    # ------------------------------------------------------------------ answers

    def answer(self, caller: str, text: str, now: float) -> list[Decision]:
        """The caller replied. A second reply adds to the first."""
        person = self.callers.get(caller)
        if person is None or not text.strip():
            return []
        choice, words = parse_answer(text)
        person.choice = choice or person.choice
        person.words = f"{person.words} {words}".strip()[-MAX_WORDS:]
        person.answered_t = now
        person.reading = None
        person.revision += 1
        out: list[Decision] = []
        waiting = self._waiting_calls(caller)
        for c in waiting:
            self._rank(c)
        if waiting and person.words:  # an option alone needs no reading
            out.append(Read(caller, person.ref, person.words, person.revision))
        for station in {c.station for c in waiting}:
            out += self._pump(station, now)
        return out

    def read(self, caller: str, revision: int, reading: Reading, now: float) -> None:
        """The AI has read an answer. Only the order changes: channels do not."""
        person = self.callers.get(caller)
        if person is None or person.revision != revision:
            return  # they have said something newer since
        person.reading = reading
        for c in self._waiting_calls(caller):
            self._rank(c)

    # ------------------------------------------------------------------ time

    def tick(self, now: float) -> list[Decision]:
        """Send the follow-up text to everyone whose pop-up went unanswered; forget old
        places and finished calls."""
        out: list[Decision] = []
        for c in self.calls.values():
            if c.state != "waiting":
                continue  # its caller may already be forgotten
            p = self.callers[c.caller]
            if (
                p.answered_t is None
                and p.text_t is None
                and p.popup_t is not None
                and now - p.popup_t >= self.popup_wait
            ):
                p.text_t = now
                out.append(Ask(c.id, "text", REMINDER))
        self._forget(now)
        return out

    def _forget(self, now: float) -> None:
        done = [
            i
            for i, c in self.calls.items()
            if c.state in ("ended", "left") and now - (c.ended or now) > self.place
        ]
        for i in done:
            self._calls_of.get(self.calls[i].caller, set()).discard(i)
            del self.calls[i]
        active = {c.caller for c in self.calls.values() if c.state in ("waiting", "connected")}
        for caller, p in list(self.callers.items()):
            if caller not in active and p.left is not None and now - p.left > self.place:
                del self.callers[caller]
                self._calls_of.pop(caller, None)

    # ------------------------------------------------------------------ order

    def _waiting_calls(self, caller: str) -> list[Call]:
        return [
            c
            for i in sorted(self._calls_of.get(caller, ()))
            if (c := self.calls[i]).state == "waiting"
        ]

    def _rank(self, c: Call) -> None:
        p = self.callers[c.caller]
        spot = place(p.role, c.emergency, p.choice, p.words, danger_words(p.words), p.reading)
        c.level, c.why, c.review = spot.level, spot.why, spot.review
        c.key = (spot.level, not spot.described, p.since)
        heap = self._heaps.setdefault(c.station, [])
        heapq.heappush(heap, (c.key, next(self._seq), c.id))

    def open_calls(self, caller: str) -> int:
        calls = (self.calls[i] for i in self._calls_of.get(caller, ()))
        return sum(c.state in ("waiting", "connected") and c.silent_since is None for c in calls)

    def order(self, station: str) -> list[Call]:
        """Everyone waiting for a station, next to connect first."""
        waiting = [c for c in self.calls.values() if c.station == station and c.state == "waiting"]
        return sorted(waiting, key=lambda c: (c.key, c.placed, c.id))

    def free(self, station: str) -> int:
        limit = self.channels.get(station, self.default_channels)
        return max(0, limit - len(self.in_use.get(station, ())))

    def _pump(self, station: str, now: float) -> list[Decision]:
        out: list[Decision] = []
        heap = self._heaps.setdefault(station, [])
        used = self.in_use.setdefault(station, set())
        while heap and self.free(station) > 0:
            key, _, cid = heapq.heappop(heap)
            c = self.calls.get(cid)
            if c is None or c.state != "waiting" or c.key != key or c.silent_since is not None:
                continue  # stale entry: left, connected, silent, or ranked again since
            c.state, c.connected = "connected", now
            used.add(cid)
            out.append(Connect(cid))
        return out
