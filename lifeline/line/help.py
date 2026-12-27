"""How far is help? Fixed rules, no AI: a map from the operator, roads, and the shortest way.

Two people whose lives are at risk do not have the same chances if one lives beside the hospital
and the other behind a damaged road. For the second, everything after the call takes longer, so
the call has to come first. The travel time is a head start in line, minute for minute: the
person who connects first is the one whom help would otherwise reach latest.

Where the caller is comes from the call, never from what they write:

1. the position sent with the call (RFC 6442), if it is within reach of its cell;
2. the cell the phone is on.

If nobody can say, the caller counts as typical: hiding a location gains nothing and costs
nothing. The map can be replaced while calls wait, when a road closes or a hospital fills up.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Annotated

import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from lifeline.models import RoadAccess, Zone
from lifeline.optimization.routing import RoadNetwork

LONGEST_MIN = 60.0  # longer ways, and places no road leads to, count as this long
MAX_POINTS = 2000  # cells and hospitals on one map
MAX_MAP_BYTES = 1_000_000
REACH = 2.0  # a phone can be this many cell radii away from the middle of its cell

EARTH_M = 6_371_000.0

Metres = npt.NDArray[np.float64]
Name = Annotated[str, Field(min_length=1, max_length=100)]


class _Point(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class MapCell(_Point):
    id: Name
    station: str = Field("", max_length=100)  # the shared line it belongs to, if not its own
    radius_m: float = Field(5000, gt=0, le=100_000)
    roads: RoadAccess = RoadAccess.OPEN
    minutes: float | None = Field(None, ge=0)  # known to the operator: replaces the estimate


class MapHelp(_Point):
    name: Name
    open: bool = True


class HelpMap(BaseModel):
    """What the operator states: the cells, the roads around them, and where help comes from."""

    model_config = ConfigDict(extra="forbid")

    cells: list[MapCell] = Field(min_length=1)
    help: list[MapHelp] = Field(min_length=1)

    @model_validator(mode="after")
    def _sound(self) -> HelpMap:
        if len(self.cells) + len(self.help) > MAX_POINTS:
            raise ValueError(f"at most {MAX_POINTS} cells and hospitals")
        for what, names in (
            ("cell", [c.id for c in self.cells]),
            ("help", [h.name for h in self.help]),
        ):
            if twice := next((n for n in names if names.count(n) > 1), None):
                raise ValueError(f"{what} {twice!r} is listed twice")
        return self


def read_map(raw: bytes) -> Distances:
    """The operator's JSON, checked as a whole: a map with a mistake changes nothing."""
    if len(raw) > MAX_MAP_BYTES:
        raise ValueError("the map is too large")
    try:
        return Distances(HelpMap.model_validate_json(raw))
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(x) for x in first["loc"])
        raise ValueError(f"{where}: {first['msg']}" if where else first["msg"]) from e


@dataclass(frozen=True)
class Help:
    minutes: float | None  # None: no open road leads there
    site: str  # where help would come from
    based_on: str  # what the location rests on, for the operator

    @property
    def head_start_s(self) -> float:
        minutes = LONGEST_MIN if self.minutes is None else min(self.minutes, LONGEST_MIN)
        return minutes * 60


class Distances:
    """Travel times worked out once per map, so that placing a call is only a lookup."""

    def __init__(self, stated: HelpMap) -> None:
        self.stated = stated
        # Hospitals are points of their own: a blocked road at one cell must not cut off the
        # hospital next to it from everybody else.
        points: dict[str, MapCell | MapHelp] = {f"c {c.id}": c for c in stated.cells}
        points |= {f"h {h.name}": h for h in stated.help}
        self._cells = {c.id: c for c in stated.cells}
        self._index = {c: i for i, c in enumerate(self._cells)}
        self._reach = REACH * np.array([c.radius_m for c in stated.cells])
        self._ids = list(points)
        self._lat = np.radians([p.lat for p in points.values()])
        self._lon = np.radians([p.lon for p in points.values()])
        self._net = RoadNetwork.build(
            [
                Zone(
                    id=i,
                    name=i,
                    lat=p.lat,
                    lon=p.lon,
                    radius_m=1,
                    population=0,
                    road_access=RoadAccess.OPEN if isinstance(p, MapHelp) else p.roads,
                )
                for i, p in points.items()
            ]
        )
        time, _, origin = self._net.dijkstra(
            {f"h {h.name}": (0.0, h.name) for h in stated.help if h.open}
        )
        self._time: dict[str, tuple[float | None, str]] = {
            i: (time.get(i), origin.get(i, "")) for i in points
        }
        for i, p in points.items():
            if not isinstance(p, MapHelp) and p.minutes is not None:
                self._time[i] = (p.minutes, "")
        middle = [self._time[f"c {c}"][0] for c in self._cells]
        self.typical = statistics.median(LONGEST_MIN if m is None else m for m in middle)

    def station(self, cell: str) -> str:
        """The shared line this cell belongs to, if the map names one."""
        c = self._cells.get(cell)
        return c.station if c else ""

    def of(self, cell: str, position: tuple[float, float] | None) -> Help:
        if position:
            away = self._away(*position)
            if self._reachable(cell, away):
                return self._from(*position, self._ids[int(np.argmin(away))])
        if cell in self._cells:
            return Help(*self._time[f"c {cell}"], "the cell")
        return Help(self.typical, "", "location unknown, counted as typical")

    def _away(self, lat: float, lon: float) -> Metres:
        """From one position to every point on the map."""
        la, lo = np.radians(lat), np.radians(lon)
        a = (
            np.sin((self._lat - la) / 2) ** 2
            + np.cos(la) * np.cos(self._lat) * np.sin((self._lon - lo) / 2) ** 2
        )
        return np.asarray(2 * EARTH_M * np.arcsin(np.sqrt(np.clip(a, 0, 1))))

    def _reachable(self, cell: str, away: Metres) -> bool:
        """A phone cannot be far outside its cell. If its cell is not on the map, it has to be
        near one that is, or the map says nothing about the roads there."""
        near = away[: len(self._cells)] <= self._reach  # the cells come first
        on = self._index.get(cell)
        return bool(near.any() if on is None else near[on])

    def _from(self, lat: float, lon: float, near: str) -> Help:
        minutes, site = self._time[near]
        if minutes is not None:
            minutes += self._net.last_leg(near, lat, lon)
        return Help(minutes, site, "the phone's position")
