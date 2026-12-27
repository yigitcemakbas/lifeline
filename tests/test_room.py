"""The gateway finds out by itself how many calls a station carries, and that it is down or back."""

from __future__ import annotations

import asyncio

from lifeline.line.core import Connect, Decision, Line
from lifeline.line.room import PROBE_S, RAISE_S, STRIKES
from tests.phones import Network, head
from tests.test_gateway_calls import eventually, running, sync


class Station:
    """A station with a number of channels that the gateway is not told."""

    def __init__(self, line: Line, room: int) -> None:
        self.line, self.room, self.live = line, room, []
        self.refused = 0
        self.dead_ends: set[str] = set()  # calls that cannot be carried whatever the room

    def offer(self, decisions: list[Decision], now: float) -> None:
        todo = [d for d in decisions if isinstance(d, Connect)]
        while todo:
            call = todo.pop(0).call
            if len(self.live) >= self.room or call in self.dead_ends:
                self.refused += 1
                more = self.line.back(call, now, refused=True)
            else:
                self.live.append(call)
                more = self.line.taken(call, now)
            todo += [d for d in more if isinstance(d, Connect)]

    def hang_up(self, now: float) -> None:
        self.offer(self.line.end(self.live.pop(0), now), now)


def _fill(line: Line, station: Station, n: int, now: float = 0.0) -> None:
    for i in range(n):
        station.offer(line.request(f"c{i}", f"n{i}", "s", now + i), now + i)


def test_a_number_that_is_too_high_costs_a_few_refusals() -> None:
    line = Line(100)
    station = Station(line, 10)
    _fill(line, station, 40)
    assert len(station.live) == 10 and station.refused == STRIKES
    line.answer("n39", "1", 41)
    station.hang_up(42)
    assert station.live[-1] == "c39", "the order decides again, not the network"


def test_a_station_that_fails_and_returns_needs_no_operator() -> None:
    line = Line(20)
    station = Station(line, 20)
    _fill(line, station, 60)
    station.room = 0
    for t in range(60, 80):
        station.hang_up(t)
    assert not station.live and line.free("s") == 0
    before = station.refused
    for t in range(80, 380):
        station.offer(line.tick(t), t)
    assert station.refused - before <= 300 / PROBE_S + 1, "one attempt at a time while it is down"
    for i in range(50, 60):
        line.answer(f"n{i}", "1", 380)
    station.room = 20
    t = 380
    while len(station.live) < 20:
        t += 1
        station.offer(line.tick(t), t)
    assert t <= 380 + 2 * PROBE_S, "full again within seconds"
    assert {f"c{i}" for i in range(50, 60)} <= set(station.live[:11]), "in the order of the line"


def test_a_call_that_cannot_be_carried_does_not_close_the_station() -> None:
    """Two callers claim danger and dial numbers that always fail; everyone else still connects."""
    line = Line(10)
    station = Station(line, 10)
    _fill(line, station, 10)
    station.dead_ends = {"bad0", "bad1"}
    for i in range(2):
        station.offer(line.request(f"bad{i}", f"bad{i}", "s", 20), 20)
        station.offer(line.answer(f"bad{i}", "1", 20), 20)
    for i in range(10, 400):
        station.offer(line.request(f"c{i}", f"n{i}", "s", 20), 20)
    for t in range(21, 321):
        station.hang_up(t)
        station.offer(line.tick(t), t)
        assert len(station.live) >= 8
    assert len(station.live) == 10


def test_many_unreachable_lines_do_not_lower_the_limit() -> None:
    """One call in five goes to a line that is down; the station itself keeps all its channels."""
    line = Line(20)
    station = Station(line, 20)
    station.dead_ends = {f"c{i}" for i in range(0, 1200, 5)}
    for t in range(1200):
        station.offer(line.request(f"c{t}", f"n{t}", "s", t), t)
        if t % 6 == 0:
            line.answer(f"n{t}", "1", t)
        if len(station.live) == 20:
            station.hang_up(t)
        station.offer(line.tick(t), t)
        if t > 60:
            assert len(station.live) >= 18


def test_a_station_that_loses_half_its_channels_is_followed_down_and_up() -> None:
    line = Line(20)
    station = Station(line, 20)
    _fill(line, station, 200)
    station.room = 10
    for t in range(200, 215):
        station.hang_up(t)
        station.offer(line.tick(t), t)
    assert len(station.live) == 10 and line.rooms["s"].limit == 10
    station.room = 20
    for t in range(215, 215 + int(RAISE_S) + 5):
        station.offer(line.tick(t), t)
    assert len(station.live) == 20


@sync
async def test_real_calls_wait_through_an_outage_nobody_reported() -> None:
    class Cell(Network):
        up = True

        def on(self, msg: str, addr: tuple[str, int]) -> None:
            cid = head(msg, "Call-ID")[0]
            if msg.startswith("INVITE") and cid not in self.invites and not self.up:
                self.send(self.reply(msg, "503 Service Unavailable", "down"), addr)
            elif not msg.startswith("ACK") or cid in self.invites:
                super().on(msg, addr)

    net = Cell()
    net.up = False
    async with running(5, net) as (gw, _, phone):
        everyday = [await phone(f"e{i}", says="3 just saying hello") for i in range(4)]
        for p in everyday:
            p.call()
        urgent = await phone("urgent", says="1 my dad is not breathing")
        urgent.call()
        await eventually(lambda: "cell-1" in gw.line.rooms and gw.line.rooms["cell-1"].failing)
        await eventually(lambda: gw.reader.read == 5)
        assert not any(p.finished.is_set() for p in [*everyday, urgent])
        first: list[str] = []
        net.up = True
        for p in [*everyday, urgent]:

            async def note(p: object = p) -> None:
                await p.connected.wait()  # type: ignore[attr-defined]
                first.append(p.name)  # type: ignore[attr-defined]

            asyncio.get_running_loop().create_task(note())
        await eventually(lambda: len(first) == 5, 15)
        assert first[0] == "urgent"
        assert len(net.invites) == 5, "each call reaches the network once it is accepted"


@sync
async def test_a_refused_attempt_is_not_sent_again_behind_the_line() -> None:
    """Retransmissions of an attempt stop when it is refused; the next attempt is a new one."""
    net = Network()
    seen: list[str] = []

    def refuse(msg: str, addr: tuple[str, int]) -> None:
        if msg.startswith("INVITE"):
            seen.append(head(msg, "Via")[0])
            net.send(net.reply(msg, "503 Service Unavailable", "down"), addr)

    net.on = refuse  # type: ignore[method-assign]
    async with running(1, net) as (_, _, phone):
        p = await phone("p")
        p.call()
        await asyncio.sleep(1.7)  # it would be sent again after 0.5 and 1.5 s
        assert len(seen) == 1
