"""How many calls a station can really carry, worked out from what the network accepts.

The operator states a number, but it can be wrong, and a station that fails tells nobody. Without
a correct number Lifeline would forward calls that the network then refuses, and the order would
no longer decide who connects. Each refusal is therefore taken as information. A refused call
stays in line, so finding out costs nobody their place.

* One refusal has two possible causes: the station is full, or only this call cannot be carried,
  for example because the line it wants to reach is down. The call steps aside for a moment and
  the next one is tried. If the network accepts that one, the refusal is held against the call: it
  waits longer after every further refusal, and these say nothing about the station any more.
  Callers who cannot be connected can thus not close the station for everyone else.
* After `STRIKES` refusals of different calls in a row the station has reached its limit.
* The limit is then tested with one more call every `RAISE_S`, or every `PROBE_S` if the station
  carries less than half of what it did, which is how an outage looks. When the test succeeds, the
  limit grows by two with every accepted call, so a station that returns after an outage fills
  within seconds, in the order of the line.
"""

from __future__ import annotations

from dataclasses import dataclass, field

STRIKES = 3
RAISE_S = 30.0
PROBE_S = 5.0
ASIDE_S, ASIDE_MAX_S = 2.0, 60.0


@dataclass
class Room:
    limit: int | None = None  # None: as stated by the operator
    peak: int = 0  # the most calls in progress when the network accepted one
    strikes: int = 0  # refusals since the network last accepted a call
    since: float = 0.0  # when the limit was last found or tested
    failing: bool = False  # the station carries far less than it did
    testing: bool = False  # one call more than the limit is being tried
    growing: bool = False  # the last test succeeded
    refusals: set[str] = field(default_factory=set)  # the calls behind `strikes`

    def refused(self, call: str, using: int, carrying: int, now: float) -> bool:
        """The network had no room for a call. `using` counts the calls sent on and `carrying`
        those it has accepted, both without this one. True if the call should step aside."""
        tested, self.testing, self.growing = self.testing, False, False
        self.strikes += 1
        if tested or self.strikes >= STRIKES:
            self.limit, self.since = using, now
            self.failing = 2 * carrying < self.peak or carrying == 0
            if tested and not self.failing:
                return False  # the station is full, as expected: no reason to blame the call
        self.refusals.add(call)
        return True

    def accepted(self, carrying: int, stated: int) -> set[str]:
        """The network took a call. Returns the calls that were refused for the station's sake."""
        innocent = self.refusals if self.failing else set()
        self.strikes, self.refusals, self.failing = 0, set(), False
        self.peak = max(self.peak, carrying)
        if self.testing:
            self.testing, self.growing = False, True
        if self.limit is not None and self.growing:
            self.limit += 2
            if self.limit >= stated:
                self.limit = None
        return innocent

    def due(self, now: float, stated: int) -> bool:
        """Time to try one call more than the limit allows."""
        if self.limit is None or now - self.since < (PROBE_S if self.failing else RAISE_S):
            return False
        self.limit, self.since, self.testing = self.limit + 1, now, True
        if self.limit >= stated:
            self.limit = None
        return True


def aside(times: int) -> float:
    """How long a call that was refused steps aside, longer every time."""
    return min(ASIDE_MAX_S, ASIDE_S * 2.0 ** min(times - 1, 6))
