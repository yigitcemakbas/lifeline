"""A complete outage: nobody is heard without a path, questions get in, answers get out, and
people are called back in order of urgency."""

from __future__ import annotations

import itertools
import random

import pytest

from lifeline.models import (
    Asset,
    AssetKind,
    CommNeed,
    Communication,
    ConnState,
    Contact,
    NetworkSnapshot,
    PopupAnswer,
    Scenario,
    Service,
    SessionKind,
    SourceRole,
    TextReply,
    Zone,
    ZoneState,
)
from lifeline.optimization.outreach import STRONG, Outreach, PathKind, ReachPath, position
from lifeline.optimization.prioritizer import assign_tier
from lifeline.optimization.sweep import (
    BATTERY_SWAP_MIN,
    _fly,
    dwell,
    plan_sweep,
)
from lifeline.simulation.scenario import SCENARIO_DIR, list_scenarios, load_scenario
from tests.conftest import engine
from tests.fakes import make_comm


@pytest.fixture
def outage() -> Scenario:
    return load_scenario(SCENARIO_DIR / "complete_outage.json")


ZONE = Zone(id="Z", name="Z", lat=53.0, lon=0.0, radius_m=500, population=1000)
DARK = NetworkSnapshot(
    zones={
        "Z": ZoneState(
            zone_id="Z",
            state=ConnState.ISOLATED,
            capacity=0,
            demand=10,
            channels={"cellular": 0, "satellite": 0, "mesh": 0, "tetra": 0},
            causes=[],
        )
    },
    usable_assets=[],
    unusable={},
)


def _path(kind: PathKind, rate: float = 1e6) -> ReachPath:
    return ReachPath(kind, kind, kind, "Z", rate)


def _person(contact: Contact, t_need: float = 0.0) -> tuple[Outreach, Communication]:
    c = make_comm("P", "", kind=SessionKind.CALLBACK).model_copy(update={"contact": contact})
    o = Outreach([ZONE])
    o.register(c, "Z", t_need)
    return o, c


def _run(o: Outreach, paths: dict[int, list[ReachPath]], until: int) -> list[tuple[int, str]]:
    log = []
    for t in range(until + 1):
        log += [(t, e.kind) for e in o.tick(float(t), 1.0, paths.get(t, []), DARK)]
    return log


# ----------------------------------------------------------------------------- the question


def test_popup_answered() -> None:
    o, _ = _person(Contact(popup=PopupAnswer(choice=1, text="dad is not breathing")))
    assert _run(o, dict.fromkeys(range(5), [_path("drone")]), 4) == [
        (0, "calling"),
        (0, "popup"),
        (1, "answered"),
    ]
    c = o.devices["P"].comm
    assert c.claim == 1 and c.answered_by == "popup" and "dad is not breathing" in c.text


def test_unanswered_popup_is_followed_by_a_text() -> None:
    o, _ = _person(Contact(reply=TextReply(text="we smell gas", delay_min=3)))
    log = _run(o, dict.fromkeys(range(9), [_path("drone")]), 8)
    assert log == [(0, "calling"), (0, "popup"), (1, "text"), (4, "answered")]
    assert o.devices["P"].comm.answered_by == "text"


def test_reply_waits_on_the_phone_until_a_path_returns() -> None:
    o, _ = _person(Contact(reply=TextReply(text="help", delay_min=2)))
    log = _run(o, {0: [_path("drone")], 1: [_path("drone")], 9: [_path("drone")]}, 9)
    assert (1, "text") in log and log[-1] == (9, "answered")


def test_weak_paths_send_text_only_and_reach_only_some_phones() -> None:
    reachable, _ = _person(
        Contact(weak_paths=["satellite"], reply=TextReply(text="help", delay_min=1))
    )
    assert _run(reachable, dict.fromkeys(range(4), [_path("satellite")]), 3) == [
        (0, "text"),
        (1, "answered"),
    ]
    unreachable, _ = _person(Contact(reply=TextReply(text="help", delay_min=1)))
    assert _run(unreachable, dict.fromkeys(range(4), [_path("satellite")]), 3) == []


