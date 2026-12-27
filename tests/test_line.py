"""The line's rules, without any network."""

from __future__ import annotations

from lifeline.line.core import Ask, Connect, Line, Read, parse_answer
from lifeline.line.priority import Reading, place
from lifeline.line.reading import checked
from lifeline.models import SourceRole


def _reading(danger: str = "no", hurt: bool = False) -> Reading:
    return Reading(
        id="x",
        life_at_risk=danger,
        injured_or_ill=hurt,
        quote="q",
        summary="s",  # type: ignore[arg-type]
    )


def _say(line: Line, caller: str, text: str, danger: str, t: float, hurt: bool = False) -> None:
    line.answer(caller, text, t)
    line.read(caller, line.callers[caller].revision, _reading(danger, hurt), t)


def _order(line: Line, station: str = "s") -> list[str]:
    return [c.caller for c in line.order(station)]


def test_answers_are_understood() -> None:
    assert parse_answer("1") == (1, "")
    assert parse_answer(" 1. my dad  is not breathing ") == (1, "my dad is not breathing")
    assert parse_answer("2my wrist") == (2, "my wrist")
    assert parse_answer("10 people are hurt") == (None, "10 people are hurt")
    assert parse_answer("help") == (None, "help")
    assert len(parse_answer("x" * 9999)[1]) == 500


def test_nobody_waits_or_is_asked_while_there_is_room() -> None:
    line = Line(2)
    assert line.request("a", "A", "s", 0) == [Connect("a")]
    assert line.request("b", "B", "s", 1) == [Connect("b")]
    out = line.request("c", "C", "s", 2)
    assert [type(d) for d in out] == [Ask] and out[0].step == "popup"  # type: ignore[union-attr]


def test_order_is_urgency_then_time_waited() -> None:
    line = Line(0)
    for i, who in enumerate(("chat", "silent", "danger2", "danger1", "chat2")):
        line.request(who, who, "s", float(i))
    _say(line, "chat", "3 saying hello", "no", 10)
    _say(line, "chat2", "3 saying hello", "no", 10)
    _say(line, "danger1", "1 not breathing", "yes", 11)
    _say(line, "danger2", "1 not breathing", "yes", 12)
    assert _order(line) == ["danger2", "danger1", "silent", "chat", "chat2"]


def test_claiming_danger_works_until_the_words_are_read() -> None:
    line = Line(0)
    for i, who in enumerate(("silent", "liar", "real")):
        line.request(who, who, "s", float(i))
    line.answer("liar", "1 my wifi is down", 5)
    assert _order(line)[0] == "liar", "danger is believed until read"
    line.read("liar", 1, _reading("no"), 6)
    _say(line, "real", "she is unconscious", "yes", 7)
    assert _order(line) == ["real", "silent", "liar"]
    assert "otherwise" in line.calls["liar"].review


def test_danger_in_words_goes_before_danger_only_claimed() -> None:
    line = Line(0)
    line.request("tap", "tap", "s", 0)
    assert not [d for d in line.answer("tap", "1", 1) if isinstance(d, Read)], "nothing to read"
    line.request("words", "words", "s", 2)
    _say(line, "words", "crushing chest pain", "yes", 3)
    assert _order(line) == ["words", "tap"]


def test_every_rule_of_the_order() -> None:
    c, f = SourceRole.CITIZEN, SourceRole.FACILITY
    level = lambda *a: place(*a).level  # noqa: E731
    assert level(c, True, None, "", [], None) == 1
    assert level(c, True, 3, "x", [], _reading("no")) == 1, "an emergency number stays first"
    assert not place(c, True, 3, "", [], None).described, "but it goes behind described dangers"
    assert not place(c, True, 3, "x", [], _reading("no")).described
    assert place(c, True, 3, "x", ["trapped"], _reading("no")).described, "danger words count"
    assert place(c, True, None, "x", [], _reading("no", True)).described, "someone is hurt"
    assert level(c, False, 1, "", [], None) == 1
    assert level(c, False, None, "x", ["trapped"], None) == 1
    assert level(c, False, None, "x", ["trapped"], _reading("no")) == 3, "they disagree: review"
    assert level(f, False, None, "", [], None) == 2
    assert level(f, False, None, "x", [], _reading("yes")) == 1
    for unsure in (_reading("unclear"), _reading("no").model_copy(update={"understood": False})):
        assert level(c, False, 1, "x", [], unsure) == 1, "doubt does not take a danger back"
        assert level(c, False, 2, "x", [], unsure) == 3
    assert level(c, False, 1, "x", [], _reading("no")) == 4
    assert level(c, False, 2, "", [], None) == 3
    assert level(c, False, 2, "wrist", [], _reading("no", True)) == 3
    assert level(c, False, 2, "wifi", [], _reading("no")) == 4
    assert level(c, False, None, "", [], None) == 4
    assert level(c, False, None, "help", [], _reading("unclear")) == 4
    assert level(c, False, 3, "", [], None) == 5
    assert level(c, False, None, "hi mum", [], _reading("no")) == 5


