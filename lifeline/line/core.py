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
  station connects, by the rules in `priority.py`, then by how far help is and how long they
  have waited.
* Connected calls are never cut off.
* A phone that is silent when its turn comes is passed over, not removed: it is back in its place
  as soon as it is heard again.
* A caller who hangs up or whose phone gives up keeps their place, and what they said, for
  `PLACE_S`. Calling again returns them to it.
* A text can get through where a call cannot. One from somebody without a place gives them one
  from that moment, on the same terms: it counts when their call arrives. Nobody is called back.

The lines of an emergency centre can be the ones that are full. If the operator states how many
there are, calls to emergency numbers form a line of their own for them. Everyone there has dialled
the same number, so the place depends on what they say, by the same rules as anywhere else.

The operator can switch all of this off (`set_active`). Every call then goes straight on, as if
Lifeline were not there; calls in progress are still counted, so the numbers are right when it
is switched on.

A station that is down has zero channels: calls that still reach Lifeline for it wait, and
connect in order when channels are opened. The operator can say so, and otherwise the refusals of
the network show it (`room.py`), as they show that a station has returned.
"""

from __future__ import annotations

import heapq
import itertools
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from lifeline.ingestion.danger import find, foreign_danger, lost_supply
from lifeline.ingestion.pretriage import LIFE_SAFETY_TERMS
from lifeline.line.help import Distances, Help
from lifeline.line.priority import HELP_TRAVELS, Reading, place
from lifeline.line.room import Room, aside
from lifeline.models import SourceRole

POPUP_WAIT_S = 30.0
PLACE_S = 30 * 60.0
MAX_WORDS = 500  # longest answer kept per caller
FREE_ANSWERS = 10  # after this many, a caller's answers are taken only every ANSWER_GAP_S
ANSWER_GAP_S = 5.0
SHARED = "default"  # the station of calls whose cell the operator has not listed
# The lines of the emergency centre, once the operator has stated how many there are. Everyone in
# this line has dialled an emergency number, so the number does not distinguish them.
EMERGENCY = "emergency"
# Each fits in a single text (160 characters of the GSM alphabet): in a damaged network, a second
# part is one more thing that can get lost.
QUESTION = (
    "Lines are busy. You are in line and your call will connect. What is wrong? "
    "Reply 1: life in danger, 2: injured or ill, 3: other. Add a few words if you can."
)
REMINDER = (
    "You are still in line. What is wrong? Reply 1: life in danger, 2: injured or ill, "
    "3: other. Add a few words if you can."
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
    answers: int = 0
    revision: int = 0  # bumped by every answer, so a late reading of old words is ignored
    unreadable: bool = False  # the AI gave no usable result for these words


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
    taken: bool = False  # the network has accepted it
    refused: int = 0  # times the network refused it although there seemed to be room
    aside_until: float | None = None  # after such a refusal, others are tried first
    cell: str = ""  # the cell its phone is on
    position: tuple[float, float] | None = None  # sent by the phone with the call
    help: Help | None = None  # how far help is, where that counts

    def wait(self, now: float) -> float:
        end = self.connected if self.connected is not None else self.ended or now
        return end - self.placed


def parse_answer(text: str) -> tuple[int | None, str]:
    """ "1 my dad is not breathing" -> (1, "my dad is not breathing"). "10 people hurt" has no
    option: the number belongs to the words."""
    clean = re.sub(r"\s+", " ", text).strip()[:MAX_WORDS]
    m = re.match(r"([123])(?!\d)\s*[).:,;-]?\s*(.*)$", clean)
    return (int(m.group(1)), m.group(2)) if m else (None, clean)


def shorten(words: str) -> str:
    """Keep the beginning and the end: what is wrong is usually said first, news last."""
    half = MAX_WORDS // 2
    return words if len(words) <= MAX_WORDS else f"{words[: half - 3]} ... {words[2 - half :]}"


def danger_words(text: str) -> list[str]:
    """Words that mean danger in almost any sentence: believed until the AI has read it."""
    return find(text, LIFE_SAFETY_TERMS, whole_words=True) + foreign_danger(text)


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
        self.active = True  # False: hold nobody, ask nobody
        self.callers: dict[str, Caller] = {}
        self.calls: dict[str, Call] = {}
        self.in_use: dict[str, set[str]] = {}
        self.distances: Distances | None = None  # from the operator's map
        self.rooms: dict[str, Room] = {}  # what the network's answers say about each station
        self._calls_of: dict[str, set[str]] = {}
        self._heaps: dict[str, list[tuple[tuple[float, ...], int, str]]] = {}
        self._seq = itertools.count(1)
        self._refs = itertools.count(1)

    def new_ref(self) -> str:
        return f"C{next(self._refs)}"

    # ------------------------------------------------------------------ calls

    def request(
        self,
        call: str,
        caller: str,
        station: str,
        now: float,
        emergency: bool = False,
        cell: str = "",
        position: tuple[float, float] | None = None,
    ) -> list[Decision]:
        """Someone pressed call."""
        if call in self.calls:
            return []
        person = self.callers.get(caller)
        if person is None or self._expired(person, now):
            person = self._join(caller, now)
        person.left = None
        if emergency and EMERGENCY in self.channels:
            station = EMERGENCY
        self.calls[call] = Call(call, caller, station, emergency, now, cell=cell)
        self.calls[call].position = position
        self._calls_of.setdefault(caller, set()).add(call)
        self._rank(self.calls[call])
        out = self._pump(station, now) + self._ask(self.calls[call], now)
        # what they said before may never have been read, for example because of a restart
        if self.calls[call].state == "waiting" and person.reading is None:
            out += [] if person.unreadable else self._to_read(person)
        return out

    def _join(self, caller: str, now: float) -> Caller:
        """A new place in line, from now on."""
        person = Caller(caller, self.new_ref(), self.role_of(caller), now)
        self.callers[caller] = person
        return person

    def _expired(self, person: Caller, now: float) -> bool:
        return person.left is not None and now - person.left > self.place

    def _to_read(self, p: Caller) -> list[Decision]:
        """An option alone needs no reading."""
        return [Read(p.id, p.ref, p.words, p.revision)] if p.words else []

    def _ask(self, c: Call, now: float) -> list[Decision]:
        """Everyone who has to wait is asked once, whatever made them wait."""
        person = self.callers[c.caller]
        if c.state != "waiting" or person.popup_t is not None or person.answered_t is not None:
            return []
        person.popup_t = now
        return [Ask(c.id, "popup", QUESTION)]

    def role_of(self, caller: str) -> SourceRole:
        """Known lines are listed by name; a caller may be a name and an address (`caller_of`)."""
        return self.known_lines.get(caller.rsplit("|", 1)[0], SourceRole.CITIZEN)

    def resume(self, call: str, caller: str, station: str, connected: float) -> None:
        """A call that was already connected when the gateway stopped still uses a channel."""
        person = Caller(caller, self.new_ref(), self.role_of(caller), connected)
        self.callers.setdefault(caller, person).left = None
        self.calls[call] = Call(
            call, caller, station, False, connected, state="connected", connected=connected
        )
        self.calls[call].taken = True
        self._calls_of.setdefault(caller, set()).add(call)
        self.in_use.setdefault(station, set()).add(call)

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

    def back(self, call: str, now: float, refused: bool = False) -> list[Decision]:
        """The network did not take this call, through no fault of the caller: back in line, at
        the same place. `refused` says that it had no room, which `room.py` draws on."""
        c = self.calls.get(call)
        if c is None or c.state != "connected":
            return []
        c.state, c.connected = "waiting", None
        used = self.in_use[c.station]
        used.discard(call)
        if refused:
            room = self.rooms.setdefault(c.station, Room())
            # a call that was refused while others were accepted is itself the reason
            itself = c.refused > 0 and call not in room.refusals
            if itself or room.refused(call, len(used), self._carrying(c.station), now):
                c.refused += 1
                c.aside_until = now + aside(c.refused)
        self._rank(c)
        return self._pump(c.station, now) + self._ask(c, now)

    def taken(self, call: str, now: float) -> list[Decision]:
        """The network has accepted a call that was sent on: there was room for it."""
        c = self.calls.get(call)
        if c is None or c.state != "connected" or c.taken:
            return []
        c.taken = True
        room = self.rooms.setdefault(c.station, Room())
        innocent = room.accepted(self._carrying(c.station), self._stated(c.station))
        self._step_back(innocent)
        for i in innocent:
            if i in self.calls:
                self.calls[i].refused = 0
        return self._pump(c.station, now)

    def _carrying(self, station: str) -> int:
        return sum(self.calls[i].taken for i in self.in_use.get(station, ()))

    def _stated(self, station: str) -> int:
        return self.channels.get(station, self.default_channels)

    def _all_step_back(self, station: str) -> None:
        self._step_back([i for i, c in self.calls.items() if c.station == station])

    def _step_back(self, calls: Iterable[str]) -> None:
        for i in calls:
            c = self.calls.get(i)
            if c is not None and c.aside_until is not None:
                c.aside_until = None
                if c.state == "waiting":
                    self._rank(c)

    def replace(self, call: str, new: str, now: float) -> bool:
        """The same call, placed again by the phone because the network asked for it (a login,
        for example). It keeps the channel that it already had."""
        c = self.calls.get(call)
        if c is None or c.state != "connected" or new in self.calls:
            return False
        self.calls[new] = Call(
            new, c.caller, c.station, c.emergency, c.placed, "connected", now, cell=c.cell
        )
        self.calls[new].position, self.calls[new].taken = c.position, c.taken
        self._calls_of.setdefault(c.caller, set()).add(new)
        self.in_use[c.station].add(new)
        self.in_use[c.station].discard(call)
        c.state, c.ended = "ended", now
        return True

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
        out: list[Decision] = []
        if station not in self.channels and station != SHARED:
            out = self._list(station, now)
        self.channels[station] = channels
        self.rooms.pop(station, None)
        self._all_step_back(station)
        return out + self._pump(station, now)

    def set_active(self, active: bool, now: float) -> list[Decision]:
        """The operator switches the waiting line on or off. Off lets everyone who waits go on
        at once, the most urgent first, and the network decides whom it can carry."""
        self.active = active
        self.rooms.clear()  # found under the other setting
        for station in list(self._heaps):
            self._all_step_back(station)
        return [d for station in list(self._heaps) for d in self._pump(station, now)]

    def _list(self, station: str, now: float) -> list[Decision]:
        """A cell, or the emergency centre, becomes a station of its own: its calls move there."""
        left: set[str] = set()
        for c in self.calls.values():
            if station == EMERGENCY:
                moves = c.emergency and c.station != EMERGENCY
            else:
                moves = c.station == SHARED and c.cell == station
            if not moves:
                continue
            left.add(c.station)
            if c.state == "connected":
                self.in_use[c.station].discard(c.id)
                self.in_use.setdefault(station, set()).add(c.id)
            c.station = station
            if c.state == "waiting":
                self._rank(c)
        return [d for old in sorted(left) for d in self._pump(old, now)]

    def set_distances(
        self,
        distances: Distances,
        now: float = 0.0,
        line_of: Callable[[str], str] | None = None,
    ) -> list[Decision]:
        """A new map: everyone who waits is placed again by it. If it changes which line a cell
        belongs to, the calls of that cell move, so that no channel is counted twice."""
        self.distances = distances
        changed: set[str] = set()
        for c in self.calls.values():
            if c.state not in ("waiting", "connected"):
                continue
            if c.station == EMERGENCY:  # belongs to the centre, wherever the caller is
                if c.state == "waiting":
                    self._line_up(c, described=not c.key[1])
                continue
            station = line_of(c.cell) if line_of and c.cell else c.station
            if station != c.station:
                changed |= {station, c.station}
                if c.state == "connected":
                    self.in_use[c.station].discard(c.id)
                    self.in_use.setdefault(station, set()).add(c.id)
                c.station = station
            if c.state == "waiting":
                self._line_up(c, described=not c.key[1])  # what they said has not changed
        return [d for station in sorted(changed) for d in self._pump(station, now)]

    # ------------------------------------------------------------------ answers

    def too_many(self, caller: str, now: float) -> bool:
        """Answers keep counting for the whole wait, but nobody can flood the reader."""
        p = self.callers.get(caller)
        return (
            p is not None
            and p.answers >= FREE_ANSWERS
            and p.answered_t is not None
            and now - p.answered_t < ANSWER_GAP_S
        )

    def answer(self, caller: str, text: str, now: float) -> list[Decision]:
        """The caller replied. A second reply adds to the first. Someone whose call never got
        through may write as well: that is their place in line until they call."""
        if not text.strip():
            return []
        person = self.callers.get(caller)
        if person is None or self._expired(person, now):
            if not self.active:
                return []
            person = self._join(caller, now)
            person.left = now
        elif person.left is not None:
            person.left = now  # still there, still without a call: the place lasts from here
        choice, words = parse_answer(text)
        person.choice = choice or person.choice
        person.words = shorten(f"{person.words} {words}".strip())
        person.answers += 1
        person.answered_t = now
        person.reading = None
        person.unreadable = False
        person.revision += 1
        out: list[Decision] = []
        waiting = self._waiting_calls(caller)
        for c in waiting:
            self._rank(c)
        if waiting or person.left is not None:  # read before the call arrives, if there is time
            out += self._to_read(person)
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

    def reading_matters(self, caller: str) -> int:
        """How soon the words of this caller should be read, 0 first. Someone who chose no option
        may be in danger without anything showing it yet. Whoever is at level 1 already can only
        be moved down, and a caller who is not in line now gains nothing at this moment."""
        waiting = self._waiting_calls(caller)
        if not waiting:
            return 4
        if min(c.level for c in waiting) == 1:
            return 3
        choice = self.callers[caller].choice
        return 0 if choice is None else 1 if choice == 2 else 2

    def unreadable(self, caller: str, revision: int) -> None:
        """The AI gave no usable result for these words. The caller keeps the place that the
        option and the danger words gave them, and the operator is told."""
        person = self.callers.get(caller)
        if person is None or person.revision != revision:
            return
        person.unreadable = True
        for c in self._waiting_calls(caller):
            self._rank(c)

    # ------------------------------------------------------------------ time

    def tick(self, now: float) -> list[Decision]:
        """Send the follow-up text to everyone whose pop-up went unanswered; forget old
        places and finished calls."""
        out: list[Decision] = []
        ready: set[str] = set()
        for c in self.calls.values():
            if c.state != "waiting":
                continue  # its caller may already be forgotten
            if c.aside_until is not None and now >= c.aside_until:
                self._step_back([c.id])
                ready.add(c.station)
            p = self.callers[c.caller]
            if (
                p.answered_t is None
                and p.text_t is None
                and p.popup_t is not None
                and now - p.popup_t >= self.popup_wait
            ):
                p.text_t = now
                out.append(Ask(c.id, "text", REMINDER))
        ready |= {
            station for station, room in self.rooms.items() if room.due(now, self._stated(station))
        }
        for station in sorted(ready):
            out += self._pump(station, now)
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
            if caller not in active and self._expired(p, now):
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
        spot = place(
            p.role,
            c.emergency and c.station != EMERGENCY,
            p.choice,
            p.words,
            danger_words(p.words),
            p.reading,
            lost_supply(p.words),
        )
        c.level, c.why, c.review = spot.level, spot.why, spot.review
        if p.unreadable:
            c.review = "the AI could not read this answer"
        self._line_up(c, spot.described)

    def _line_up(self, c: Call, described: bool) -> None:
        """Its place among the calls of its level."""
        p = self.callers[c.caller]
        c.help = None
        if self.distances and c.level in HELP_TRAVELS:
            c.help = self.distances.of(c.cell, c.position)
        ahead = c.help.head_start_s if c.help else 0.0
        c.key = (c.level, not described, p.since - ahead, p.since)
        heap = self._heaps.setdefault(c.station, [])
        heapq.heappush(heap, (c.key, next(self._seq), c.id))
        if len(heap) > 64 + 2 * len(self.calls):  # mostly entries that were ranked again since
            heap[:] = {e[2]: e for e in heap if self._valid(e[0], e[2], c.station)}.values()
            heapq.heapify(heap)

    def _valid(self, key: tuple[float, ...], call: str, station: str) -> bool:
        c = self.calls.get(call)
        return (
            c is not None
            and c.state == "waiting"
            and c.key == key
            and c.station == station
            and c.silent_since is None
            and c.aside_until is None
        )

    def without_call(self, now: float) -> int:
        """People who have a place but no call at the moment."""
        return sum(p.left is not None and not self._expired(p, now) for p in self.callers.values())

    def open_calls(self, caller: str) -> int:
        calls = (self.calls[i] for i in self._calls_of.get(caller, ()))
        return sum(c.state in ("waiting", "connected") and c.silent_since is None for c in calls)

    def order(self, station: str) -> list[Call]:
        """Everyone waiting for a station, next to connect first."""
        waiting = [c for c in self.calls.values() if c.station == station and c.state == "waiting"]
        return sorted(waiting, key=lambda c: (c.key, c.placed, c.id))

    def free(self, station: str) -> int:
        limit = self._stated(station)
        room = self.rooms.get(station)
        if room is not None and room.limit is not None:
            limit = min(limit, room.limit)
        return max(0, limit - len(self.in_use.get(station, ())))

    def _pump(self, station: str, now: float) -> list[Decision]:
        out: list[Decision] = []
        heap = self._heaps.setdefault(station, [])
        used = self.in_use.setdefault(station, set())
        while heap and (not self.active or self.free(station) > 0):
            key, _, cid = heapq.heappop(heap)
            if not self._valid(key, cid, station):
                continue  # stale entry: left, connected, silent, moved, or ranked again since
            c = self.calls[cid]
            c.state, c.connected, c.taken = "connected", now, False
            used.add(cid)
            out.append(Connect(cid))
        return out
