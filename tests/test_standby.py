"""The operator's switch: off, Lifeline is a plain proxy; on, calls wait in order."""

from __future__ import annotations

import asyncio
from pathlib import Path

from tests.phones import Network
from tests.test_gateway_calls import eventually, http, running, sync


@sync
async def test_switched_off_nobody_waits_or_is_asked_and_switching_on_starts_the_line() -> None:
    async with running(channels=1, standby=True) as (gw, net, phone):
        early = [await phone(f"early{i}") for i in range(3)]
        for p in early:
            p.call()
        for p in early:
            await asyncio.wait_for(p.connected.wait(), 3)
            assert 182 not in p.statuses and not p.questions
        assert await asyncio.to_thread(http, gw, "PUT", "/active", {"active": True}) == (
            200,
            {"active": True},
        )
        late = await phone("late", says="3 just saying hello")
        late.call()
        await eventually(lambda: gw.reader.read == 1)
        urgent = await phone("urgent", says="1 my dad is not breathing")
        urgent.call()
        await eventually(lambda: gw.reader.read == 2)
        early[0].hang_up()
        early[1].hang_up()
        await eventually(lambda: len(net.live) == 1)
        await asyncio.sleep(0.2)
        assert not urgent.connected.is_set(), "a call from before the switch holds the channel"
        early[2].hang_up()
        await asyncio.wait_for(urgent.connected.wait(), 3)
        assert not late.connected.is_set()


@sync
async def test_switching_off_lets_everyone_who_waits_go_on() -> None:
    async with running(channels=0) as (gw, net, phone):
        waiting = [await phone(f"p{i}") for i in range(4)]
        for p in waiting:
            p.call()
        await eventually(lambda: all(182 in p.statuses for p in waiting))
        await asyncio.to_thread(http, gw, "PUT", "/active", {"active": False})
        for p in waiting:
            await asyncio.wait_for(p.connected.wait(), 3)
        _, view = await asyncio.to_thread(http, gw, "GET", "/line")
        assert view["active"] is False and not view["stations"][0]["waiting"]
        for p in waiting:
            p.hang_up()
        await eventually(lambda: not net.live and not gw.line.in_use["cell-1"])


@sync
async def test_the_most_urgent_go_on_first_when_it_is_switched_off() -> None:
    async with running(channels=0) as (gw, _, phone):
        for name, says in (("a", "3 hello"), ("b", None), ("c", "1 my dad is not breathing")):
            p = await phone(name, says=says)
            p.call()
            await eventually(lambda p=p: 182 in p.statuses)  # type: ignore[misc]
        await eventually(lambda: gw.reader.read == 2)
        want = [c.id for c in gw.line.order("cell-1")]
        assert [gw.line.callers[c.caller].choice for c in gw.line.order("cell-1")] == [1, None, 3]
        got = gw.line.set_active(False, 1.0)
        assert [d.call for d in got if hasattr(d, "call")] == want


@sync
async def test_switched_off_a_refusal_by_the_network_reaches_the_phone() -> None:
    full = Network(answer="503 Service Unavailable")
    async with running(network=full, standby=True) as (gw, _, phone):
        p = await phone("p")
        p.call()
        await asyncio.wait_for(p.finished.wait(), 3)
        assert p.statuses[-1] == 503 and 182 not in p.statuses
        assert not gw.line.rooms and not gw.line.in_use["cell-1"]


@sync
async def test_the_switch_survives_a_restart_unless_the_start_option_changes(
    tmp_path: Path,
) -> None:
    state = tmp_path / "s.db"
    async with running(standby=True, state=state) as (gw, _, _p):
        await asyncio.to_thread(http, gw, "PUT", "/active", {"active": True})
    async with running(standby=True, state=state) as (gw, _, _p):
        assert gw.line.active, "a restart in the middle of a disaster must not switch it off"
        await asyncio.to_thread(http, gw, "PUT", "/active", {"active": False})
    async with running(state=state) as (gw, _, _p):
        assert gw.line.active, "started without --standby since"


@sync
async def test_the_switch_takes_only_true_or_false() -> None:
    async with running() as (gw, _, _p):
        for bad in ({"active": 1}, {"active": "no"}, {}, [], 3):
            assert (await asyncio.to_thread(http, gw, "PUT", "/active", bad))[0] == 400
        assert gw.line.active
