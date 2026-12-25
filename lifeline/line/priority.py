"""Who connects first. Fixed rules, no scores: every place in line can be explained.

    1  a life is at risk
    2  a hospital, care home or rescue line (known to the operator in advance)
    3  someone is injured or ill, or the signs disagree about danger
    4  unclear: has not answered, not read yet, or the words do not match the option chosen
    5  everyday calls

Inside a level, danger described in words goes before danger only claimed by option, then
whoever has waited longest. The AI never sees the option someone chose and never sees or sets
the order: it only says what the words mean. Doubt, silence and AI failure never put anyone
behind everyday calls.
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
    5: "everyday call",
}


class Reading(BaseModel):
    """What the AI understood from one caller's words."""

    id: str
    life_at_risk: Literal["yes", "no", "unclear"]
    injured_or_ill: bool
    quote: str = Field(description="the caller's own words this rests on, copied exactly")
    summary: str = Field(description="what is wrong, in English, at most ten words")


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
) -> Place:
    if emergency:
        return Place(1, "called an emergency number", described=True)
    if reading is not None and reading.life_at_risk == "yes":
        return Place(1, reading.summary or "a life is at risk", described=True)
    known = role in (SourceRole.FACILITY, SourceRole.RESPONDER)
    if reading is None:
        if danger_words:
            return Place(1, f"mentions {', '.join(danger_words)}; not read yet", described=True)
        if choice == 1:
            return Place(1, "says a life is in danger" + ("; not read yet" if words else ""))
        if known:
            return Place(2, "known hospital or rescue line")
        if choice == 2:
            return Place(3, "says someone is injured or ill" + ("; not read yet" if words else ""))
        if choice == 3 and not words:
            return Place(5, "says it is something else")
        return Place(4, "answer not read yet" if words else "has not answered")
    what = reading.summary
    if known:
        return Place(2, what or "known hospital or rescue line")
    if danger_words:
        return Place(3, what, review=f"mentions {', '.join(danger_words)}, read as not in danger")
    if reading.injured_or_ill:
        return Place(3, what)
    if choice == 1:
        return Place(4, what, review="said a life is in danger; the words say otherwise")
    if choice == 2:
        return Place(4, what, review="said someone is injured or ill; the words say otherwise")
    if reading.life_at_risk == "unclear":
        return Place(4, what)
    return Place(5, what)
