"""The order of the line follows from six axioms (Section 3 of the paper). Here every combination of
what can be known about a caller is placed, and none may break them."""

from __future__ import annotations

import inspect
from itertools import product

import pytest

from lifeline.line.core import Line
from lifeline.line.help import Distances, HelpMap, MapCell, MapHelp
from lifeline.line.priority import Place, Reading, place
from lifeline.models import SourceRole

KNOWN = (SourceRole.FACILITY, SourceRole.RESPONDER)


def _reading(danger: str, understood: bool, hurt: bool, lacks: bool) -> Reading:
    return Reading(
        id="x",
        understood=understood,
        life_at_risk=danger,  # type: ignore[arg-type]
        injured_or_ill=hurt,
        lacks_essentials=lacks,
        quote="q",
        summary="s",
    )


READINGS = [None] + [
    _reading(*r)
    for r in product(("yes", "no", "unclear"), (True, False), (True, False), (True, False))
]
# role, emergency number, digit, words, expressions of danger, what the AI read, lost supply
KNOWLEDGE = [
    (role, emergency, digit, words, danger, reading, supply)
    for role, emergency, digit, words, danger, reading, supply in product(
        SourceRole,
        (True, False),
        (None, 1, 2, 3),
        ("", "words"),
        ([], ["x"]),
        READINGS,
        ([], ["y"]),
    )
    if words or not (danger or supply or reading)  # without words there is nothing to find or read
]


def test_1_only_evidence_of_harm_counts() -> None:
    assert set(inspect.signature(place).parameters) == {
        "role", "emergency", "choice", "words", "danger_words", "reading", "lost_supply",
    }  # fmt: skip
    # Being registered counts only for hospitals, care homes and rescue lines.
    for _, *rest in KNOWLEDGE:
        others = {place(role, *rest) for role in SourceRole if role not in KNOWN}
        assert len(others) == 1


def test_2_a_threat_to_life_comes_before_every_lesser_harm() -> None:
    for k in KNOWLEDGE:
        _, _, digit, _, danger, reading, _ = k
        unclear = reading and (reading.life_at_risk == "unclear" or not reading.understood)
        read = reading and reading.life_at_risk == "yes"
        threat = read or (digit == 1 and unclear) or (not reading and (danger or digit == 1))
        if threat:
            assert place(*k).level == 1, k


def test_2_neither_waiting_nor_distance_outweighs_it() -> None:
    far = Distances(
        HelpMap(
            cells=[MapCell(id="near", lat=0, lon=0), MapCell(id="far", lat=1, lon=1)],
            help=[MapHelp(name="h", lat=0, lon=0)],
        )
    )
    line = Line(0)
    line.distances = far
    line.request("hurt", "hurt", "s", 0, cell="far")
    line.answer("hurt", "2", 1)
    line.request("danger", "danger", "s", 50_000, cell="near")
    line.answer("danger", "1", 50_001)
    assert [c.caller for c in line.order("s")] == ["danger", "hurt"]


def test_3_equal_dangers_are_ordered_by_the_longest_wait_for_help() -> None:
    line = Line(0)
    line.distances = Distances(
        HelpMap(
            cells=[MapCell(id=c, lat=0, lon=0, minutes=m) for c, m in (("5", 5), ("30", 30))],
            help=[MapHelp(name="h", lat=0, lon=0)],
        )
    )
    # minute of the call minus travel time of help: -2, -5 and -10
    for who, minute, cell in (("late far", 28, "30"), ("early near", 0, "5"), ("far", 20, "30")):
        line.request(who, who, "s", minute * 60, cell=cell)
        line.answer(who, "1", minute * 60 + 1)
    assert [c.caller for c in line.order("s")] == ["far", "early near", "late far"]


def _known_to_be_able_to_wait(
    role: SourceRole,
    emergency: bool,
    digit: int | None,
    words: str,
    danger: list[str],
    reading: Reading | None,
    supply: list[str],
) -> bool:
    """As the papers define it: the caller says so, and no other signal speaks against it."""
    against = emergency or role in KNOWN or danger or supply or digit in (1, 2)
    if reading is None:
        says_so = digit == 3 and not words
    else:
        harm = reading.injured_or_ill or reading.lacks_essentials
        says_so = reading.understood and reading.life_at_risk == "no" and not harm
    return says_so and not against


def test_4_only_what_is_known_to_be_able_to_wait_is_placed_behind_silence() -> None:
    silent = place(SourceRole.CITIZEN, False, None, "", [], None).level
    able = 0
    for k in KNOWLEDGE:
        known = _known_to_be_able_to_wait(*k)
        able += known
        assert (place(*k).level > silent) == known, k
    assert able


def test_4_words_that_are_not_understood_never_lower_a_place() -> None:
    for role, emergency, digit, words, danger, reading, supply in KNOWLEDGE:
        if reading and (reading.life_at_risk == "unclear" or not reading.understood):
            alone = place(role, emergency, digit, "", [], None).level
            assert place(role, emergency, digit, words, danger, reading, supply).level <= alone


@pytest.mark.parametrize("channels", [0, 1, 5])
def test_5_the_order_is_the_same_with_every_capacity(channels: int) -> None:
    said = {"a": "3", "b": "", "c": "2", "d": "1", "e": "3", "f": "1"}

    def ordered(n: int) -> list[str]:
        line = Line(n)
        for i in range(n):  # occupied by others
            line.request(f"x{i}", f"x{i}", "s", 0)
        for i, (who, text) in enumerate(said.items()):
            line.request(who, who, "s", i + 1.0)
            if text:
                line.answer(who, text, 10)
        return [c.caller for c in line.order("s")]

    assert ordered(channels) == ordered(0) == ["d", "f", "c", "b", "a", "e"]


def test_6_the_same_facts_give_the_same_place_and_a_reason() -> None:
    for k in KNOWLEDGE:
        first: Place = place(*k)
        assert first == place(*k)
        assert first.why
