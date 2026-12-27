"""Who connects first. Fixed rules, no scores: every place in line can be explained.

    1  a life is at risk
    2  a hospital, care home or rescue line (known to the operator in advance)
    3  someone is injured or ill, is losing a supply that keeps them alive (insulin, dialysis),
       is without water, food, shelter, or medicine, or the signs disagree about danger
    4  unclear: has not answered, not read yet, or the words do not match the option chosen
    5  calls that are not urgent

Inside a level, danger described in words goes before danger only claimed by option, and before
calls to an emergency number whose caller answers that nobody is hurt. Then, in
levels 1 and 3, whoever is farthest from help, counted as a head start in line
(`lifeline.line.help`), and otherwise whoever has waited longest. The AI never sees the option
someone chose and never sees or sets the order: it only says what the words mean. Doubt, silence
and AI failure never put anyone behind calls that are not urgent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from lifeline.models import SourceRole

LEVELS = {
    1: "life at risk",
    2: "hospital or rescue line",
    3: "injured or ill",
    4: "unclear",
    5: "not urgent",
}


# Someone may have to travel to these callers. A hospital is help itself, and an everyday call
# needs none. "Unclear" stays out as well: most of those callers have an everyday call and have not
# said so yet, and a head start for the far ones delayed people in danger who cannot answer
# (experiment E12).
HELP_TRAVELS = frozenset({1, 3})


class Reading(BaseModel):
    """What the AI understood from one caller's words."""

    id: str
    meaning: str = Field(default="", description="the whole answer in plain English, faithfully")
    understood: bool = Field(
        default=True, description="false if you are not sure what some of the words mean"
    )
    life_at_risk: Literal["yes", "no", "unclear"]
    injured_or_ill: bool
    lacks_essentials: bool = Field(
        default=False, description="people are without water, food, shelter, or medicine they need"
    )
    quote: str = Field(description="the caller's own words this rests on, copied exactly")
    summary: str = Field(description="what is wrong, in English, at most ten words")


OPTION_1 = "says a life is in danger"


@dataclass(frozen=True)
class Place:
    level: int
    why: str
    described: bool = False  # danger stated in words, not only by option
    review: str = ""  # something an operator may want to look at


def place(
    role: SourceRole,
    emergency: bool,
    choice: int | None,
    words: str,
    danger_words: list[str],
    reading: Reading | None,
    lost_supply: list[str] | None = None,
) -> Place:
    if emergency:
        # Never below level 1: the number is a claim that nobody here may overrule. But a caller who
        # then says that nobody is hurt comes after those who describe a danger.
        harmless = (
            not words and choice == 3
            if reading is None
            else reading.life_at_risk == "no"
            and reading.understood
            and not (reading.injured_or_ill or reading.lacks_essentials)
            and choice != 1
        )
        if not harmless or danger_words or lost_supply:
            return Place(1, "called an emergency number", described=True)
        said = reading.summary if reading else "says it is something else"
        return Place(1, said, review="called an emergency number; the answer names no danger")
    if reading is not None and reading.life_at_risk == "yes":
        return Place(1, reading.summary or "a life is at risk", described=True)
    known = role in (SourceRole.FACILITY, SourceRole.RESPONDER)
    if reading is None:
        if danger_words:
            return Place(1, f"mentions {', '.join(danger_words)}; not read yet", described=True)
        if choice == 1:
            return Place(1, OPTION_1 + ("; not read yet" if words else ""))
        if known:
            return Place(2, "known hospital or rescue line")
        if lost_supply:
            return Place(3, f"may be without {', '.join(lost_supply)}; not read yet")
        if choice == 2:
            return Place(3, "says someone is injured or ill" + ("; not read yet" if words else ""))
        if choice == 3 and not words:
            return Place(5, "says it is something else")
        return Place(4, "answer not read yet" if words else "has not answered")
    what = reading.summary
    unclear = reading.life_at_risk == "unclear" or not reading.understood
    if choice == 1 and unclear:  # words can only take back a danger if they are understood
        return Place(1, what or OPTION_1, review="said a life is in danger; the words are unclear")
    if known:
        return Place(2, what or "known hospital or rescue line")
    if danger_words:
        return Place(3, what, review=f"mentions {', '.join(danger_words)}, read as not in danger")
    if lost_supply:
        return Place(3, what, review=f"may be without {', '.join(lost_supply)}")
    if reading.injured_or_ill or reading.lacks_essentials:
        return Place(3, what)
    if choice == 2 and unclear:
        return Place(3, what, review="said someone is injured or ill; the words are unclear")
    if choice == 1:
        return Place(4, what, review="said a life is in danger; the words say otherwise")
    if choice == 2:
        return Place(4, what, review="said someone is injured or ill; the words say otherwise")
    if unclear:
        return Place(4, what)
    return Place(5, what)
