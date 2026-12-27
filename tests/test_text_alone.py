"""A text can get out of a damaged area when a call cannot. It has to count."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from lifeline.line import core
from lifeline.line.core import Ask, Connect, Line, Read
from tests.fakes import KeywordAnswers
from tests.test_gateway_calls import eventually, http, known_as, running, sync
from tests.test_hardening import HOME, call, request, text

GSM = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ÄÖÑÜ§¿äöñüà")


def test_a_text_alone_gives_a_place_that_the_call_takes_later() -> None:
    line = Line(0)
    assert line.answer("cut off", "1", 0) == [], "an option needs no reading"
    line.request("a", "waiting", "s", 10)
    line.answer("waiting", "1", 11)
    assert not any(isinstance(d, Ask) for d in line.request("b", "cut off", "s", 600))
    assert [c.caller for c in line.order("s")] == ["cut off", "waiting"], "since their text"
    assert line.set_channels("s", 1, 601) == [Connect("b")]


def test_a_text_alone_connects_nobody_and_holds_nobody_up() -> None:
    line = Line(1)
    line.answer("A", "1 trapped", 0)
    assert line.free("s") == 1 and not line.order("s") and line.without_call(1) == 1
    assert Connect("b") in line.request("b", "B", "s", 2), "no channel is kept for a text"


def test_words_are_read_before_the_call_arrives_and_again_only_if_needed() -> None:
    line = Line(0)
    (read,) = line.answer("A", "1 the wall fell on my brother", 0)
    assert isinstance(read, Read)
    assert read in line.request("a", "A", "s", 5), "not read yet: still wanted"
    line.leave("a", 6)
    line.unreadable("A", read.revision)
    assert not line.request("b", "A", "s", 7), "neither asked nor read a second time"


def test_a_place_from_a_text_lasts_from_the_latest_text_and_then_expires() -> None:
    line = Line(0, place=100)
    line.answer("A", "2 cut my arm", 0)
    line.answer("A", "still bleeding", 90)
    line.tick(150)
    assert line.callers["A"].since == 0 and line.callers["A"].words == "cut my arm still bleeding"
    line.tick(191)
    assert "A" not in line.callers


def test_a_text_after_a_finished_call_does_not_bring_the_used_place_back() -> None:
    line = Line(1)
    line.request("a", "A", "s", 0)
    line.end("a", 60)
    line.answer("A", "3 thanks", 61)
    assert line.callers["A"].since == 61


def test_switched_off_a_text_gives_no_place() -> None:
    line = Line(0)
    line.set_active(False, 0)
    line.answer("A", "1", 1)
    assert not line.callers


def test_each_message_fits_in_one_text() -> None:
    letters = GSM | {chr(c) for r in ((65, 91), (97, 123)) for c in range(*r)}
    for message in (core.QUESTION, core.REMINDER):
        assert len(message) <= 160 and set(message) <= letters


@sync
async def test_in_an_outage_a_text_puts_the_call_that_follows_first(tmp_path: Path) -> None:
    state = tmp_path / "places.db"
    async with running(channels=0, state=state) as (gw, _, phone):
        cut_off = await phone("cut-off")
        cut_off.tell("1 my son is unconscious")
        await eventually(lambda: gw.reader.read == 1)
        since = gw.line.callers[known_as(cut_off)].since
        view = await asyncio.to_thread(http, gw, "GET", "/line")
        assert view[1]["places_without_call"] == 1
    async with running(channels=0, state=state) as (gw, net, phone):  # and it survives a restart
        sister = await phone("sister", says="3 calling my sister")
        hurt = await phone("hurt", says="2 broken wrist")
        for p in (sister, hurt):
            p.call()
        await eventually(lambda: gw.reader.read == 2)
        cut_off = await phone("cut-off")
        cut_off.call()
        await eventually(lambda: len(gw.line.order("cell-1")) == 3)
        assert gw.line.callers[known_as(cut_off)].since == since and not cut_off.questions
        for n in range(1, 4):
            await asyncio.to_thread(http, gw, "PUT", "/stations/cell-1", {"channels": n})
            await eventually(lambda n=n: len(net.live) == n)
        assert net.invites == [cut_off.call_id, hurt.call_id, sister.call_id]


@sync
async def test_words_that_a_restart_left_unread_are_read_when_the_call_returns(
    tmp_path: Path,
) -> None:
    class Down(KeywordAnswers):
        def read(self, *_: object, **__: object) -> dict[str, core.Reading]:
            raise ConnectionError("no way out")

    state = tmp_path / "places.db"
    async with running(channels=0, state=state, ai=Down()) as (gw, _, phone):
        (await phone("p")).tell("fell off a ladder")
        await eventually(lambda: bool(gw.line.callers))
    async with running(channels=0, state=state) as (gw, _, phone):
        (await phone("p")).call()
        await eventually(lambda: gw.reader.read == 1)


@sync
async def test_texts_from_strangers_are_bounded_and_what_is_not_text_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with running(0, max_calls=20) as (gw, _, _p):
        sent: list[bytes] = []
        monkeypatch.setattr(gw.server, "_send", lambda data, _addr: sent.append(data))
        gw.server.datagram_received(call("sip:first@x", 1), HOME)
        for n in range(60):
            gw.server.datagram_received(text(f"sip:p{n}@x", n, "1 help"), HOME)
        assert len(gw.line.callers) == 20 and gw.server.turned_away == 41
        gw.server.datagram_received(text("sip:first@x", 90, "1 help"), HOME)
        assert gw.line.callers["sip:first@x|10.0.0.9"].choice == 1, "who is in line is heard"
        photo = request("MESSAGE", "sip:lifeline@gateway", "sip:first@x", 91, "...")
        gw.server.datagram_received(photo.replace(b"text/plain", b"image/jpeg"), HOME)
        assert sent[-1].startswith(b"SIP/2.0 415") and b"Accept: text/plain" in sent[-1]
