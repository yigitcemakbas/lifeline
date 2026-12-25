"""Outreach: getting one small question into an area that has lost its network, and the answer
back out.

A caller whose base station is down cannot be heard, so there is nothing to rank. A question
and its answer are a few hundred bytes, though, thousands of times smaller than a call, and can
use paths that could never carry calls. Lifeline uses every path there is:

  cell       a working station covering the area: repaired, mobile, satellite-fed or opened to
             roaming by another operator. Reaches every phone, shows the pop-up
  drone      an airborne cell hovering over the area (`sweep.py` plans its route). Reaches
             every phone, shows the pop-up, carries no calls
  edge       a distant station whose signal is too weak for calls but enough for a text.
             Reaches the phones at the edge of the area
  satellite  direct-to-phone satellite text. Reaches phones that support it; text only

Each person is asked with an on-screen pop-up (network-initiated USSD) that needs no app. If it
closes unanswered, or the path cannot show pop-ups, a text follows that can be answered at any
time. Answers become sessions; the AI reads them, the priority policy ranks them, and the
gateway calls people back in that order as soon as any call capacity exists.

What the network knows about someone it cannot hear is only which lines dropped off when the
station died. Facility and rescue lines are asked first; everyone else follows at the rate the
path can carry. Whether a person needs help stays unknown until they answer or a working path
sees them try to call.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Literal

from lifeline.models import (
    Asset,
    AssetKind,
    AssetStatus,
    Communication,
    NetworkFamily,
    NetworkSnapshot,
    SessionKind,
    SourceRole,
    Zone,
)
from lifeline.optimization.network import ACCESS_KINDS, covers

PathKind = Literal["cell", "drone", "edge", "satellite"]
STRONG: frozenset[PathKind] = frozenset({"cell", "drone"})  # reach every phone, show pop-ups

# Planning assumptions: people asked per minute, and the share of phones a weak path reaches.
ASK_RATE: dict[PathKind, float] = {"cell": 600.0, "drone": 400.0, "edge": 60.0, "satellite": 40.0}
PHONE_SHARE: dict[PathKind, float] = {"cell": 1.0, "drone": 1.0, "edge": 0.25, "satellite": 0.2}
PATH_LABEL: dict[PathKind, str] = {
    "cell": "working station",
    "drone": "drone cell",
    "edge": "distant station",
    "satellite": "satellite text",
}
CHOICES = {
    1: "someone's life is in danger",
    2: "someone is injured or ill",
    3: "need help, not urgent",
    4: "safe",
}
QUESTION = "The network is down in your area. Do you need help?"


@dataclass(frozen=True)
class ReachPath:
    asset_id: str
    name: str
    kind: PathKind
    zone_id: str
    rate: float  # people asked per minute in this zone


def dark_zones(snap: NetworkSnapshot) -> set[str]:
    """Zones where no phone can make a call: no usable cellular or satellite access."""
    return {z for z, s in snap.zones.items() if s.capacity <= 0}


def reach_paths(
    assets: list[Asset],
    zones: list[Zone],
    snap: NetworkSnapshot,
    drones: dict[str, str] | None = None,
) -> list[ReachPath]:
    """Every path that can carry a question now. `drones`: drone id -> zone it hovers over."""
    usable = set(snap.usable_assets)
    dark = dark_zones(snap)
    out: list[ReachPath] = []

    def add(a: Asset, kind: PathKind, zone_ids: list[str]) -> None:
        for zid in zone_ids:
            out.append(ReachPath(a.id, a.name, kind, zid, ASK_RATE[kind] / len(zone_ids)))

    for a in assets:
        if a.kind == AssetKind.SAT_DIRECT:
            if a.status == AssetStatus.UP:
                add(a, "satellite", sorted(dark))
        elif a.kind == AssetKind.DRONE_CELL:
            if drones and a.id in drones:
                add(a, "drone", [drones[a.id]])
        elif a.id in usable and (a.kind in ACCESS_KINDS or a.kind == AssetKind.SAT_TERMINAL):
            add(a, "cell", [z.id for z in zones if covers(a, z)])
            add(a, "edge", [z for z in a.text_zones if z in dark])
    return out


def position(device_id: str) -> float:
    """Where a phone falls in the asking order, in [0, 1): arbitrary but reproducible."""
    return int(hashlib.sha256(device_id.encode()).hexdigest()[:8], 16) / 0x100000000


def answer_text(choice: int, words: str) -> str:
    tapped = f"Tapped {choice}: {CHOICES[choice]}."
    return f"{tapped} {words}" if words else tapped


Status = Literal["silent", "popup", "text", "heard", "safe"]


@dataclass
class Device:
    """One phone, radio or line out of reach, and what has happened to it."""

    comm: Communication
    zone_id: str
    t_need: float
    status: Status = "silent"
    asked_t: float | None = None  # first question that reached the phone
    text_t: float | None = None
    heard_t: float | None = None
    seen_calling: bool = False  # a working path saw this phone try to call
    via: str = ""

    @property
    def known_line(self) -> bool:
        """Facility and rescue lines are known to the operator from the subscription."""
        return self.comm.source_role in (SourceRole.FACILITY, SourceRole.RESPONDER)

    @property
    def asks(self) -> bool:
        return self.comm.kind == SessionKind.CALLBACK


@dataclass
class OutreachEvent:
    kind: Literal["popup", "text", "answered", "safe", "heard", "calling"]
    device_id: str
    t: float
    via: str = ""


@dataclass
class ZoneCoverage:
    """How far the asking has got in one zone."""

    people: float
    progress: dict[PathKind, float] = field(default_factory=dict)  # 0..1 of phones it reaches
    last_strong_t: float | None = None

    @property
    def asked(self) -> float:
        """Share of people asked at least once."""
        missed = 1.0
        for kind, p in self.progress.items():
            missed *= 1 - PHONE_SHARE[kind] * p
        return 1 - missed

    @property
    def strong(self) -> float:
        return max((self.progress.get(k, 0.0) for k in STRONG), default=0.0)


class Outreach:
    def __init__(self, zones: list[Zone]) -> None:
        self.zones = {z.id: z for z in zones}
        self.coverage = {z.id: ZoneCoverage(float(z.population)) for z in zones}
        self.devices: dict[str, Device] = {}

    def register(self, comm: Communication, zone_id: str, t_need: float) -> None:
        self.devices[comm.id] = Device(comm, zone_id, t_need)

    # ------------------------------------------------------------------ queries

    def silent(self) -> list[Device]:
        """Devices whose need has not been heard."""
        return [d for d in self.devices.values() if d.status not in ("heard", "safe")]

    def asked_unanswered(self, zone_id: str) -> int:
        return sum(
            d.zone_id == zone_id and d.status in ("popup", "text") for d in self.devices.values()
        )

    # ------------------------------------------------------------------ tick

    def tick(
        self, t: float, dt: float, paths: list[ReachPath], snap: NetworkSnapshot
    ) -> list[OutreachEvent]:
        by_zone: dict[str, list[ReachPath]] = {}
        for p in paths:
            by_zone.setdefault(p.zone_id, []).append(p)
        for zid, ps in by_zone.items():
            cov = self.coverage[zid]
            for kind in {p.kind for p in ps}:
                rate = sum(p.rate for p in ps if p.kind == kind)
                phones = max(1.0, cov.people * PHONE_SHARE[kind])
                cov.progress[kind] = min(1.0, cov.progress.get(kind, 0.0) + rate * dt / phones)
                if kind in STRONG:
                    cov.last_strong_t = t
        events: list[OutreachEvent] = []
        for did in sorted(self.devices):
            d = self.devices[did]
            if d.status in ("heard", "safe"):
                continue
            ps = [p for p in by_zone.get(d.zone_id, []) if self._reaches(d, p)]
            events += self._ask(d, t, ps) if d.asks else self._deliver(d, t, ps, snap)
        return events

    @staticmethod
    def _reaches(d: Device, p: ReachPath) -> bool:
        weak = d.comm.contact.weak_paths if d.comm.contact else []
        return p.kind in STRONG or p.kind in weak

    def _deliver(
        self, d: Device, t: float, paths: list[ReachPath], snap: NetworkSnapshot
    ) -> list[OutreachEvent]:
        """A call, message or transmission nobody could hear goes out once its own network
        exists (a short message also fits through a drone cell)."""
        if d.t_need > t:
            return []
        zs = snap.zones[d.zone_id]
        family = d.comm.family
        if family == NetworkFamily.CELLULAR:
            light = d.comm.kind in (SessionKind.SMS, SessionKind.DATA)
            ok = zs.capacity > 0 or (light and any(p.kind in STRONG for p in paths))
        elif family == NetworkFamily.SATELLITE:
            ok = True
        else:
            ok = zs.channels.get(family.value, 0.0) > 0
        if not ok:
            return []
        d.status, d.heard_t = "heard", t
        d.via = next((p.name for p in paths if p.kind in STRONG), "")
        return [OutreachEvent("heard", d.comm.id, t, d.via)]

    def _ask(self, d: Device, t: float, paths: list[ReachPath]) -> list[OutreachEvent]:
        contact = d.comm.contact
        assert contact is not None
        did = d.comm.id
        if not paths:
            if d.status == "popup":
                d.status = "silent"  # the pop-up never completed: ask again later
            return []
        strong = next((p for p in paths if p.kind in STRONG), None)
        out: list[OutreachEvent] = []
        safe = contact.popup is not None and contact.popup.choice == 4  # not trying to call
        if strong and d.t_need <= t and not d.seen_calling and not safe:
            d.seen_calling = True  # their failed call is visible to a working path
            out.append(OutreachEvent("calling", did, t, strong.name))
        if d.status == "silent":
            cov = self.coverage[d.zone_id].progress
            first = d.known_line or d.seen_calling  # asked ahead of the general order
            best_first = sorted(paths, key=lambda p: (p.kind not in STRONG, p.kind, p.asset_id))
            path = next(
                (p for p in best_first if first or cov.get(p.kind, 0.0) >= position(did)), None
            )
            if path is None:
                return out
            d.asked_t = d.asked_t if d.asked_t is not None else t
            d.via = path.name
            if path.kind in STRONG:
                d.status = "popup"
                out.append(OutreachEvent("popup", did, t, path.name))
            else:
                d.status, d.text_t = "text", t
                out.append(OutreachEvent("text", did, t, path.name))
            return out
        if d.status == "popup":
            if contact.popup is not None and d.t_need <= t:
                return out + self._answer(d, t, "popup", contact.popup.choice, contact.popup.text)
            d.status, d.text_t = "text", t
            out.append(OutreachEvent("text", did, t, d.via))
            return out
        # a text is waiting on the phone: the reply leaves whenever a path is there
        assert d.text_t is not None
        ready = max(d.text_t, d.t_need)
        if contact.reply is not None:
            if t >= ready + contact.reply.delay_min:
                return out + self._answer(d, t, "text", None, contact.reply.text)
        elif contact.popup is not None and t >= ready + 1:  # missed the pop-up, sees the text
            return out + self._answer(d, t, "text", contact.popup.choice, contact.popup.text)
        return out

    def _answer(
        self, d: Device, t: float, by: Literal["popup", "text"], choice: int | None, words: str
    ) -> list[OutreachEvent]:
        text = answer_text(choice, words) if choice else words
        d.comm = d.comm.model_copy(
            update={
                "text": text,
                "claim": choice,
                "answered_by": by,
                "reached_via": d.via,
            }
        )
        d.heard_t = t
        if choice == 4:
            d.status = "safe"
            return [OutreachEvent("safe", d.comm.id, t, d.via)]
        d.status = "heard"
        return [OutreachEvent("answered", d.comm.id, t, d.via)]
