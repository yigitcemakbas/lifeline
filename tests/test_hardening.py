"""Faults, surges and hostile traffic. Each test is something that once broke the gateway, or a
way in which it must not break: channels are not lost, nobody can jump the line or push others
out of it, and trouble with one message, file or neighbour stays there.
"""

from __future__ import annotations

import asyncio
import random
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from lifeline.line import core
from lifeline.line.core import Connect, Line, shorten
from lifeline.line.room import RAISE_S
from lifeline.sip import server
from lifeline.sip.message import SipError, identity, parse, user
from tests.phones import Network, Phone, head
from tests.test_gateway_calls import eventually, http, running, sync

HOME = ("10.0.0.9", 5060)
STRANGER = ("10.6.6.6", 5060)


def request(method: str, uri: str, who: str, n: int, body: str = "", cell: str = "cell-1") -> bytes:
    return "\r\n".join(
        [
            f"{method} {uri} SIP/2.0",
            f"Via: SIP/2.0/UDP 10.0.0.9:5060;branch=z9hG4bK{method}{n}",
            "Max-Forwards: 70",
            f"From: <{who}>;tag=t{n}",
            f"To: <{uri}>",
            f"Call-ID: {method}{n}",
            f"CSeq: 1 {method}",
            f"Contact: <{who}>",
            f"P-Access-Network-Info: 3GPP-E-UTRAN-FDD; utran-cell-id-3gpp={cell}",
            "Content-Type: text/plain",
            f"Content-Length: {len(body.encode())}",
            "",
            body,
        ]
    ).encode()


def call(who: str, n: int, to: str = "sip:help@home", cell: str = "cell-1") -> bytes:
    return request("INVITE", to, who, n, cell=cell)


def text(who: str, n: int, body: str) -> bytes:
    return request("MESSAGE", "sip:lifeline@gateway", who, n, body)


class AsksAgain(Network):
    """Refuses the first attempt and wants the same call again, as a login does."""

    def __init__(self, first: str) -> None:
        super().__init__()
        self.first = first

    def on(self, msg: str, addr: tuple[str, int]) -> None:
        cseq = head(msg, "CSeq")[0]
        if cseq == "1 INVITE":
            self.send(self.reply(msg, self.first, "first"), addr)
        elif cseq != "1 ACK" or head(msg, "Call-ID")[0] in self.invites:
            super().on(msg, addr)


def place_again(p: Phone) -> None:
    p.finished.clear()
    p.statuses = []
    p.branch += "b"
    p.invite = p._request("INVITE", p.to, 2, branch=p.branch)
    p._dial = asyncio.get_running_loop().create_task(p._until_heard())


# ---------------------------------------------------------------- channels are never lost


@pytest.mark.parametrize("first", ["407 Proxy Authentication Required", "422 Interval Too Small"])
@sync
async def test_a_call_placed_again_keeps_its_turn_and_frees_its_channel(first: str) -> None:
    async with running(0, AsksAgain(first)) as (gw, _, phone):
        a = await phone("a", "1 she is not breathing")
        a.call()
        b = await phone("b", "3 pizza")
        b.call()
        await asyncio.gather(a.asked.wait(), b.asked.wait())
        await eventually(lambda: gw.line.order("cell-1")[0].level == 1)
        gw.set_channels("cell-1", 1)
        await asyncio.wait_for(a.finished.wait(), 5)
        place_again(a)
        await asyncio.wait_for(a.connected.wait(), 5)
        assert b.statuses == [100, 182], "the channel stayed with the urgent call"
        a.hang_up()
        await asyncio.wait_for(b.finished.wait(), 5)  # b's turn: the channel was freed


@sync
async def test_a_call_that_is_not_placed_again_gives_its_channel_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server, "AGAIN_S", 0.2)
    async with running(1, AsksAgain("407 Login")) as (gw, _, phone):
        a = await phone("a")
        a.call()
        await asyncio.wait_for(a.finished.wait(), 5)
        assert gw.line.free("cell-1") == 0
        await eventually(lambda: gw.line.free("cell-1") == 1)


@sync
async def test_a_full_disk_stops_saving_but_not_calls(tmp_path: Path) -> None:
    class Full:
        def __enter__(self) -> None:
            raise sqlite3.OperationalError("database or disk is full")

        def __exit__(self, *_: object) -> None: ...

        def __getattr__(self, name: str) -> Any:
            raise sqlite3.OperationalError("database or disk is full")

    async with running(1, state=tmp_path / "places.db") as (gw, _, phone):
        assert gw.store is not None
        gw.store.db = Full()  # type: ignore[assignment]
        for name in ("a", "b"):
            p = await phone(name)
            p.call()
            await asyncio.wait_for(p.connected.wait(), 5)
            p.hang_up()
            await eventually(lambda: gw.line.free("cell-1") == 1)