def test_what_a_reading_is_unsure_of_or_people_lack_is_never_called_not_urgent() -> None:
    c = SourceRole.CITIZEN
    unsure = _reading("no").model_copy(update={"understood": False})
    assert place(c, False, None, "gen moun", [], unsure).level == 4
    thirsty = _reading("no").model_copy(update={"lacks_essentials": True})
    assert place(c, False, None, "no water since monday", [], thirsty).level == 3


def test_a_judgement_needs_the_callers_own_words() -> None:
    r = _reading("yes").model_copy(update={"quote": "he is dead"})
    assert checked(r, "my cat is hungry").life_at_risk == "unclear"
    ok = _reading("yes").model_copy(update={"quote": "wont wake up"})
    assert checked(ok, "she WONT wake up!!").life_at_risk == "yes"
    assert checked(_reading("no"), "ambulance").life_at_risk == "unclear", "never nothing"


def test_a_second_answer_adds_to_the_first_and_late_readings_are_ignored() -> None:
    line = Line(0)
    line.request("a", "A", "s", 0)
    line.answer("A", "3 waiting for news", 1)
    old = line.callers["A"].revision
    out = line.answer("A", "now he has stopped breathing", 2)
    assert isinstance(out[0], Read)
    assert "news" in out[0].words and "stopped breathing" in out[0].words
    line.read("A", old, _reading("no"), 3)
    assert line.callers["A"].reading is None


def test_connected_calls_are_never_cut_off() -> None:
    line = Line(1)
    line.request("a", "A", "s", 0)
    line.request("b", "B", "s", 1, emergency=True)
    assert line.set_channels("s", 0, 2) == []
    assert line.calls["a"].state == "connected" and line.calls["b"].state == "waiting"
    assert line.end("a", 3) == [], "no channel to give while the station is down"
    assert line.set_channels("s", 1, 4) == [Connect("b")]


def test_places_expire_and_getting_through_uses_one_up() -> None:
    line = Line(0, place=100)
    line.request("a1", "A", "s", 0)
    line.leave("a1", 10)
    line.request("a2", "A", "s", 90)
    assert line.callers["A"].since == 0
    line.leave("a2", 95)
    line.tick(300)
    assert "A" not in line.callers and not line.calls
    line.request("a3", "A", "s", 301)
    assert line.callers["A"].since == 301
    line.set_channels("s", 1, 302)
    line.end("a3", 310)
    line.set_channels("s", 0, 311)
    line.request("a4", "A", "s", 312)
    assert line.callers["A"].since == 312, "they got through: this is a new place"


def test_a_call_that_could_not_be_completed_keeps_its_place() -> None:
    line = Line(1)
    line.request("a", "A", "s", 0)
    line.end("a", 5, completed=False)
    line.set_channels("s", 0, 6)
    line.request("b", "A", "s", 7)
    assert line.callers["A"].since == 0


def test_thousands_can_wait() -> None:
    line = Line(0)
    n = 5000
    for i in range(n):
        line.request(f"c{i}", f"P{i}", "s", float(i))
    for i in range(0, n, 10):
        _say(line, f"P{i}", "1 not breathing", "yes", n + i)
    out = line.set_channels("s", n // 10, 2 * n)
    assert {d.call for d in out if isinstance(d, Connect)} == {f"c{i}" for i in range(0, n, 10)}


def test_finished_calls_never_disturb_those_still_waiting() -> None:
    line = Line(default_channels=1)
    line.request("a", "ann", "s", 0)
    line.request("b", "bob", "s", 1)
    line.request("c", "cat", "s", 2)
    line.end("a", 3)  # ann is done and forgotten; bob connects
    line.tick(4)
    asked = [d for t in range(5, 60) for d in line.tick(t)]
    assert [d.call for d in asked if isinstance(d, Ask)] == ["c"], "cat still gets the text"
    line.tick(5 + line.place)
    line.tick(10 + line.place)  # old calls are cleared out
    assert "a" not in line.calls and "c" in line.calls


def test_a_silent_phone_is_passed_over_and_returns_to_its_place() -> None:
    line = Line(default_channels=1)
    line.request("a", "ann", "s", 0)
    for i, who in enumerate(("bob", "cat", "dan")):
        line.request(who[0], who, "s", i + 1)
    assert line.end("a", 10) == [Connect("b")]
    assert line.silent("b", 12) == [Connect("c")], "the channel goes to whoever is next"
    line.answer("bob", "2 my arm is broken", 13)
    assert line.end("c", 14) == [Connect("d")], "an answer alone does not bring a phone back"
    assert line.heard("b", 15) == [], "back in line, but no channel is free"
    assert [c.id for c in line.order("s")] == ["b"]
    assert line.end("d", 16) == [Connect("b")]
