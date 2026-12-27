"""E1/E2: replay of the four scenarios. Every policy sees the same sessions, network and interventions.
Adds to the project's evaluation: identity-based priority, ablations, reference labels."""
from common import *
from contextlib import contextmanager
from lifeline.evaluation import recorded_engine
from lifeline.simulation.scenario import list_scenarios
from lifeline.optimization.admission import AdmissionController
from lifeline.optimization.prioritizer import prioritize
from lifeline.models import SourceRole, TriageFloor
SEEDS = int(sys.argv[2]) if len(sys.argv) > 2 else 100

@contextmanager
def blind(eng, interp=True, incidents=True):
    a, b = eng.intel.interpretations, eng.intel.picture.incidents
    if interp: eng.intel.interpretations = {}
    if incidents: eng.intel.picture.incidents = []
    try: yield
    finally: eng.intel.interpretations = a; eng.intel.picture.incidents = b

class Variant(AdmissionController):
    """The real controller, fed with a different ranking."""
    def __init__(self, eng, rank, reserve=True):
        super().__init__("lifeline"); self.eng, self.rank, self.reserve = eng, rank, reserve
        self.seen = {}
    def tick(self, t, specs, ranked, tiers, *rest):
        open_ids = [s.id for s in specs if s.id not in self.states or self.states[s.id].state != "completed"]
        ranked, tiers = self.rank(self.eng, open_ids); self.seen.update(tiers)
        return super().tick(t, specs, ranked, tiers, *rest)
    def _reserve(self, *a):
        if self.reserve: super()._reserve(*a)

def full(eng, ids):
    p = eng._prioritize([eng.need_for(i) for i in ids], eng.snapshot)
    return [x.need.id for x in p], {x.need.id: x.tier for x in p}
def rules_only(eng, ids):
    with blind(eng): return full(eng, ids)
def rules_level(eng, ids):
    """What roles and keywords alone can tell apart: a session nobody has read is ordinary traffic."""
    r, t = rules_only(eng, ids)
    return r, {i: 4 if v == 3 else v for i, v in t.items()}
def no_correlation(eng, ids):
    with blind(eng, interp=False): return full(eng, ids)
def tiers_only(eng, ids):
    _, t = full(eng, ids)
    return sorted(ids, key=lambda i: (t[i], eng.comms[i].t, i)), t
def identity(eng, ids):
    """Subscriber-class priority as in MPS/WPS: registered responders and facilities first."""
    t = {i: 1 if eng.comms[i].source_role in (SourceRole.RESPONDER, SourceRole.FACILITY) else 4 for i in ids}
    return sorted(ids, key=lambda i: (t[i], eng.comms[i].t, i)), t

def run(sc):
    eng = recorded_engine(sc, SEEDS)
    var = {"identity": Variant(eng, identity), "rules_only": Variant(eng, rules_only), "rules_level": Variant(eng, rules_level),
           "no_correlation": Variant(eng, no_correlation), "tiers_only": Variant(eng, tiers_only),
           "no_reserve": Variant(eng, full, reserve=False), "check_full": Variant(eng, full)}
    eng.baselines += list(var.values())
    reach, log = {}, []
    while eng.t < eng.end_t:
        eng.step()
        for cid, c in eng.comms.items():
            if cid not in reach:
                z = eng.snapshot.zones.get(eng.specs[cid].zone_id or "")
                fam = eng.specs[cid].family.value
                cap = 1.0 if fam == "satellite" else 0 if z is None else z.capacity if fam == "cellular" else z.channels.get(fam, 0.0)
                reach[cid] = dict(state=z.state.value if z else None, capacity=round(cap, 2))
    unc = [b for b in eng.baselines if b.policy == "uncontrolled"]
    arr = next(b for b in eng.baselines if b.policy == "arrival")
    lab = labels()[sc.meta.id]; rows = []
    for cid, c in eng.comms.items():
        it = eng.intel.interpretations.get(cid)
        ctl = {"lifeline": eng.gateway, "arrival": arr, **var}
        w = {k: b.wait(cid, eng.t) for k, b in ctl.items()}
        u = [b.wait(cid, eng.t) for b in unc]; w["uncontrolled"] = st.fmean(u)
        conn = {k: b.states[cid].first_connected_t is not None for k, b in ctl.items()}
        conn["uncontrolled"] = st.fmean(b.states[cid].first_connected_t is not None for b in unc)
        quick = {k: float(v <= 2 and conn[k]) for k, v in w.items() if k != "uncontrolled"}
        quick["uncontrolled"] = st.fmean(x <= 2 and b.states[cid].first_connected_t is not None for x, b in zip(u, unc))
        rows.append(dict(id=cid, t=c.t, channel=c.channel.value, kind=c.kind.value, role=c.source_role.value,
            zone=eng.specs[cid].zone_id, demand=eng.specs[cid].demand, ref=lab[cid], tier=eng.tiers.get(cid),
            tier_rules=var["rules_only"].seen.get(cid), tier_nocorr=var["no_correlation"].seen.get(cid),
            floor=c.triage_floor.value if c.triage_floor else None, category=it.category if it else None,
            threat=it.life_threat.value if it else None, confidence=it.confidence if it else None,
            reach=reach[cid], wait=w, connected=conn, quick=quick, unc_seed_waits=u,
            incidents=[i.id for i in eng.intel.picture.incidents if cid in i.comm_ids],
            drops=eng.gateway.states[cid].drops))
    ps = eng.intel.picture
    zones = [dict(id=z.id, name=z.name, pop=z.population) for z in sc.zones]
    return dict(id=sc.meta.id, name=sc.meta.name, end=eng.t, seeds=SEEDS, rows=rows, zones=zones,
        applied=[dict(kind=i.kind, label=i.label, eta=i.eta_min) for i in eng.applied],
        incidents=[dict(id=i.id, title=getattr(i, "title", ""), comms=i.comm_ids, zone=i.zone_id) for i in ps.incidents],
        counts=dict(dep=len(ps.dependencies), con=len(ps.contradictions), gap=len(ps.gaps)))
sc = [s for s in list_scenarios() if s.meta.id == sys.argv[1]][0]
save("e1_" + sys.argv[1], run(sc)); print(sys.argv[1], "done")
