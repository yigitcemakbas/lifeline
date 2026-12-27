"""Deterministic road routing between zones.

Scenarios describe zones, not streets, so the road network is derived from geometry:
the union of the Euclidean minimum spanning tree (guarantees one connected network) and each
zone's K nearest neighbours (adds the redundant routes real road grids have). Edge length is the
great-circle distance times a road detour factor. An edge takes the worse road condition of its
two zones: a blocked zone has no usable roads in or out, a limited one slows every road touching
it.

Travel times come from Dijkstra's algorithm with per-source start offsets, which lets one
multi-source run answer "how long from the nearest hospital, clinic or rescue base" for every
zone at once. Unreachable means no path in the graph after blocked roads are removed.
"""

from __future__ import annotations

import heapq
import itertools
from dataclasses import dataclass, field

import numpy as np

from lifeline.models import RoadAccess, Site, Zone
from lifeline.optimization.network import distance_m

DETOUR = 1.3  # road distance / straight-line distance
K_NEAREST = 3
SPEED_KMH = {RoadAccess.OPEN: 40.0, RoadAccess.LIMITED: 15.0, RoadAccess.BLOCKED: 4.0}
_RANK = {RoadAccess.OPEN: 0, RoadAccess.LIMITED: 1, RoadAccess.BLOCKED: 2}
HELP_SITE_KINDS = frozenset(
    {"hospital", "clinic", "health_centre", "emergency_base", "ambulance_station", "fire_station"}
)


def _minutes(metres: float, access: RoadAccess) -> float:
    return metres * DETOUR / 1000 / SPEED_KMH[access] * 60


def _worse(a: RoadAccess, b: RoadAccess) -> RoadAccess:
    return a if _RANK[a] >= _RANK[b] else b


@dataclass(frozen=True)
class Road:
    a: str
    b: str
    metres: float
    access: RoadAccess

    @property
    def minutes(self) -> float:
        return _minutes(self.metres, self.access)


@dataclass(frozen=True)
class Route:
    minutes: float
    path: tuple[str, ...]  # zone ids, origin first
    origin: str  # label of where the route starts (site or asset name)
    limited_legs: int

    def describe(self, names: dict[str, str]) -> str:
        via = [names.get(z, z) for z in self.path[1:-1]]
        txt = f"{self.minutes:.0f} min from {self.origin}"
        if via:
            txt += " via " + ", ".join(via)
        if self.limited_legs:
            txt += f" ({self.limited_legs} damaged road{'s' if self.limited_legs > 1 else ''})"
        return txt