def test_safe_people_are_not_called_back() -> None:
    o, _ = _person(Contact(popup=PopupAnswer(choice=4)))
    assert _run(o, dict.fromkeys(range(3), [_path("drone")]), 2)[-1] == (1, "safe")


def test_people_are_asked_at_the_rate_the_path_can_carry() -> None:
    # 100 of 1,000 people a minute: this phone's turn comes with its place in the order
    o, _ = _person(Contact(), t_need=99.0)
    log = _run(o, dict.fromkeys(range(20), [_path("drone", 100.0)]), 19)
    turn = next(t for t, k in log if k == "popup")
    assert turn == int(-(-position("P") * 1000 // 100)) - 1


# ----------------------------------------------------------------------------- the ranking


def test_silence_never_pushes_anyone_down() -> None:
    need = CommNeed(
        id="P", who="x", purpose="p", service=Service.VOICE, category="population", analysed=False
    )
    asked = make_comm("P", "", kind=SessionKind.CALLBACK)
    tier, rule, _ = assign_tier(need, ConnState.CONGESTED, {"P": asked})
    assert tier == 3 and "has not answered" in rule


def test_tapping_life_in_danger_counts_until_the_words_say_otherwise() -> None:
    comm = make_comm("P", "Tapped 1. my wifi is down", kind=SessionKind.CALLBACK).model_copy(
        update={"claim": 1, "answered_by": "popup"}
    )
    need = CommNeed(id="P", who="x", purpose="p", service=Service.VOICE, category="non_urgent")
    unread = need.model_copy(update={"analysed": False})
    assert assign_tier(unread, ConnState.CONGESTED, {"P": comm})[0] == 1
    tier, _, flags = assign_tier(need, ConnState.CONGESTED, {"P": comm})
    assert tier == 3 and flags
    real = need.model_copy(update={"category": "life_safety"})
    assert assign_tier(real, ConnState.CONGESTED, {"P": comm})[0] == 1


# ----------------------------------------------------------------------------- the drone


def _brute_force(drone: Asset, zones: list[Zone], waiting: dict[str, float]) -> float:
    best = float("inf")
    horizon = drone.endurance_min + BATTERY_SWAP_MIN
    for r in range(1, len(zones) + 1):
        for order in itertools.permutations(zones, r):
            t, left, silence = 0.0, sum(waiting.values()), 0.0
            lat, lon = drone.lat, drone.lon
            for z in order:
                step = _fly(lat, lon, z.lat, z.lon) + dwell(waiting[z.id])
                silence += left * step
                t += step
                left -= waiting[z.id]
                lat, lon = z.lat, z.lon
            if t + _fly(lat, lon, drone.lat, drone.lon) <= drone.endurance_min:
                best = min(best, silence + left * (horizon - t))
    return best


def test_drone_route_is_optimal() -> None:
    rng = random.Random(3)
    for _ in range(25):
        zones = [
            Zone(
                id=f"Z{i}",
                name=f"Z{i}",
                lat=53 + rng.uniform(-0.05, 0.05),
                lon=rng.uniform(-0.08, 0.08),
                radius_m=500,
                population=1,
            )
            for i in range(5)
        ]
        waiting = {z.id: float(rng.randint(100, 6000)) for z in zones}
        drone = Asset(
            id="D",
            name="D",
            kind=AssetKind.DRONE_CELL,
            lat=53.0,
            lon=0.0,
            endurance_min=rng.uniform(30, 70),
        )
        best = _brute_force(drone, zones, waiting)
        plan = plan_sweep(drone, zones, waiting)
        assert (plan is None) == (best == float("inf"))
        if plan:
            assert plan.silence == pytest.approx(best)
            assert plan.back <= drone.endurance_min
            assert {s.zone_id for s in plan.stops} | set(plan.skipped) == set(waiting)


# ----------------------------------------------------------------------------- end to end


def test_nobody_is_heard_before_a_path_exists() -> None:
    """In every scenario: at the moment someone is first heard, something carried them."""
    for s in list_scenarios():
        e = engine(s, auto_approve=True)
        while not e.finished:
            known = set(e.specs)
            e.step()
            strong = {p.zone_id for p in e.paths if p.kind in STRONG}
            weak = {(p.zone_id, p.kind) for p in e.paths}
            for sid in set(e.specs) - known:
                c, zone = e.comms[sid], e.specs[sid].zone_id
                assert zone is not None
                channels = e.snapshot.zones[zone].channels
                own = {
                    "cellular": e.snapshot.zones[zone].capacity,
                    "satellite": 1.0,
                }.get(c.family.value, channels.get(c.family.value, 0.0))
                phone = c.contact.weak_paths if c.contact else []
                assert own > 0 or zone in strong or any((zone, k) in weak for k in phone), sid


def test_planning_starts_before_anyone_is_heard(outage: Scenario) -> None:
    e = engine(outage)
    e.step()
    assert not e.specs, "nobody can be heard yet"
    kinds = {i.intervention.kind for i in e.recommendation.plan}
    assert {"drone_sweep", "open_satellite_text", "deploy_mobile_bs"} <= kinds


def test_answers_redirect_a_unit_already_on_the_road(outage: Scenario) -> None:
    e = engine(outage, auto_approve=True)
    e.step()
    road = next(p for p in e.pending if p.intervention.kind == "deploy_mobile_bs")
    here = road.intervention.target_zone
    elsewhere = next(
        ev.payload["cell"]
        for ev in outage.events
        if ev.channel.value == "cellular"
        and e.outreach.devices[str(ev.payload["id"])].zone_id
        not in (here, "Z-UP", "Z-FEN", "Z-MILL")
    )
    zone = next(
        z.id
        for z in outage.zones
        for a in outage.assets
        if a.id == elsewhere and z.id in a.coverage_zones
    )
    c = make_comm("X", "my son is trapped and not breathing", kind=SessionKind.SMS)
    e._intercept(c.model_copy(update={"zone_hint": zone, "service": Service.VOICE}))
    e.step()
    now = [p for p in e.pending if p.intervention.kind == "deploy_mobile_bs"]
    assert [p.intervention.target_zone for p in now] == [zone]
    assert now[0].intervention.label.startswith("Redirect")


def test_life_safety_is_called_back_before_first_come_first_served(outage: Scenario) -> None:
    from lifeline.evaluation import controller_waits

    e = engine(outage, auto_approve=True, compare=True, baseline_seeds=2)
    while e.t < e.end_t:
        e.step()
    waits = controller_waits(e)
    t1 = [s for s, t in e.tiers.items() if t == 1 and s in e.actual]
    routine = [s for s, t in e.tiers.items() if t in (4, 5) and s in e.actual]
    assert sum(waits["lifeline"][s] for s in t1) < sum(waits["arrival"][s] for s in t1)
    assert all(waits["lifeline"][s] <= waits["arrival"][s] + 2 for s in routine)
    assert all(d.heard_t is not None for d in e.outreach.devices.values()), "everyone is reached"


def test_baselines_do_not_benefit_or_suffer_from_answers(outage: Scenario) -> None:
    """A unit that moves because of answers moves for Lifeline only."""
    e = engine(outage, auto_approve=True, compare=True, baseline_seeds=1)
    e.step()
    first = next(p.intervention for p in e.pending if p.intervention.kind == "deploy_mobile_bs")
    assert first.target_zone != "Z-HARB"
    c = make_comm("X", "my son is trapped and not breathing", kind=SessionKind.SMS)
    e._intercept(c.model_copy(update={"zone_hint": "Z-HARB", "service": Service.VOICE}))
    for _ in range(50):
        e.step()
    assert any(i.follows_answers and i.target_zone == "Z-HARB" for i in e.applied)
    control = next(a for a in e.control_assets if a.id == first.asset_ids[0])
    assert control.coverage_zones == [first.target_zone]


def test_silent_lines_are_known_by_role_only(outage: Scenario) -> None:
    e = engine(outage)
    e.step()
    silent = {n.id: n for n in e.silent_needs()}
    assert silent["line:F-1"].category == "critical_facility"
    assert not any(n.id.startswith("line:P-") for n in silent.values()), "citizens are unknown"
    assert all(e.comms.get(i) is None for i in ("F-1", "P-1"))
    assert {c.source_role for c, _ in e._lines} <= {
        SourceRole.FACILITY,
        SourceRole.RESPONDER,
        SourceRole.CITIZEN,
    }