@sync
async def test_a_lost_channel_is_found_again() -> None:
    async with running(1) as (gw, _, phone):
        gw.line.request("ghost", "nobody", "cell-1", gw.server.clock())  # a fault: no such call
        assert gw.line.free("cell-1") == 0
        p = await phone("p")
        p.call()
        await asyncio.wait_for(p.connected.wait(), 5)


@sync
async def test_a_damaged_state_file_is_set_aside(tmp_path: Path) -> None:
    state = tmp_path / "places.db"
    state.write_bytes(b"not a database" * 100)
    async with running(1, state=state) as (_, _, phone):
        p = await phone("p")
        p.call()
        await asyncio.wait_for(p.connected.wait(), 5)
    assert len(list(tmp_path.glob("places.db.damaged-*"))) == 1


@sync
async def test_channel_numbers_set_while_running_survive_a_restart(tmp_path: Path) -> None:
    state = tmp_path / "places.db"
    async with running(60, state=state) as (gw, _, _p):
        gw.set_channels("cell-1", 20)
    async with running(60, state=state) as (gw, _, _p):
        assert gw.line.channels["cell-1"] == 20
    async with running(45, state=state) as (gw, _, _p):
        assert gw.line.channels["cell-1"] == 45, "a new start option is the latest word"


@sync
async def test_a_crash_right_after_the_start_still_leaves_the_calls_in_progress(
    tmp_path: Path,
) -> None:
    async with running(1, state=tmp_path / "places.db") as (gw, _, phone):
        p = await phone("p")
        p.call()
        await asyncio.wait_for(p.connected.wait(), 5)
        await eventually(lambda: gw.line.free("cell-1") == 0)
        assert gw.store is not None
        assert len(gw.store.talks(gw.server.clock(), 60)) == 1


# ---------------------------------------------------------------- trouble beyond the gateway


@sync
async def test_when_the_next_hop_is_silent_nobody_is_thrown_out_and_the_urgent_go_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server, "GIVE_UP", 1.0)
    async with running(1) as (gw, net, phone):
        net.lose_signal()
        everyday = await phone("everyday")
        everyday.call()  # takes the free channel, and gets no response
        await asyncio.sleep(0.2)
        urgent = await phone("urgent", "1 he is not breathing")
        urgent.call()
        await eventually(lambda: gw.server.no_answer_since is not None)
        _, view = await asyncio.to_thread(http, gw, "GET", "/line")
        assert view["next_hop_silent_s"] is not None
        await asyncio.sleep(1.5)
        assert not everyday.finished.is_set() and not urgent.finished.is_set()
        net.regain_signal()
        await asyncio.wait_for(urgent.connected.wait(), 8)
        assert not everyday.connected.is_set()
        assert gw.server.no_answer_since is None
        urgent.hang_up()
        await asyncio.wait_for(everyday.connected.wait(), 8)


@sync
async def test_a_wrong_channel_number_is_corrected() -> None:
    class Full(Network):
        room = 1

        def on(self, msg: str, addr: tuple[str, int]) -> None:
            cid = head(msg, "Call-ID")[0]
            if msg.startswith("INVITE") and cid not in self.invites and len(self.live) >= self.room:
                self.send(self.reply(msg, "503 Service Unavailable", "full"), addr)
            elif not msg.startswith("ACK") or cid in self.invites:
                super().on(msg, addr)

    async with running(5, Full()) as (gw, net, phone):
        phones = [await phone(f"p{i}") for i in range(4)]
        for p in phones:
            p.call()
            await asyncio.sleep(0.1)
        await eventually(lambda: gw.line.rooms["cell-1"].limit == 1)
        assert not any(p.finished.is_set() for p in phones), "a refusal is not the caller's fault"
        for p in phones:
            await asyncio.wait_for(p.connected.wait(), 5)
            p.hang_up()
        assert net.peak == 1


def test_a_learned_limit_rises_again_and_gives_way_to_the_operator() -> None:
    line = Line(3)
    line.request("a", "A", "s", 0)
    line.taken("a", 0)
    for t, i in enumerate("bcd"):  # two are sent on, and the third when the first is refused
        line.request(i, i, "s", t / 10)
    for i in "bcd":
        line.back(i, 1, refused=True)
    assert line.rooms["s"].limit == 1 and line.free("s") == 0
    assert [d for d in line.tick(1 + RAISE_S) if isinstance(d, Connect)] == [Connect("b")]
    line.taken("b", 2 + RAISE_S)
    assert line.rooms["s"].limit is None, "back at the stated number"
    for i in "cd":
        line.back(i, 90, refused=True)
    assert Connect("c") in line.set_channels("s", 3, 91)


