"""The lines of an emergency centre: everyone there has dialled the same number."""

from __future__ import annotations

import asyncio

from lifeline.line.core import EMERGENCY, Connect, Line
from lifeline.line.help import Distances, HelpMap, MapCell, MapHelp
from lifeline.models import SourceRole
from tests.phones import Network
from tests.test_gateway_calls import eventually, known_as, running, sync


def _order(line: Line, station: str = EMERGENCY) -> list[str]:
    return [c.caller for c in line.order(station)]


def test_what_is_said_decides_who_reaches_the_emergency_centre_first() -> None:
    line = Line(60, {EMERGENCY: 0})
    said = {"can wait": "3", "silent": "", "hurt": "2", "danger": "1"}
    for i, (who, text) in enumerate(said.items()):
        line.request(who, who, "cell", float(i), emergency=True)
        if text:
            line.answer(who, text, 10)
    assert _order(line) == ["danger", "hurt", "silent", "can wait"]


def test_without_a_stated_number_of_lines_the_number_itself_counts() -> None:
    line = Line(0)
    line.request("ordinary", "ordinary", "cell", 0)
    line.request("112", "112", "cell", 1, emergency=True)
    assert _order(line, "cell") == ["112", "ordinary"]
    assert line.calls["112"].level == 1


def test_a_full_centre_does_not_hold_up_ordinary_calls_and_the_reverse() -> None:
    line = Line(1, {EMERGENCY: 1})
    for who, emergency in (("a", True), ("b", True), ("c", False), ("d", False)):
        line.request(who, who, "cell", 0, emergency=emergency)
    assert (_order(line), _order(line, "cell")) == (["b"], ["d"])
    assert line.end("a", 5) == [Connect("b")]
    assert _order(line, "cell") == ["d"]


def test_the_number_of_lines_can_be_stated_while_people_wait() -> None:
    line = Line(1)
    line.request("talking", "talking", "cell", 0, emergency=True)
    line.request("ordinary", "ordinary", "cell", 1)
    line.request("waits", "waits", "cell", 2, emergency=True)
    assert line.set_channels(EMERGENCY, 1, 3) == [Connect("ordinary")], "its channel is free again"
    assert _order(line) == ["waits"]
    assert line.end("talking", 4) == [Connect("waits")]


def test_a_new_map_leaves_the_calls_with_the_centre() -> None:
    line = Line(0, {EMERGENCY: 0})
    for i, cell in enumerate(("near", "far")):
        line.request(cell, cell, "s", float(i), emergency=True, cell=cell)
        line.answer(cell, "1", 5)
    assert _order(line) == ["near", "far"]
    cells = [MapCell(id=c, lat=0, lon=0, minutes=m) for c, m in (("near", 2), ("far", 40))]
    map_ = Distances(HelpMap(cells=cells, help=[MapHelp(name="h", lat=0, lon=0)]))
    line.set_distances(map_, 6, lambda cell: cell)
    assert _order(line) == ["far", "near"]


def test_a_hospital_that_dials_the_number_keeps_its_level() -> None:
    line = Line(0, {EMERGENCY: 0}, {"h": SourceRole.FACILITY})
    line.request("h", "h", "s", 0, emergency=True)
    assert line.calls["h"].level == 2


@sync
async def test_real_calls_to_a_full_emergency_centre_are_ordered_by_what_is_said() -> None:
    stations = {"cell-1": 5, EMERGENCY: 1}
    async with running(stations=stations) as (gw, net, phone):
        first, wait, danger = await phone("first"), await phone("wait"), await phone("danger")
        first.call("sip:112@home.example")
        await asyncio.wait_for(first.connected.wait(), 3)
        for p, said in ((wait, "3"), (danger, "1")):
            p.call("sip:112@home.example")
            await eventually(lambda p=p: 182 in p.statuses)
            p.tell(said)
        await eventually(lambda: len(gw.line.order(EMERGENCY)) == 2)
        await eventually(lambda: gw.line.order(EMERGENCY)[0].caller == known_as(danger))
        net.hang_up(first.call_id)
        await asyncio.wait_for(danger.connected.wait(), 5)
        assert not wait.connected.is_set()


@sync
async def test_busy_from_the_emergency_centre_keeps_the_caller_in_line() -> None:
    class Centre(Network):
        full = True

        def on(self, msg: str, addr: tuple[str, int]) -> None:
            if msg.startswith("INVITE") and self.full:
                self.send(self.reply(msg, "486 Busy Here", "full"), addr)
            elif not (msg.startswith("ACK") and self.full):
                super().on(msg, addr)

    net = Centre()
    async with running(network=net, stations={"cell-1": 5, EMERGENCY: 5}) as (_, _, phone):
        a = await phone("a")
        a.call("sip:112@home.example")
        await eventually(lambda: 182 in a.statuses)
        assert not a.finished.is_set()
        net.full = False
        await asyncio.wait_for(a.connected.wait(), 10)


@sync
async def test_a_phone_cannot_name_the_emergency_centre_as_its_cell() -> None:
    async with running(stations={"cell-1": 1, EMERGENCY: 1}) as (gw, _, _phone):
        assert gw.server.line_of(EMERGENCY) != EMERGENCY
