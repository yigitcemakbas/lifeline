"""Real calls through the running gateway, over real sockets."""

from __future__ import annotations

import asyncio
import json
import re
import urllib.request
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from lifeline.gateway import Config, Gateway
from lifeline.models import SourceRole
from lifeline.sip import server
from tests.fakes import KeywordAnswers
from tests.phones import Network, Phone


@asynccontextmanager
async def running(
    channels: int = 1, network: Network | None = None, ai: Any = None, **kw: Any
) -> AsyncIterator[tuple[Gateway, Network, Callable[..., Coroutine[Any, Any, Phone]]]]:
    net = network or Network()
    await net.open()
    probe = Phone("probe", ("", 0))  # borrow a free port for the gateway
    await probe.open()
    port = probe.port
    probe.close()
    await asyncio.sleep(0)
    gw = Gateway(
        Config(
            ("127.0.0.1", port),
            (net.host, net.port),
            channels=channels,
            api=("127.0.0.1", 0),
            **kw,
        ),
        ai or KeywordAnswers(),
    )
    await gw.start()
    phones: list[Phone] = []

    async def phone(name: str, says: str | None = None, **pkw: Any) -> Phone:
        p = Phone(name, ("127.0.0.1", port), says=says, **pkw)
        await p.open()
        phones.append(p)
        return p

    try:
        yield gw, net, phone
    finally:
        await gw.stop()
        for x in [*phones, net]:
            x.close()


async def eventually(check: Callable[[], bool], within: float = 5.0) -> None:
    end = asyncio.get_running_loop().time() + within
    while not check():
        assert asyncio.get_running_loop().time() < end, "did not happen in time"
        await asyncio.sleep(0.01)