@sync
async def test_setting_the_system_clock_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    real = time.time
    async with running(1) as (gw, _, phone):
        p = await phone("p")
        p.call()
        await asyncio.wait_for(p.connected.wait(), 5)
        monkeypatch.setattr(time, "time", lambda: real() + 5 * 3600)
        await asyncio.sleep(1.2)
        assert gw.line.free("cell-1") == 0, "the call is still in progress"


# ---------------------------------------------------------------- strangers


@sync
async def test_a_stranger_can_neither_answer_nor_call_in_someones_place() -> None:
    async with running(0) as (gw, _, _p):
        gw.server.datagram_received(call("sip:vic@x", 1), HOME)
        gw.server.datagram_received(text("sip:vic@x", 2, "1 he is not breathing"), HOME)
        gw.server.datagram_received(text("sip:vic@x", 3, "3"), STRANGER)
        assert gw.line.callers["sip:vic@x|10.0.0.9"].choice == 1
        for n in range(10, 13):
            gw.server.datagram_received(call("sip:tim@x", n), STRANGER)
        gw.server.datagram_received(call("sip:tim@x", 20), HOME)
        assert any(leg.caller == "sip:tim@x|10.0.0.9" for leg in gw.server.by_id.values())


@sync
async def test_inventing_a_cell_gives_no_channels_unless_the_network_names_it() -> None:
    async with running(2) as (gw, _, _p):
        for n in range(50):
            gw.server.datagram_received(call(f"sip:p{n}@x", n, cell=f"fake{n}"), STRANGER)
        assert sum(map(len, gw.line.in_use.values())) == 2
    async with running(2, trust_identity=True) as (gw, _, _p):
        data = call("sip:p@x", 1, cell="said-by-phone").replace(
            b"Content-Type",
            b"P-Access-Network-Info: 3GPP-E-UTRAN-FDD; utran-cell-id-3gpp=real; network-provided"
            b"\r\nContent-Type",
        )
        gw.server.datagram_received(data, HOME)
        assert set(gw.line.in_use) == {"real"}


def test_calls_move_to_their_station_when_the_operator_lists_it() -> None:
    line = Line(1)
    line.request("a", "A", "default", 0, cell="new")
    line.request("b", "B", "default", 1, cell="new")
    line.request("c", "C", "default", 2)
    assert line.set_channels("new", 2, 3) == [Connect("c"), Connect("b")]
    assert line.in_use == {"default": {"c"}, "new": {"a", "b"}}


@sync
async def test_one_caller_cannot_flood_the_line_or_bury_their_own_first_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with running(0) as (gw, _, _p):
        gw.server.datagram_received(call("sip:a@x", 1), HOME)
        gw.server.datagram_received(text("sip:a@x", 2, "1 he is not breathing"), HOME)
        for n in range(3, 2000):
            gw.server.datagram_received(text("sip:a@x", n, "please hurry " * 9), HOME)
        person = gw.line.callers["sip:a@x|10.0.0.9"]
        assert person.answers == core.FREE_ANSWERS and "not breathing" in person.words
        later = gw.server.clock() + core.ANSWER_GAP_S
        monkeypatch.setattr(gw.server, "clock", lambda: later)
        gw.server.datagram_received(text("sip:a@x", 5000, "he is blue"), HOME)
        assert person.words.endswith("he is blue"), "news still counts, only more slowly"


def test_the_order_does_not_grow_with_every_change() -> None:
    line = Line(0)
    line.request("a", "A", "s", 0)
    for t in range(5000):
        line.answer("A", "1 help", t)
    assert len(line._heaps["s"]) < 100 and line.set_channels("s", 1, 9999) == [Connect("a")]


@sync
async def test_a_flood_of_calls_is_bounded_and_emergencies_still_get_in() -> None:
    async with running(0, max_calls=20) as (gw, _, _p):
        for n in range(60):
            gw.server.datagram_received(call(f"sip:p{n}@x", n), HOME)
        assert len(gw.server.by_id) == 20 and gw.server.turned_away == 40
        gw.server.datagram_received(call("sip:e@x", 99, to="tel:112"), HOME)
        assert gw.line.order("cell-1")[0].emergency


