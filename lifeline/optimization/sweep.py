"""Drone sweep planning: in which order should one airborne cell visit the silent areas?

While areas are silent there are no answers to rank, so Lifeline orders the areas instead. The
objective is to minimise person-minutes of silence: every minute, everyone who has not been
asked yet counts once. This is the minimum-latency (travelling repairman) problem with
weights, service times and a battery limit, which may force some areas to wait for the next
flight.

Solved exactly by dynamic programming over (visited set, last area). The silence accrued on a
leg is the leg's duration times the people still waiting, which depends only on the visited
set. Because the battery limit makes the end time matter too, each state keeps the Pareto set
of (time, silence) labels instead of one optimum; dominated labels are pruned.
"""

from __future__ import annotations

from dataclasses import dataclass

from lifeline.models import Asset, Zone
from lifeline.optimization.network import distance_m
from lifeline.optimization.outreach import ASK_RATE

FLIGHT_KMH = 50.0
SETTLE_MIN = 1.0  # climb to hover and start radiating
MIN_DWELL_MIN = 3.0  # long enough for a pop-up, a text and a quick reply
MAX_DWELL_MIN = 12.0
LAUNCH_MIN = 5.0
BATTERY_SWAP_MIN = 10.0
MAX_AREAS = 10  # exact search limit; larger instances keep the areas with the most people


@dataclass(frozen=True)
class Stop:
    zone_id: str
    arrive: float  # minutes after take-off
    leave: float
    people: float


@dataclass(frozen=True)
class Sweep:
    drone_id: str
    stops: tuple[Stop, ...]
    back: float  # minutes after take-off
    skipped: tuple[str, ...]  # left for the next flight
    silence: float  # person-minutes of silence until the drone is back

    def zone_at(self, minutes: float) -> str | None:
        return next((s.zone_id for s in self.stops if s.arrive <= minutes < s.leave), None)


def dwell(people: float) -> float:
    return SETTLE_MIN + min(MAX_DWELL_MIN, max(MIN_DWELL_MIN, people / ASK_RATE["drone"]))


def _fly(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    return distance_m(a_lat, a_lon, b_lat, b_lon) / 1000 / FLIGHT_KMH * 60


def plan_sweep(drone: Asset, zones: list[Zone], waiting: dict[str, float]) -> Sweep | None:
    """Best route for one battery. `waiting`: zone id -> people who still have to be asked."""
    todo = [z for z in zones if waiting.get(z.id, 0) > 0]
    todo = sorted(todo, key=lambda z: (-waiting[z.id], z.id))[:MAX_AREAS]
    if not todo:
        return None
    n = len(todo)
    w = [waiting[z.id] for z in todo]
    stay = [dwell(x) for x in w]
    out = [_fly(drone.lat, drone.lon, z.lat, z.lon) for z in todo]
    leg = [[_fly(a.lat, a.lon, b.lat, b.lon) for b in todo] for a in todo]
    total = sum(w)
    # label: (time when leaving `last`, silence so far, route)
    Label = tuple[float, float, tuple[int, ...]]
    states: dict[tuple[int, int], list[Label]] = {}
    left = [total - sum(w[i] for i in range(n) if m >> i & 1) for m in range(1 << n)]

    def push(key: tuple[int, int], label: Label) -> None:
        labels = states.setdefault(key, [])
        if any(t <= label[0] + 1e-9 and s <= label[1] + 1e-9 for t, s, _ in labels):
            return
        labels[:] = [x for x in labels if not (label[0] <= x[0] and label[1] <= x[1])]
        labels.append(label)

    for i in range(n):
        t = out[i] + stay[i]
        if t + out[i] <= drone.endurance_min:
            push((1 << i, i), (t, total * t, (i,)))
    for mask in range(1, 1 << n):
        for last in range(n):
            for t, s, route in list(states.get((mask, last), [])):
                for j in range(n):
                    if mask >> j & 1:
                        continue
                    t2 = t + leg[last][j] + stay[j]
                    if t2 + out[j] <= drone.endurance_min:
                        push((mask | 1 << j, j), (t2, s + left[mask] * (t2 - t), (*route, j)))
    if not states:
        return None
    # areas left out stay silent at least until the drone is back with a fresh battery
    horizon = drone.endurance_min + BATTERY_SWAP_MIN
    best = min(
        (
            (s + left[mask] * (horizon - t), t + out[last], route)
            for (mask, last), labels in states.items()
            for t, s, route in labels
        ),
        key=lambda x: (round(x[0], 6), x[1], x[2]),
    )
    silence, back, route = best
    stops, clock, prev = [], 0.0, -1
    for i in route:
        arrive = clock + (out[i] if prev < 0 else leg[prev][i]) + SETTLE_MIN
        clock = arrive + stay[i] - SETTLE_MIN
        stops.append(Stop(todo[i].id, arrive, clock, w[i]))
        prev = i
    skipped = tuple(z.id for i, z in enumerate(todo) if i not in route)
    return Sweep(drone.id, tuple(stops), back, skipped, silence)