def http(gw: Gateway, method: str, path: str, body: Any = None) -> tuple[int, Any]:
    assert gw.api is not None
    req = urllib.request.Request(
        f"http://127.0.0.1:{gw.api.port}{path}",
        json.dumps(body).encode() if body is not None else None,
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def sync(coro: Callable[..., Coroutine[Any, Any, None]]) -> Callable[..., None]:
    def test(**kw: Any) -> None:
        asyncio.run(asyncio.wait_for(coro(**kw), 60))

    test.__name__ = coro.__name__
    test.__doc__ = coro.__doc__
    if "tmp_path" in coro.__code__.co_varnames[: coro.__code__.co_argcount]:
        return lambda tmp_path: test(tmp_path=tmp_path)
    return lambda: test()


# ----------------------------------------------------------------------------- the point


@sync
async def test_a_call_connects_at_once_when_there_is_room() -> None:
    async with running(channels=1) as (gw, net, phone):
        a = await phone("a")
        a.call()
        await asyncio.wait_for(a.connected.wait(), 3)
        assert 182 not in a.statuses and not a.questions, "nobody is asked when there is room"
        a.hang_up()
        await asyncio.wait_for(a.finished.wait(), 3)
        await eventually(lambda: not net.live and gw.line.free("cell-1") == 1)


@sync
async def test_the_most_urgent_waiting_call_connects_first_and_it_is_the_same_call() -> None:
    async with running(channels=1) as (gw, net, phone):
        first = await phone("first")
        first.call()
        await asyncio.wait_for(first.connected.wait(), 3)
        routine = await phone("routine", says="3 just calling my sister to say hello")
        routine.call()
        await eventually(lambda: 182 in routine.statuses)
        urgent = await phone("urgent", says="1 my dad is not breathing")
        urgent.call()
        await eventually(lambda: gw.reader.read == 2)
        assert not routine.connected.is_set() and not urgent.connected.is_set()
        call_id = urgent.call_id
        first.hang_up()
        await asyncio.wait_for(urgent.connected.wait(), 3)
        assert not routine.connected.is_set(), "called earlier, but is not in danger"
        assert net.invites == [first.call_id, call_id], "the very call the phone placed"
        assert urgent.statuses[0] == 100 and urgent.statuses[1] == 182
        assert all(s < 300 for s in urgent.statuses), "never refused"
        urgent.hang_up()
        await asyncio.wait_for(routine.connected.wait(), 3)


@sync
async def test_an_unanswered_question_is_followed_by_a_text_answered_later() -> None:
    async with running(channels=0, popup_wait=1.0) as (gw, _, phone):
        p = await phone("p")
        p.call()
        await eventually(lambda: len(p.questions) == 2)
        assert p.questions[0] != p.questions[1] and "still in line" in p.questions[1]
        p.tell("our flat is on fire")
        await eventually(lambda: gw.line.callers[p.uri].reading is not None)
        assert gw.line.order("cell-1")[0].level == 1


@sync
async def test_hanging_up_keeps_the_place_and_the_answer() -> None:
    async with running(channels=0) as (gw, _, phone):
        a = await phone("a", says="2 my wrist is broken")
        a.call()
        await eventually(lambda: gw.reader.read == 1)
        since = gw.line.callers[a.uri].since
        b = await phone("b", says="2 I cut my hand, bleeding a little")
        b.call()
        await eventually(lambda: gw.reader.read == 2)
        a.hang_up()
        await asyncio.wait_for(a.finished.wait(), 3)
        assert a.statuses[-1] == 487
        assert [c.caller for c in gw.line.order("cell-1")] == [b.uri]
        a.call()
        await eventually(lambda: 182 in a.statuses)
        assert gw.line.callers[a.uri].since == since
        assert "wrist" in gw.line.callers[a.uri].words
        assert len(a.questions) == 1, "not asked again"


@sync
async def test_a_dead_station_holds_everyone_and_connects_in_order_when_it_returns() -> None:
    async with running(channels=0) as (gw, net, phone):
        callers = []
        for name, says in (
            ("sister", "3 calling my sister"),
            ("silent", None),
            ("wrist", "2 broken wrist"),
            ("gas", "1 unconscious man, we smell gas"),
        ):
            p = await phone(name, says=says)
            p.call()
            await eventually(lambda p=p: p.asked.is_set())
            callers.append(p)
        sister, silent, wrist, gas = callers
        await eventually(lambda: gw.reader.read == 3)
        view = await asyncio.to_thread(http, gw, "GET", "/line")
        waiting = view[1]["stations"][0]["waiting"]
        assert [w["place"] for w in waiting] == [1, 2, 3, 4]
        assert "phones.example" not in json.dumps(view[1]), "no phone numbers in the interface"
        assert "phones.example" not in json.dumps(gw.reader.ai.requests), "nor sent to the AI"  # type: ignore[attr-defined]
        for n in range(1, 5):
            code, _ = await asyncio.to_thread(http, gw, "PUT", "/stations/cell-1", {"channels": n})
            assert code == 200
            await eventually(lambda n=n: len(net.live) == n)
        assert net.invites[0] == gas.call_id
        assert net.invites.index(silent.call_id) < net.invites.index(sister.call_id)


@sync
async def test_stations_are_independent() -> None:
    async with running(channels=1, stations={"dead": 0}) as (_, _, phone):
        a, b = await phone("a", station="dead"), await phone("b", station="alive")
        a.call()
        b.call()
        await asyncio.wait_for(b.connected.wait(), 3)
        await eventually(lambda: 182 in a.statuses)
        assert not a.connected.is_set()


@sync
async def test_emergency_numbers_and_known_lines_go_ahead_of_ordinary_calls() -> None:
    known = {"sip:hospital@phones.example": SourceRole.FACILITY}
    async with running(channels=0, known_lines=known) as (gw, _, phone):
        a, h, e = await phone("a"), await phone("hospital"), await phone("e")
        a.call()
        h.call()
        e.call("sip:112@home.example")
        await eventually(lambda: len(gw.line.order("cell-1")) == 3)
        assert [c.caller for c in gw.line.order("cell-1")] == [e.uri, h.uri, a.uri]


# ----------------------------------------------------------------------------- calls end


@sync
async def test_every_way_a_call_can_end_frees_its_channel() -> None:
    async with running(channels=1) as (gw, net, phone):
        a = await phone("a")
        a.call()  # the person called hangs up
        await asyncio.wait_for(a.connected.wait(), 3)
        net.hang_up(a.call_id)
        await asyncio.wait_for(a.finished.wait(), 3)
        await eventually(lambda: gw.line.free("cell-1") == 1)

        net.answer = "486 Busy Here"
        a.call()
        await asyncio.wait_for(a.finished.wait(), 3)
        assert a.statuses[-1] == 486
        await eventually(lambda: gw.line.free("cell-1") == 1)

        net.answer, net.ring = "200 OK", 5.0
        a.call()  # the caller gives up while it rings
        await eventually(lambda: 180 in a.statuses)
        a.hang_up()
        await asyncio.wait_for(a.finished.wait(), 3)
        assert a.statuses[-1] == 487
        await eventually(lambda: gw.line.free("cell-1") == 1)


# ----------------------------------------------------------------------------- it holds up


@sync
async def test_a_phone_that_died_in_line_costs_nobody_their_turn_and_keeps_its_place() -> None:
    async with running(channels=1) as (gw, net, phone):
        first = await phone("first")
        first.call()
        await asyncio.wait_for(first.connected.wait(), 3)
        urgent = await phone("urgent", says="1 my dad is not breathing")
        urgent.call()
        await eventually(lambda: gw.reader.read == 1)
        others = [await phone(n) for n in ("second", "third")]
        for p in others:
            p.call()
            await asyncio.wait_for(p.asked.wait(), 3)
        urgent.lose_signal()
        first.hang_up()
        await asyncio.wait_for(others[0].connected.wait(), 4)
        assert urgent.call_id not in net.invites, "no channel was spent on a silent phone"
        urgent.regain_signal()
        await eventually(lambda: gw.line.order("cell-1")[0].silent_since is None, 8)
        others[0].hang_up()
        await asyncio.wait_for(urgent.connected.wait(), 4)
        assert not others[1].connected.is_set(), "back in the place it had"
        assert max(net.peak, 1) == 1


@sync
async def test_hanging_up_while_the_phone_is_checked_frees_the_channel() -> None:
    async with running(channels=1) as (gw, net, phone):
        first, second = await phone("first"), await phone("second")
        first.call()
        await asyncio.wait_for(first.connected.wait(), 3)
        second.call()
        await asyncio.wait_for(second.asked.wait(), 3)
        await eventually(lambda: any(leg.responds for leg in gw.server.by_id.values()))
        second.answers_checks = False
        first.hang_up()
        await eventually(lambda: second.checked > 0)
        second.hang_up()
        await asyncio.wait_for(second.finished.wait(), 3)
        assert second.statuses[-1] == 487
        assert gw.line.free("cell-1") == 1 and second.call_id not in net.invites


@sync
async def test_a_phone_that_dies_in_a_call_gives_its_channel_back() -> None:
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(server, "CHECK_S", 0.5)
        mp.setattr(server, "CHECK_WAIT_S", 0.4)
        async with running(channels=2) as (gw, _, phone):
            dies, lives, mute = await phone("dies"), await phone("lives"), await phone("mute")
            mute.answers_checks = False
            for p in (dies, lives):
                p.call()
                await asyncio.wait_for(p.connected.wait(), 3)
                await eventually(lambda p=p: p.checked > 0)
            waiting = await phone("waiting")
            waiting.call()
            await asyncio.wait_for(waiting.asked.wait(), 3)
            dies.lose_signal()
            await asyncio.wait_for(waiting.connected.wait(), 10)
            assert gw.line.callers["sip:dies@phones.example"].left is not None
            waiting.hang_up()
            await asyncio.wait_for(waiting.finished.wait(), 3)
            mute.call()
            await asyncio.wait_for(mute.connected.wait(), 3)
            await eventually(lambda: mute.checked >= 5, 10)
            assert gw.line.free("cell-1") == 0, "a phone that never answers checks is not judged"


@sync
async def test_calls_survive_a_network_that_loses_a_third_of_round_trips() -> None:
    async with running(channels=3, network=Network(loss=0.1)) as (gw, _, phone):
        phones = [await phone(f"p{i}", says="3 hello", loss=0.1) for i in range(12)]
        for p in phones:
            p.call()

        async def live_through(p: Phone) -> None:
            await p.connected.wait()
            assert len(gw.line.in_use["cell-1"]) <= 3
            await asyncio.sleep(0.05)
            p.hang_up()
            await p.finished.wait()

        await asyncio.wait_for(asyncio.gather(*map(live_through, phones)), 45)
        await eventually(lambda: gw.line.free("cell-1") == 3)


@sync
async def test_a_surge_of_calls_never_exceeds_the_channels_and_reaches_everyone() -> None:
    async with running(channels=20) as (gw, net, phone):
        phones = [
            await phone(f"p{i}", says="1 not breathing" if i % 10 == 0 else "3 hello")
            for i in range(300)
        ]
        blocker = [await phone(f"b{i}") for i in range(20)]
        for p in blocker:
            p.call()
        await asyncio.gather(*(p.connected.wait() for p in blocker))
        for p in phones:
            p.call()
        await eventually(lambda: gw.reader.read == 300, 40)

        async def talk(p: Phone) -> None:
            await p.connected.wait()
            await asyncio.sleep(0.02)
            p.hang_up()

        jobs = [asyncio.create_task(talk(p)) for p in phones]
        for p in blocker:
            p.hang_up()
        await asyncio.wait_for(asyncio.gather(*jobs), 30)
        assert net.peak <= 20
        order = [c for c in net.invites if c in {p.call_id for p in phones}]
        urgent = {p.call_id for i, p in enumerate(phones) if i % 10 == 0}
        assert set(order[:30]) == urgent, "all 30 people in danger before all 270 others"


@sync
async def test_the_ai_failing_delays_nobody_and_is_retried() -> None:
    async with running(channels=0, ai=KeywordAnswers(fail=1)) as (gw, _, phone):
        p, q = await phone("p"), await phone("q", says="1 my son is choking")
        p.call()
        q.call()
        await eventually(lambda: gw.reader.last_error != "")
        assert gw.line.order("cell-1")[0].caller == q.uri, "ranked by the answer alone"
        await eventually(lambda: gw.reader.read == 1, 8)


@sync
async def test_a_restart_loses_nobodys_place(tmp_path: Path) -> None:
    state = tmp_path / "places.db"
    async with running(channels=0, state=state) as (gw, _, phone):
        p = await phone("p", says="2 fell off a ladder")
        p.call()
        await eventually(lambda: gw.reader.read == 1)
        since = gw.line.callers[p.uri].since
        gw._save(p.uri)
    assert state.stat().st_mode & 0o077 == 0, "only the owner can read what people said"
    async with running(channels=0, state=state) as (gw, _, phone):
        q = await phone("q")
        q.call()
        p = await phone("p")
        p.call()
        await eventually(lambda: len(gw.line.order("cell-1")) == 2)
        assert gw.line.callers[p.uri].since == since
        assert "ladder" in gw.line.callers[p.uri].words
        assert not p.questions


# ----------------------------------------------------------------------------- its manners


@sync
async def test_everything_else_passes_through_untouched() -> None:
    async with running(channels=0) as (_, net, phone):
        p = await phone("p")
        p.tag, p.call_id = "t", "reg-1"
        for method, uri in (("REGISTER", "sip:home.example"), ("MESSAGE", "sip:mum@home.example")):
            body = "see you at 8" if method == "MESSAGE" else ""
            p.send(p._request(method, uri, 1, branch=f"z9hG4bK{method}", body=body), p.gateway)
        await eventually(lambda: len(net.other) == 2)
        await eventually(lambda: sum("200 OK" in m for m in p.log) == 2)
        assert "see you at 8" in net.other[1]


@sync
async def test_junk_and_forgeries_change_nothing() -> None:
    async with running(channels=1) as (gw, net, phone):
        a, evil = await phone("a"), await phone("evil")
        a.call()
        await asyncio.wait_for(a.connected.wait(), 3)
        for junk in (b"", b"\r\n\r\n", b"\xff" * 900, b"INVITE\r\n\r\n", b"SIP/2.0 999 x\r\n\r\n"):
            evil.t.sendto(junk, a.gateway)
        smuggled = a.invite.replace("Max-Forwards: 70", "Max-Forwards: 70\nX: y")
        evil.t.sendto(smuggled.encode(), a.gateway)
        forged = re.sub(r"tag=p\d+", "tag=guess", a.invite).replace("INVITE", "BYE")
        evil.t.sendto(forged.encode(), a.gateway)
        await eventually(lambda: gw.server.dropped >= 4)
        assert gw.line.free("cell-1") == 0, "a stranger cannot end the call"
        b = await phone("b")
        b.call()
        await eventually(lambda: 182 in b.statuses)


@sync
async def test_the_operator_interface_checks_its_input_and_token() -> None:
    async with running(channels=1, api_token="secret") as (gw, _, _):
        assert (await asyncio.to_thread(http, gw, "GET", "/line"))[0] == 401
    async with running(channels=1) as (gw, _, _):
        for bad in ({}, {"channels": -1}, {"channels": "5"}, {"channels": True}, [1]):
            assert (await asyncio.to_thread(http, gw, "PUT", "/stations/x", bad))[0] == 400
        assert (await asyncio.to_thread(http, gw, "GET", "/nope"))[0] == 404
        assert "x" not in gw.line.channels


def test_the_command_line_refuses_an_open_interface_without_a_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from lifeline.gateway import _config

    monkeypatch.delenv("LIFELINE_API_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        _config(["--next-hop", "10.0.0.1:5060", "--api", "0.0.0.0:8060"])
    c = _config(
        ["--next-hop", "10.0.0.1", "--station", "cell-9=12", "--known-line", "sip:H@X=facility"]
    )
    assert c.next_hop == ("10.0.0.1", 5060) and c.stations == {"cell-9": 12}
    assert c.known_lines == {"sip:H@x": SourceRole.FACILITY}