@dataclass
class RoadNetwork:
    zones: dict[str, Zone]
    roads: list[Road] = field(default_factory=list)
    adj: dict[str, list[Road]] = field(default_factory=dict)

    @classmethod
    def build(cls, zones: list[Zone]) -> RoadNetwork:
        zmap = {z.id: z for z in zones}
        ids = sorted(zmap)
        dist = _distances([zmap[i] for i in ids])
        pairs = {(ids[a], ids[b]) for a, b in _mst(dist) | _knn(dist, K_NEAREST)}
        net = cls(zones=zmap)
        for a, b in sorted(pairs):
            access = _worse(zmap[a].road_access, zmap[b].road_access)
            metres = distance_m(zmap[a].lat, zmap[a].lon, zmap[b].lat, zmap[b].lon)
            net.roads.append(Road(a, b, metres, access))
        for r in net.roads:
            if r.access == RoadAccess.BLOCKED:
                continue
            net.adj.setdefault(r.a, []).append(r)
            net.adj.setdefault(r.b, []).append(Road(r.b, r.a, r.metres, r.access))
        return net

    def nearest_zone(self, lat: float, lon: float) -> Zone:
        return min(self.zones.values(), key=lambda z: (distance_m(lat, lon, z.lat, z.lon), z.id))

    def last_leg(self, zone_id: str, lat: float, lon: float) -> float:
        """Minutes between a point and the middle of its zone."""
        z = self.zones[zone_id]
        return _minutes(distance_m(lat, lon, z.lat, z.lon), z.road_access)

    def dijkstra(
        self, sources: dict[str, tuple[float, str]]
    ) -> tuple[dict[str, float], dict[str, str], dict[str, str]]:
        """Multi-source Dijkstra. sources: zone id -> (start offset minutes, origin label).

        Returns distance (minutes), predecessor and origin label per reached zone.
        """
        dist: dict[str, float] = {}
        prev: dict[str, str] = {}
        origin: dict[str, str] = {}
        heap = [(off, zid, label) for zid, (off, label) in sources.items()]
        heapq.heapify(heap)
        best = {zid: off for zid, (off, _) in sources.items()}
        while heap:
            d, u, label = heapq.heappop(heap)
            if u in dist:
                continue
            dist[u], origin[u] = d, label
            for r in self.adj.get(u, []):
                nd = d + r.minutes
                if r.b not in dist and nd < best.get(r.b, float("inf")):
                    best[r.b], prev[r.b] = nd, u
                    heapq.heappush(heap, (nd, r.b, label))
        return dist, prev, origin

    def _path(self, prev: dict[str, str], target: str) -> tuple[str, ...]:
        path = [target]
        while path[-1] in prev:
            path.append(prev[path[-1]])
        return tuple(reversed(path))

    def _limited(self, path: tuple[str, ...]) -> int:
        access = {(r.a, r.b): r.access for r in self.roads}
        access |= {(b, a): v for (a, b), v in access.items()}
        return sum(1 for a, b in itertools.pairwise(path) if access[(a, b)] == RoadAccess.LIMITED)

    def help_routes(self, sites: list[Site]) -> HelpTable:
        """One multi-source Dijkstra from every help site."""
        help_sites = [s for s in sites if s.kind in HELP_SITE_KINDS and s.zone_id in self.zones]
        sources: dict[str, tuple[float, str]] = {}
        for s in help_sites:
            z = self.zones[s.zone_id]
            off = 0.0
            if s.lat is not None and s.lon is not None:
                off = _minutes(distance_m(s.lat, s.lon, z.lat, z.lon), z.road_access)
            if z.id not in sources or off < sources[z.id][0]:
                sources[z.id] = (off, s.name)
        dist, prev, origin = self.dijkstra(sources)
        return HelpTable(self, bool(help_sites), dist, prev, origin)


@dataclass
class HelpTable:
    net: RoadNetwork
    any_sites: bool
    dist: dict[str, float]
    prev: dict[str, str]
    origin: dict[str, str]

    def to(self, zone_id: str, lat: float | None = None, lon: float | None = None) -> Route | None:
        if zone_id not in self.dist:
            return None
        last = 0.0
        if lat is not None and lon is not None:
            last = self.net.last_leg(zone_id, lat, lon)
        path = self.net._path(self.prev, zone_id)  # help site's zone first
        return Route(self.dist[zone_id] + last, path, self.origin[zone_id], self.net._limited(path))


def _distances(zones: list[Zone]) -> np.ndarray:
    """Great-circle distances between all pairs, as angles: only compared with one another."""
    lat, lon = np.radians([z.lat for z in zones]), np.radians([z.lon for z in zones])
    a = np.sin((lat[:, None] - lat) / 2) ** 2
    a += np.cos(lat)[:, None] * np.cos(lat) * np.sin((lon[:, None] - lon) / 2) ** 2
    return np.arcsin(np.sqrt(np.minimum(a, 1.0)))


def _mst(dist: np.ndarray) -> set[tuple[int, int]]:
    """Kruskal's algorithm with union-find on the complete distance graph."""
    n = len(dist)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    out: set[tuple[int, int]] = set()
    rows, cols = np.triu_indices(n, 1)
    for k in np.argsort(dist[rows, cols], kind="stable"):
        if len(out) == n - 1:
            break
        a, b = int(rows[k]), int(cols[k])
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
            out.add((a, b))
    return out


def _knn(dist: np.ndarray, k: int) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for a, row in enumerate(dist):
        near = [int(x) for x in np.argsort(row, kind="stable")[: k + 1] if x != a][:k]
        out |= {(min(a, x), max(a, x)) for x in near}
    return out
