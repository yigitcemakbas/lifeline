"""Simulation engine: clock, scenario events, the admission gateway, decisions, re-evaluation.

The clock advances in one-minute ticks. Each tick:

1. releases the scenario events due (telemetry changes the network; sessions are intercepted
   and held at the gateway, but only if some working network can carry them: nobody is heard
   from an area without a path);
2. carries questions into areas without service and collects the answers (`outreach.py`);
3. runs the AI stages on whatever is pending: transcription, interpretation, synthesis;
4. ranks every open session with the priority policy;
5. lets the gateway admit held sessions, or call people back, in that order as capacity
   allows;
6. re-plans interventions: paths for questions, drone flights over silent areas, and call
   capacity for sessions, silent facilities and silent areas the network cannot serve.

Interventions are approved by an operator (`approve` / `reject`) or, with `auto_approve`, by
the engine in plan order. With `compare`, baseline gateways (first come first served, and no
gateway at all) see the same traffic and the same interventions, except that mobile base
stations do not follow answers nobody would have had: in the baselines they stay on their
first assignment.

No Streamlit imports: the whole pipeline is unit-testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lifeline.ai.correlator import resolve_zone
from lifeline.ai.intelligence import IntelligenceEngine
from lifeline.ai.interpreter import Interpreter
from lifeline.ai.transcriber import Transcriber
from lifeline.ingestion.registry import ingest
from lifeline.models import (
    Actor,
    Asset,
    AssetKind,
    AssetStatus,
    CommNeed,
    Communication,
    EvidenceRef,
    Intervention,
    NetworkFamily,
    NetworkSnapshot,
    PlanItem,
    Precondition,
    PrioritizedNeed,
    Recommendation,
    Scenario,
    Service,
    SessionKind,
    SessionSpec,
    SourceRole,
    TelemetryEvent,
    TimelineEntry,
    TimelineKind,
    TriageFloor,
    Zone,
)
from lifeline.optimization.admission import AdmissionController, AdmissionEvent
from lifeline.optimization.allocator import recommend
from lifeline.optimization.flow import session_demand, with_allocation
from lifeline.optimization.interventions import apply, generate, generate_reach
from lifeline.optimization.network import analyse, covers, need_served, power_problem
from lifeline.optimization.outreach import (
    Outreach,
    ReachPath,
    dark_zones,
    reach_paths,
)
from lifeline.optimization.prioritizer import prioritize
from lifeline.optimization.sweep import BATTERY_SWAP_MIN, LAUNCH_MIN, Sweep, plan_sweep

TICK_MIN = 1.0
TAIL_MIN = 30.0  # keep the clock running this long after the last scenario event
BASELINE_SEEDS = 8
LATE_REPLY_SHARE = 0.1  # people asked by text who may still answer: worth another flight


@dataclass
class Pending:
    intervention: Intervention
    approved_t: float
    activate_t: float


@dataclass
class Flight:
    sweep: Sweep
    launched_t: float

    @property
    def back_t(self) -> float:
        return self.launched_t + self.sweep.back


@dataclass
class Engine:
    scenario: Scenario
    interpreter: Interpreter
    transcriber: Transcriber
    auto_approve: bool = False  # approve the recommended plan automatically, in plan order
    live: bool = False  # live AI: defer AI requests while their model has no rate-limit budget
    compare: bool = False  # run baseline gateways alongside on the same traffic
    baseline_seeds: int = BASELINE_SEEDS
    t: float = 0.0
    started: bool = False
    assets: list[Asset] = field(default_factory=list)
    comms: dict[str, Communication] = field(default_factory=dict)
    specs: dict[str, SessionSpec] = field(default_factory=dict)
    telemetry: list[TelemetryEvent] = field(default_factory=list)
    timeline: list[TimelineEntry] = field(default_factory=list)
    pending: list[Pending] = field(default_factory=list)
    applied: list[Intervention] = field(default_factory=list)
    rejected_ids: set[str] = field(default_factory=set)
    last_event_ids: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.assets = [a.model_copy(deep=True) for a in self.scenario.assets]
        self.intel = IntelligenceEngine(
            self.scenario, self.interpreter, self.transcriber, defer=self.live
        )
        self.gateway = AdmissionController("lifeline")
        self.baselines: list[AdmissionController] = []
        if self.compare:
            self.baselines = [AdmissionController("arrival")] + [
                AdmissionController("uncontrolled", seed=i) for i in range(self.baseline_seeds)
            ]
        self.last_admissions: list[AdmissionEvent] = []
        # the network as it would be without anyone's answers: what the baselines run on
        self.control_assets = [a.model_copy(deep=True) for a in self.assets]
        self._control_pending: list[Pending] = []
        self._tier_view: dict[str, int] = {}
        self._ranked: list[PrioritizedNeed] = []
        # every session as it really happened, heard or not: what the baselines see
        self.actual: dict[str, SessionSpec] = {}
        self.outreach = Outreach(self.zones)
        self.paths: list[ReachPath] = []
        self.flights: list[Flight] = []
        self._drone_ready: dict[str, float] = {}
        self._sweep_plans: dict[str, Sweep] = {}
        self._flight_no = 0
        self.ever_dark: set[str] = set()
        self._lines: list[tuple[Communication, str]] = []  # facility, rescue and mesh lines
        for ev in self.scenario.events:
            item = ingest(ev)
            if not isinstance(item, Communication):
                continue
            zone = resolve_zone(item.model_copy(update={"text": ""}), self.scenario) or ""
            if item.kind == SessionKind.CALLBACK:
                self.outreach.register(item, zone, item.t)
            elif item.family == NetworkFamily.MESH or item.source_role in (
                SourceRole.FACILITY,
                SourceRole.RESPONDER,
            ):
                self._lines.append((item, zone))
        self.log(0, "system", f"Scenario loaded: {self.scenario.meta.name}.")
        self.recompute()

    # ------------------------------------------------------------------ state

    @property
    def last_event_t(self) -> float:
        return max((e.t for e in self.scenario.events), default=0.0)

    @property
    def end_t(self) -> float:
        """The run lasts until `TAIL_MIN` after the last event, and at least until every
        approved intervention has taken effect."""
        arrivals = [p.activate_t + TICK_MIN for p in self.pending]
        return max([self.last_event_t + TAIL_MIN, *arrivals])

    @property
    def events_done(self) -> bool:
        return self.started and self.t >= self.last_event_t

    @property
    def finished(self) -> bool:
        if not self.events_done:
            return False
        idle = not self.gateway.held() and not self.pending and not self.intel.status.backlog
        idle = idle and not any(d.t_need <= self.t for d in self.outreach.silent())
        return idle or self.t >= self.end_t

    @property
    def zones(self) -> list[Zone]:
        return self.scenario.zones

    @property
    def dpp(self) -> float:
        return self.scenario.dynamics.demand_per_person

    @property
    def tiers(self) -> dict[str, int]:
        """Latest tier of every session ranked so far (completed sessions keep their last)."""
        return dict(self._tier_view)

    @property
    def connected_ids(self) -> set[str]:
        return {s for s, st in self.gateway.states.items() if st.state == "connected"}

    @property
    def open_ids(self) -> list[str]:
        return [s for s, st in self.gateway.states.items() if st.state != "completed"] + [
            s for s in self.specs if s not in self.gateway.states
        ]

    def log(
        self,
        t: float,
        kind: TimelineKind,
        text: str,
        refs: list[str] | None = None,
        detail: str = "",
        actor: Actor = "",
    ) -> None:
        self.timeline.append(
            TimelineEntry(t=t, kind=kind, text=text, refs=refs or [], detail=detail, actor=actor)
        )

    # ------------------------------------------------------------------ stepping

    def step(self) -> None:
        """Advance one tick."""
        prev = self.t if self.started else float("-inf")
        target = self.t + TICK_MIN if self.started else 0.0
        self.started = True
        self._advance_clock(target)
        items = [ingest(e) for e in self.scenario.events if prev < e.t <= target]
        self.last_event_ids = []
        new_telemetry: list[str] = []
        for item in items:
            if isinstance(item, TelemetryEvent):
                self.telemetry.append(item)
                self._apply_telemetry(item)
                new_telemetry.append(item.id)
                self.last_event_ids.append(item.id)
                self.log(target, "telemetry", item.note or f"{item.asset_id}: {item.changes}")
        snap = analyse(self.assets, self.zones, self.dpp)
        self.ever_dark |= dark_zones(snap)
        for item in items:
            if isinstance(item, Communication):
                self._attempt(item, snap)
        self._reach(target, target - prev if prev >= 0 else 0.0, snap)
        self.intel.transcribe(target, self.comms)
        self.intel.interpret(target, self.comms)
        for ch in self.intel.synthesize(target, self.comms, self.telemetry, new_telemetry):
            self.log(target, "intelligence", ch.summary, ch.caused_by)
        self._rank()
        self._admit()
        self._plan()
        self.run_auto_approval()

    def run_all(self) -> None:
        while not self.finished:
            self.step()

    @staticmethod
    def _spec(c: Communication, zone_id: str | None) -> SessionSpec:
        return SessionSpec(
            id=c.id,
            t_arrival=c.t,
            family=c.family,
            service=c.service,
            zone_id=zone_id,
            demand=session_demand(c.service, facility=c.source_role == SourceRole.FACILITY),
            duration_min=c.duration_min,
            t_need=c.t_need,
        )

    def _attempt(self, comm: Communication, snap: NetworkSnapshot) -> None:
        """Someone needs the network now. Lifeline only learns of it if a path exists."""
        zone = resolve_zone(comm.model_copy(update={"text": ""}), self.scenario) or ""
        safe = comm.contact and comm.contact.popup and comm.contact.popup.choice == 4
        if not safe:
            self.actual[comm.id] = self._spec(comm, zone)
        if comm.kind == SessionKind.CALLBACK:
            return  # registered from the start: the line is known, the need is not
        zs = snap.zones[zone]
        reachable = {
            NetworkFamily.CELLULAR: zs.capacity,
            NetworkFamily.TETRA: zs.channels["tetra"],
            NetworkFamily.MESH: zs.channels["mesh"],
            NetworkFamily.SATELLITE: 1.0,
        }[comm.family]
        if reachable > 0:
            self._intercept(comm)
        else:
            self.outreach.register(comm, zone, comm.t)

    def _reach(self, t: float, dt: float, snap: NetworkSnapshot) -> None:
        """Carry questions into areas without service; open a session for everyone heard."""
        self.paths = reach_paths(self.assets, self.zones, snap, self.drones_over())
        if not self.outreach.devices and not self.ever_dark:
            return
        for ev in self.outreach.tick(t, dt, self.paths, snap):
            d = self.outreach.devices[ev.device_id]
            via = f" via {ev.via}" if ev.via else ""
            if ev.kind in ("popup", "text"):
                what = "Pop-up shown to" if ev.kind == "popup" else "Text sent to"
                self.log(t, "outreach", f"{what} {ev.device_id}{via}", [ev.device_id])
            elif ev.kind == "safe":
                self.log(t, "outreach", f"{ev.device_id} answered: safe", [ev.device_id])
            else:
                comm = d.comm.model_copy(update={"t": t, "t_need": d.t_need})
                if ev.device_id in self.specs:  # seen calling before; the words arrive now
                    old = self.comms[ev.device_id]
                    self.comms[ev.device_id] = self.intel.intercept(
                        comm.model_copy(update={"t": old.t})
                    )
                    self.last_event_ids.append(ev.device_id)
                else:
                    self._intercept(comm)

    def drones_over(self) -> dict[str, str]:
        """Drone id -> zone it is hovering over now."""
        out = {}
        for f in self.flights:
            zone = f.sweep.zone_at(self.t - f.launched_t)
            if zone:
                out[f.sweep.drone_id] = zone
        return out

    def _intercept(self, comm: Communication) -> None:
        c = self.intel.intercept(comm)
        self.comms[c.id] = c
        self.specs[c.id] = self._spec(c, self.intel.comm_zone.get(c.id))
        self.last_event_ids.append(c.id)
        self.log(
            c.t,
            "comm",
            f"Intercepted {c.channel.value.replace('_', ' ')} {c.kind.value} from "
            f"{c.source_role.value}",
            [c.id],
        )

    def _advance_clock(self, target: float) -> None:
        dt = max(0.0, target - self.t)
        rate = self.scenario.dynamics.battery_drain_pct_per_min
        if rate and dt:
            for a in self.control_assets:
                if a.power == "battery" and a.battery_pct:
                    a.battery_pct = max(0.0, a.battery_pct - rate * dt)
            for a in self.assets:
                if a.power == "battery" and a.battery_pct is not None and a.battery_pct > 0:
                    a.battery_pct = max(0.0, a.battery_pct - rate * dt)
                    if a.battery_pct == 0:
                        self.log(target, "telemetry", f"{a.name}: battery depleted, site off air")
        self.t = target
        for p in sorted(self.pending, key=lambda p: p.activate_t):
            if p.activate_t <= self.t:
                self._activate(p)
        for p in [p for p in self._control_pending if p.activate_t <= self.t]:
            self.control_assets = apply(p.intervention, self.control_assets, self.zones)
            self._control_pending.remove(p)

    def _apply_telemetry(self, ev: TelemetryEvent) -> None:
        for assets in (self.assets, self.control_assets):
            self._change(next(x for x in assets if x.id == ev.asset_id), ev.changes)

    @staticmethod
    def _change(a: Asset, changes: dict[str, object]) -> None:
        for k, v in changes.items():
            if k == "status":
                a.status = AssetStatus(str(v))
            elif k in ("battery_pct", "capacity", "load", "bandwidth") and isinstance(
                v, int | float
            ):
                setattr(a, k, float(v))
            elif k == "power" and v in ("grid", "battery", "none"):
                a.power = v

    # ------------------------------------------------------------------ sessions -> needs

    def need_for(self, sid: str) -> CommNeed:
        """What one session needs, from its interpretation (or its pre-triage until then)."""
        c, sp = self.comms[sid], self.specs[sid]
        it = self.intel.interpretations.get(sid)
        linked = [i for i in self.intel.picture.incidents if sid in i.comm_ids]
        incidents = [i.id for i in linked]
        incident_zone = next((i.zone_id for i in linked if i.zone_id), None)
        low_asr = c.transcript is not None and c.transcript.low_confidence
        if it is None:
            category = (
                "life_safety"
                if c.triage_floor == TriageFloor.LIFE_SAFETY
                else "critical_facility"
                if c.source_role == SourceRole.FACILITY
                else "population"
            )
            evidence = [EvidenceRef(source_id=sid, quote=c.text[:160])] if c.text else []
            return CommNeed(
                id=sid,
                who=f"{c.source_role.value} via {c.channel.value.replace('_', ' ')}",
                zone_id=sp.zone_id,
                purpose="awaiting transcription"
                if c.awaiting_transcript
                else "asked what is wrong; no answer yet"
                if c.awaiting_answer
                else "awaiting analysis",
                service=c.service,
                family=c.family,
                category=category,  # type: ignore[arg-type]
                analysed=False,
                incident_ids=incidents,
                evidence=evidence,
                verification_needed=low_asr,
                first_seen_t=c.t,
                demand=sp.demand,
            )
        return CommNeed(
            id=sid,
            who=it.who or f"{c.source_role.value} via {c.channel.value.replace('_', ' ')}",
            zone_id=sp.zone_id,
            location_zone_id=incident_zone or it.zone_id,
            purpose=it.purpose or it.summary,
            service=c.service,
            family=c.family,
            category=it.category,
            incident_ids=incidents,
            people_min=it.people_min,
            people_max=it.people_max,
            life_threat=it.life_threat,
            evidence=[r for f in it.facts for r in f.evidence],
            confidence=it.confidence,
            verification_needed=low_asr or it.confidence < 0.4,
            first_seen_t=c.t,
            demand=sp.demand,
        )

    def needs(self) -> list[CommNeed]:
        return [self.need_for(s) for s in self.open_ids]

    def silent_needs(self) -> list[CommNeed]:
        """What the operator knows about those it cannot hear: which facility and rescue lines
        dropped off, and how many people live where nothing works. Planning uses these; they
        hold no place in the queue."""
        snap = analyse(self.assets, self.zones, self.dpp)
        names = {z.id: z.name for z in self.zones}
        out = []
        for comm, zone in self._lines:
            if comm.id in self.specs or not zone:
                continue
            zs = snap.zones[zone]
            alive = (
                zs.capacity
                if comm.family == NetworkFamily.CELLULAR
                else zs.channels.get(comm.family.value, 1.0)
            )
            if alive > 0:
                continue
            category = {
                SourceRole.FACILITY: "critical_facility",
                SourceRole.RESPONDER: "emergency_operation",
            }.get(comm.source_role, "population")
            out.append(
                CommNeed(
                    id=f"line:{comm.id}",
                    who=f"silent {comm.source_role.value} line in {names[zone]}",
                    zone_id=zone,
                    purpose="line dropped off; no contact",
                    service=comm.service,
                    family=comm.family,
                    category=category,  # type: ignore[arg-type]
                    demand=session_demand(
                        comm.service, facility=comm.source_role == SourceRole.FACILITY
                    ),
                )
            )
        for z in self.zones:
            if z.id in dark_zones(snap) and z.population > 0:
                out.append(
                    CommNeed(
                        id=f"area:{z.id}",
                        who=f"about {z.population:,} people without service in {z.name}",
                        zone_id=z.id,
                        purpose="area without service",
                        service=Service.VOICE,
                        category="population",
                        people_max=z.population,
                    )
                )
        return out

    def _prioritize(
        self,
        needs: list[CommNeed],
        snap: NetworkSnapshot,
        planned: dict[str, list[str]] | None = None,
    ) -> list[PrioritizedNeed]:
        return prioritize(
            needs,
            snap,
            self.comms,
            planned,
            self.zones,
            self.scenario.sites,
            self.intel.interpretations,
            self.intel.picture.incidents,
            self.connected_ids,
        )

    # ------------------------------------------------------------------ rank, admit, plan

    def _rank(self) -> None:
        self.snapshot: NetworkSnapshot = analyse(self.assets, self.zones, self.dpp)
        self._ranked = self._prioritize([*self.needs(), *self.silent_needs()], self.snapshot)

    def _admit(self) -> None:
        ranked = [p.need.id for p in self._ranked]
        tiers = {p.need.id: p.tier for p in self._ranked}
        specs = list(self.specs.values())
        args = (ranked, tiers, self.assets, self.zones, self.snapshot, self.dpp)
        self.last_admissions = self.gateway.tick(self.t, specs, *args)
        control = (
            ranked,
            tiers,
            self.control_assets,
            self.zones,
            self.control_snapshot(),
            self.dpp,
        )
        for b in self.baselines:
            b.tick(self.t, list(self.actual.values()), *control)
        for ev in self.last_admissions:
            if ev.kind == "connected":
                device = self.outreach.devices.get(ev.session_id)
                if device and device.status in ("popup", "text"):
                    device.status, device.heard_t = "heard", self.t  # talking now: stop asking
                self.log(
                    self.t,
                    "admission",
                    f"{ev.session_id} connected via {ev.via or 'satellite messaging'}",
                    [ev.session_id],
                    detail=f"waited {ev.wait:.0f} min",
                )
            elif ev.kind == "dropped":
                self.log(
                    self.t,
                    "admission",
                    f"{ev.session_id} dropped: {ev.via or 'network'} can no longer carry it; "
                    "held again",
                    [ev.session_id],
                )

    def control_snapshot(self) -> NetworkSnapshot:
        return analyse(self.control_assets, self.zones, self.dpp)

    def _queue_order(self, needs: list[CommNeed]) -> list[CommNeed]:
        """Connected sessions first (they keep their capacity), then held ones in rank order."""
        rank = {p.need.id: i for i, p in enumerate(self._ranked)}
        st = self.gateway.states
        return sorted(
            needs,
            key=lambda n: (
                0 if n.id in st and st[n.id].state == "connected" else 1,
                st[n.id].connected_t or 0.0 if n.id in st else 0.0,
                rank.get(n.id, len(rank)),
            ),
        )

    def projected(self, skip: Pending | None = None) -> list[Asset]:
        a = self.assets
        for p in self.pending:
            if p is skip:
                continue
            a = apply(p.intervention, a, self.zones)
        return a

    def _plan(self) -> None:
        needs = self._queue_order([*self.needs(), *self.silent_needs()])
        turn = self._redirectable()
        pa = self.projected(skip=turn)
        snap = analyse(self.assets, self.zones, self.dpp)
        self.snapshot = with_allocation(snap, self.assets, self.zones, needs)
        proj_snap = with_allocation(analyse(pa, self.zones, self.dpp), pa, self.zones, needs)
        planned: dict[str, list[str]] = {}
        for n in needs:
            if not need_served(n, self.snapshot) and need_served(n, proj_snap):
                planned[n.id] = [p.intervention.label for p in self.pending]
        everything = self._prioritize(needs, self.snapshot, planned)
        self.priorities: list[PrioritizedNeed] = [p for p in everything if p.need.id in self.specs]
        proj_priorities = self._prioritize(needs, proj_snap)
        candidates = generate(
            self.zones,
            pa,
            proj_snap,
            needs,
            self._movable(),
            {turn.intervention.asset_ids[0]: self.t - turn.approved_t} if turn else None,
        )
        committed = {r for p in self.pending if p is not turn for r in p.intervention.scarce}
        candidates = [c for c in candidates if not set(c.scarce) & committed]
        self.recommendation: Recommendation = recommend(
            candidates, pa, self.zones, proj_priorities, self.dpp, self.rejected_ids
        )
        if turn:  # carrying on as before is not a new decision
            same = turn.intervention.target_zone
            unit = turn.intervention.asset_ids[0]
            self.recommendation.plan = [
                i
                for i in self.recommendation.plan
                if not (unit in i.intervention.asset_ids and i.intervention.target_zone == same)
            ]
        self.recommendation.plan[:0] = self._reach_plan(pa, proj_snap)
        for p in self.priorities:
            old = self._tier_view.get(p.need.id)
            if old != p.tier:
                verb = "ranked" if old is None else f"re-tiered T{old} →"
                self.log(
                    self.t,
                    "priority",
                    f"{p.need.id} {verb} T{p.tier}: {p.need.who}: {p.tier_rule}",
                    [p.need.id],
                )
                self._tier_view[p.need.id] = p.tier

    def _movable(self) -> dict[str, set[str]]:
        """Deployed mobile base stations with no urgent work left where they stand -> the areas
        where urgent people have no service."""
        st = self.gateway.states
        urgent = [
            self.specs[p.need.id].zone_id
            for p in self._ranked
            if p.tier <= 2 and p.need.id in st and st[p.need.id].state == "held"
        ]
        if not urgent:
            return {}
        targets = {z for z in urgent if z}
        busy = {self.specs[s].zone_id for s in self.connected_ids} | set(urgent)
        return {
            a.id: targets
            for a in self.assets
            if a.kind == AssetKind.MOBILE_BS
            and a.status == AssetStatus.UP
            and not any(z.id in busy for z in self.zones if covers(a, z))
        }

    def _redirectable(self) -> Pending | None:
        """A mobile base station on the road to an area with no known life at risk, while
        people elsewhere have since answered that theirs is."""
        st = self.gateway.states
        planned = with_allocation(
            analyse(self.projected(), self.zones, self.dpp),
            self.projected(),
            self.zones,
            self._queue_order(self.needs()),
        )
        t1 = [
            p.need
            for p in self._ranked
            if p.tier == 1 and p.need.id in st and st[p.need.id].state == "held"
        ]
        if all(need_served(n, planned) for n in t1):
            return None
        return next(
            (
                p
                for p in self.pending
                if p.intervention.kind == "deploy_mobile_bs"
                and p.activate_t - self.t > 5
                and not any(n.zone_id == p.intervention.target_zone for n in t1)
            ),
            None,
        )

    def _reach_plan(self, assets: list[Asset], snap: NetworkSnapshot) -> list[PlanItem]:
        """Paths for questions into areas that will still be without service."""
        dark = dark_zones(snap)
        names = {z.id: z.name for z in self.zones}
        items = [
            PlanItem(intervention=iv, needs_served=[], rationale="Lets silent people be asked")
            for iv in generate_reach(self.zones, assets, snap, dark)
            if iv.id not in self.rejected_ids
        ]
        aloft = {f.sweep.drone_id for f in self.flights if self.t < f.back_t}
        busy = aloft | {a for p in self.pending for a in p.intervention.asset_ids}
        waiting = {
            zid: cov.people * (1 - cov.strong) + LATE_REPLY_SHARE * cov.people * cov.strong
            for zid, cov in self.outreach.coverage.items()
            if zid in dark
        }
        for d in assets:
            if d.kind != AssetKind.DRONE_CELL or d.id in busy or power_problem(d):
                continue
            if self._drone_ready.get(d.id, 0.0) > self.t:
                continue
            iv_id = f"SWEEP-{d.id}-{self._flight_no}"
            sweep = None if iv_id in self.rejected_ids else plan_sweep(d, self.zones, waiting)
            if sweep is None:
                continue
            self._sweep_plans[iv_id] = sweep
            route = " → ".join(names[s.zone_id] for s in sweep.stops)
            later = ", ".join(names[z] for z in sweep.skipped)
            items.append(
                PlanItem(
                    intervention=Intervention(
                        id=iv_id,
                        kind="drone_sweep",
                        label=f"Fly {d.name} over the silent areas",
                        target_zone=sweep.stops[0].zone_id,
                        asset_ids=[d.id],
                        services=[Service.TEXT],
                        eta_min=LAUNCH_MIN,
                        preconditions=[
                            Precondition(
                                name="battery",
                                ok=True,
                                detail=f"{sweep.back:.0f} of {d.endurance_min:.0f} min",
                            )
                        ],
                        effect=f"Route: {route}" + (f"; next flight: {later}" if later else ""),
                    ),
                    needs_served=[],
                    rationale="Route with the fewest person-minutes of silence",
                )
            )
        return items

    def recompute(self) -> None:
        """Re-rank and re-plan without advancing the clock (after a decision)."""
        self._rank()
        self._plan()

    # ------------------------------------------------------------------ decisions

    def run_auto_approval(self) -> None:
        """Approve the recommended plan in order, logging the sessions each item carries."""
        if not self.auto_approve:
            return
        tiers = {p.need.id: p for p in self.priorities}
        for _ in range(20):
            plan = [
                i for i in self.recommendation.plan if i.intervention.id not in self.rejected_ids
            ]
            if not plan:
                return
            item = plan[0]
            served = [tiers[n] for n in item.needs_served if n in tiers]
            why = "; ".join(f"{p.need.who} ({p.tier_rule})" for p in served[:3]) or item.rationale
            before = len(self.applied) + len(self.pending)
            self.approve(item.intervention.id, reason=why, actor="lifeline")
            if len(self.applied) + len(self.pending) == before:
                return

    def approve(self, iv_id: str, reason: str = "", actor: Actor = "operator") -> None:
        iv = next(
            (i.intervention for i in self.recommendation.plan if i.intervention.id == iv_id), None
        )
        if iv is None:
            iv = next(
                (
                    r.intervention
                    for r in self.recommendation.rejected
                    if r.intervention.id == iv_id and r.intervention.feasible
                ),
                None,
            )
        if iv is None:
            return
        self.log(
            self.t,
            "decision",
            iv.label,
            [iv.id],
            detail=reason or f"approved by operator, ETA {iv.eta_min:.0f} min",
            actor=actor,
        )
        p = Pending(iv, self.t, self.t + iv.eta_min)
        if iv.kind == "deploy_mobile_bs":
            self._control_pending += [
                x
                for x in self.pending
                if x.intervention.asset_ids == iv.asset_ids and not x.intervention.follows_answers
            ]
            self.pending = [  # a redirected unit no longer goes where it was going
                x for x in self.pending if x.intervention.asset_ids != iv.asset_ids
            ]
            unit = next(a for a in self.assets if a.id == iv.asset_ids[0])
            unit.status = AssetStatus.STANDBY  # a unit that moves on is off air while driving
        if iv.kind == "drone_sweep":
            self._flight_no += 1
        if iv.eta_min <= 5 and iv.kind != "drone_sweep":
            self._activate(p)
        else:
            self.pending.append(p)
        self.recompute()

    def reject(self, iv_id: str) -> None:
        self.rejected_ids.add(iv_id)
        label = next(
            (i.intervention.label for i in self.recommendation.plan if i.intervention.id == iv_id),
            iv_id,
        )
        self.log(self.t, "decision", f"Rejected: {label}", [iv_id], actor="operator")
        self.recompute()

    def _activate(self, p: Pending) -> None:
        if p.intervention.kind == "drone_sweep":
            sweep = self._sweep_plans[p.intervention.id]
            flight = Flight(sweep, p.activate_t)
            self.flights.append(flight)
            self._drone_ready[sweep.drone_id] = flight.back_t + BATTERY_SWAP_MIN
            self.pending.remove(p)
            self.applied.append(p.intervention)
            self.log(
                self.t,
                "outcome",
                p.intervention.label,
                [p.intervention.id],
                detail=f"{p.intervention.effect}; back in {sweep.back:.0f} min",
            )
            return
        needs = self._queue_order(self.needs())

        def routable(assets: list[Asset]) -> tuple[NetworkSnapshot, set[str]]:
            snap = analyse(assets, self.zones, self.dpp)
            snap = with_allocation(snap, assets, self.zones, needs)
            return snap, {n.id for n in needs if need_served(n, snap)}

        before, ok_before = routable(self.assets)
        self.assets = apply(p.intervention, self.assets, self.zones)
        if not p.intervention.follows_answers:
            self.control_assets = apply(p.intervention, self.control_assets, self.zones)
        after, ok_after = routable(self.assets)
        if p in self.pending:
            self.pending.remove(p)
        self.applied.append(p.intervention)
        z = p.intervention.target_zone
        zname = next((x.name for x in self.zones if x.id == z), z)
        delta = ""
        if z in before.zones:
            delta = f"{zname}: {before.zones[z].state.value} → {after.zones[z].state.value}"
        newly = sorted(s for s in ok_after - ok_before if s in self.specs)
        if p.intervention.kind in ("open_satellite_text", "extend_text_range"):
            delta = p.intervention.effect
        self.log(
            self.t,
            "outcome",
            p.intervention.label,
            [p.intervention.id, *newly],
            detail=delta + (f"; sessions now routable: {', '.join(newly)}" if newly else ""),
        )