@sync
async def test_thousands_of_calls_ending_together_do_not_stop_the_gateway() -> None:
    async with running(0) as (gw, _, _p):
        for n in range(4000):
            gw.server.datagram_received(call(f"sip:p{n}@x", n), HOME)
        now = gw.server.clock()
        for leg in gw.server.by_id.values():
            leg.state, leg.done_t = "failed", now - 100
        start = time.perf_counter()
        gw.server._every_second(now)
        assert time.perf_counter() - start < 0.5 and not gw.server.by_call_id


@sync
async def test_the_timers_keep_time_under_load(monkeypatch: pytest.MonkeyPatch) -> None:
    async with running(0) as (gw, _, _p):
        beats: list[float] = []

        def busy(now: float) -> None:
            beats.append(time.perf_counter())
            time.sleep(0.2)

        monkeypatch.setattr(gw.server, "_every_second", busy)
        await asyncio.sleep(4.5)
        assert (beats[-1] - beats[0]) / (len(beats) - 1) < 1.05


# ---------------------------------------------------------------- messages


def _damaged(rng: random.Random) -> bytes:
    base = [
        call("sip:a@x", 1),
        text("sip:a@x", 1, "1 help"),
        *(request(m, "sip:b@y", "sip:a@x", 1) for m in ("BYE", "CANCEL", "ACK", "OPTIONS")),
        b"SIP/2.0 200 OK\r\n" + call("sip:a@x", 1).split(b"\r\n", 1)[1],
    ]
    bits = [b";", b",", b"<", b">", b'"', "²".encode(), "٣".encode(), b"\r\n", b"\0", b":"]
    bits += [b" ", b"=", b"@", b"-1", b"9" * 30, b"sip:", b"\xff"]
    m = bytearray(rng.choice(base))
    for _ in range(rng.randint(1, 4)):
        i = rng.randrange(len(m))
        m[i : i + rng.choice([0, 0, 1, 5, 25])] = rng.choice(bits)
    return bytes(m)


@sync
async def test_no_damaged_message_causes_a_fault() -> None:
    rng = random.Random(7)
    async with running(1) as (gw, _, phone):
        for n in range(8000):
            gw.server.datagram_received(_damaged(rng), ("10.0.0.9", rng.randint(1, 65535)))
            if n % 500 == 0:
                await asyncio.sleep(0)
        assert gw.server.errors == 0 and gw.server.dropped > 1000
        gw.set_channels("cell-1", 50)
        p = await phone("p")
        p.call()
        await asyncio.wait_for(p.connected.wait(), 5)


@sync
async def test_a_fault_in_one_message_does_not_reach_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with running(1) as (gw, _, phone):
        real = gw.server.station_of

        def faulty(msg: Any) -> tuple[str, str]:
            if "bad" in msg.get("from"):
                raise RuntimeError("a bug")
            return real(msg)

        monkeypatch.setattr(gw.server, "station_of", faulty)
        gw.server.datagram_received(call("sip:bad@x", 1), HOME)
        assert gw.server.errors == 1
        p = await phone("p")
        p.call()
        await asyncio.wait_for(p.connected.wait(), 5)


@pytest.mark.parametrize("bad", [b"Via: ;", b"Via: SIP/2.0/UDP ;branch=z9hG4bK1", b"Via: x"])
def test_a_via_without_an_address_is_refused(bad: bytes) -> None:
    lines = call("sip:a@x", 1).split(b"\r\n")
    lines[1] = bad
    with pytest.raises(SipError):
        parse(b"\r\n".join(lines))


@pytest.mark.parametrize(
    "uri",
    ["sip:112@h", "tel:112", "TEL:112;phone-context=+44", "sip:112;phone-context=+44@h;user=phone"],
)
def test_every_way_to_dial_a_number_is_understood(uri: str) -> None:
    assert user(uri) == "112"


def test_one_phone_is_one_caller_however_its_number_is_written() -> None:
    ways = [
        "<sip:+447700900123@ims.example;user=phone>;tag=1",
        "tel:+44-7700-900123",
        "<tel:+44(7700)900123>",
    ]
    assert {identity(w) for w in ways} == {"tel:+447700900123"}
    assert identity("<sip:ann@Home.example>") != identity("<sip:ann@other.example>")


def test_long_answers_keep_their_beginning_and_end() -> None:
    kept = shorten("he is not breathing " + "x" * 900 + " now blue")
    assert len(kept) <= core.MAX_WORDS
    assert kept.startswith("he is not breathing") and kept.endswith("now blue")
