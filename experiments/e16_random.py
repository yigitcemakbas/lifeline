"""E16: randomly generated damaged networks, so that the results do not depend on four scenarios written by hand.

Every network has eight zones with one tower each, two aggregation links, two installed satellite terminals that can each serve
one of three zones, and random damage. Requests arrive for 40 minutes and belong to random emergencies, facilities, or ordinary
users. The engine, the planner, and the admission are the simulator's own. Only the language models are replaced: a reader that knows the
truth and makes errors at stated rates, so that several hundred networks can be run.

Two decisions are separated. The ORDER decides who receives the capacity that exists (content, arrival, registered lines, or
registered lines and calls to an emergency number, which is what networks can do today), and the PLAN decides which areas are reconnected (for the most urgent emergencies, or for as many requests as
possible without regard to their content). Two levels of damage are always reported: "moderate" (each tower fails with probability
0.3 and each link with 0.15) and "severe" (0.6 and 0.3). Usage: python e16_random.py <networks> <good|poor> <moderate|severe>"""
from common import *
import multiprocessing as mp
from lifeline.models import *
from lifeline.models import NeedCategory
from lifeline.optimization.admission import AdmissionController
from lifeline.simulation import engine as m
READERS = {"good": dict(sees=.90, false=.03, links=.80), "poor": dict(sees=.60, false=.10, links=.40)}
DIAL, DIAL_OTHERS = .5, .02          # share of users in danger, and of others, who dial an emergency number
DAMAGE = {"moderate": (.30, .15), "severe": (.60, .30)}   # probability that a tower, and that a link, fails
KM = 1 / 111.0

def network(r, tower, link):
    zones, assets = [], [Asset(id="CORE", name="core", kind=AssetKind.CORE, lat=0, lon=0)]
    for k in range(2): assets.append(Asset(id=f"AGG{k}", name=f"link {k}", kind=AssetKind.BACKHAUL_LINK, lat=0, lon=0, links=["CORE"], status="down" if r.random() < link else "up"))
    for i in range(8):
        lat, lon, pop = (i // 4) * 2.2 * KM, (i % 4) * 2.2 * KM, r.randint(2000, 12000)
        zones.append(Zone(id=f"Z{i}", name=f"zone {i}", lat=lat, lon=lon, radius_m=900, population=pop, road_access=r.choices(["open", "limited", "blocked"], (.6, .2, .2))[0]))
        assets.append(Asset(id=f"T{i}", name=f"tower {i}", kind=AssetKind.CELL_TOWER, lat=lat, lon=lon, capacity=max(14, pop * .01 * r.uniform(.5, 2.0)), coverage_zones=[f"Z{i}"], links=[f"AGG{i % 4 // 2}"], status="down" if r.random() < tower else "up"))
    for k in range(2): assets.append(Asset(id=f"SAT{k}", name=f"terminal {k}", kind=AssetKind.SAT_TERMINAL, lat=0, lon=0, status="standby", bandwidth=24, coverage_zones=[f"Z{i}" for i in r.sample(range(8), 3)]))
    sites = [Site(id=f"H{k}", name=f"hospital {k}", kind="hospital", zone_id=f"Z{r.randrange(8)}", critical=True) for k in range(2)]
    return zones, assets, sites

def scenario(seed, damage="moderate"):
    r = random.Random(seed); zones, assets, sites = network(r, *DAMAGE[damage]); weight = [z.population for z in zones]; ev, truth = [], {}
    def add(t, cls, z, event, says, role="citizen"):
        i = f"R{len(truth)}"; kind = "facility" if role == "facility" else r.choices(["call", "sms", "data"], (.6, .25, .15))[0]
        u = dict(cls=cls, event=event, says=says, read=r.random(), word=r.random(), link=r.random(), dial=r.random(), zone=z)
        text = "someone is trapped here" if says and u["word"] < .5 else "message " + i
        p = dict(id=i, source_id=i, source_role=role, zone_hint=z, text=text)
        if kind == "facility": p["duration_min"] = 10.0
        if kind in ("call", "sms"): p["session"] = kind
        if kind == "call": p |= dict(audio="none", script=text)
        ev.append(ScenarioEvent(t=t, kind="comm", channel={"facility": "facility", "data": "citizen_app"}.get(kind, "cellular"), payload=p)); truth[i] = u
    n = 0
    for _ in range(r.randint(4, 9)):                         # emergencies, each with one to four reports
        z, t, n = r.choices(zones, weight)[0].id, r.randint(1, 38), n + 1
        for k in range(r.choices((1, 2, 3, 4), (.55, .25, .12, .08))[0]): add(min(40, t + (0 if k == 0 else r.randint(0, 8))), "L", z, f"E{n}", k == 0 or r.random() < .6)
    for _ in range(r.randint(3, 6)): n += 1; add(r.randint(1, 40), "F", r.choices(zones, weight)[0].id, f"E{n}", False, "facility")
    for _ in range(r.randint(35, 60)): n += 1; add(r.randint(1, 40), "R", r.choices(zones, weight)[0].id, f"E{n}", False)
    ev.sort(key=lambda e: e.t)
    return Scenario(meta=ScenarioMeta(id=f"random{seed}", name="", description="", hazard_label="", center_lat=0, center_lon=0), zones=zones, sites=sites, assets=assets, dynamics=Dynamics(demand_per_person=.01), events=ev), truth

class Reader:
    """Stands in for the language models: knows the truth and errs at the stated rates."""
    name = "synthetic reader"
    def __init__(self, truth, rates): self.truth, self.q = truth, rates
    def ready(self, *a, **k): return True
    def interpret(self, comms, context):
        out = []
        for c in comms:
            u = self.truth[c.id]; danger = u["says"] and u["read"] < self.q["sees"] or u["cls"] == "R" and u["read"] < self.q["false"]
            cat = "life_safety" if danger else "critical_facility" if u["cls"] == "F" else "population"
            out.append(Interpretation(comm_id=c.id, summary="", category=cat, facts=[Fact(claim=c.text, status=FactStatus.REPORTED, evidence=[EvidenceRef(source_id=c.id, quote=c.text)])], life_threat=Tri.YES if danger else Tri.UNKNOWN, confidence=.8))
        return out
    def synthesize(self, payload):
        groups = {}
        for i in [x["id"] for x in payload["sessions"]]:
            u = self.truth[i]
            if u["cls"] == "L" and u["link"] < self.q["links"]: groups.setdefault(u["event"], []).append(i)
        return SynthesisDelta(summary="", incidents=[Incident(id=f"INC-{e}", title=e, comm_ids=ids) for e, ids in groups.items() if len(ids) > 1])
class Ear:
    name = "exact"
    def __init__(self, sc): self.text = {e.payload["id"]: e.payload.get("script", "") for e in sc.events}
    def transcribe(self, c): return Transcript(text=self.text[c.id], model="exact")

class Other(AdmissionController):
    """The simulator's admission with a different order: `first`, then `second`, then everything else, each by arrival."""
    def __init__(self, first, second=()): super().__init__("lifeline"); self.first, self.second = first, second
    def tick(self, t, specs, ranked, tiers, *rest):
        ids = [s.id for s in specs if s.id not in self.states or self.states[s.id].state != "completed"]; at = {s.id: s.t_arrival for s in specs}
        tiers = {i: 1 if i in self.first else 2 if i in self.second else 4 for i in ids}
        return super().tick(t, specs, sorted(ids, key=lambda i: (tiers[i], at[i], i)), tiers, *rest)

RECOMMEND = m.recommend
def blind(candidates, assets, zones, needs, *a):
    """The same planner without the content: as many requests as possible, whatever they are about."""
    return RECOMMEND(candidates, assets, zones, [p.model_copy(update=dict(tier=4, need=p.need.model_copy(update=dict(incident_ids=[])))) for p in needs], *a)

def one(a):
    seed, reader, plan, damage = a; sc, truth = scenario(seed, damage); m.recommend = blind if plan == "count" else RECOMMEND
    e = m.Engine(sc, Reader(truth, READERS[reader]), Ear(sc), auto_approve=True, compare=True, baseline_seeds=5)
    lines = {i for i, u in truth.items() if u["cls"] == "F"}
    extra = dict(identity=Other(lines), number=Other({i for i, u in truth.items() if i not in lines and u["dial"] < (DIAL if u["cls"] == "L" else DIAL_OTHERS)}, lines), oracle=Other({i for i, u in truth.items() if u["cls"] == "L"}, lines))
    e.baselines += list(extra.values()); cut = {}
    while e.t < e.end_t:
        e.step()
        for i in e.specs: cut.setdefault(i, e.snapshot.zones[truth[i]["zone"]].capacity <= 0)
    un = [b for b in e.baselines if b.policy == "uncontrolled"]; ways = dict(content=e.gateway, arrival=e.baselines[0], **extra); rows = []
    for i, u in truth.items():
        w = {k: (b.wait(i, e.t), b.states[i].first_connected_t is not None) for k, b in ways.items()}
        w["uncontrolled"] = (st.fmean(b.wait(i, e.t) for b in un), st.fmean(b.states[i].first_connected_t is not None for b in un))
        rows.append(dict(cls=u["cls"], event=u["event"], cut=cut[i], level=e.tiers.get(i), says=u["says"], w=w))
    return seed, plan, dict(rows=rows, applied=[x.id for x in e.applied])

def share(ts, way, cls, cut=None, within=2):
    rows = [[r["w"][way] for r in t if r["cls"] == cls and (cut is None or r["cut"] == cut)] for t in ts]; rows = [r for r in rows if r]
    q = lambda x: st.fmean(ok if within is None else ok and w <= within for r in x for w, ok in r); mean = lambda x: st.fmean(w for r in x for w, _ in r)
    return dict(n=sum(map(len, rows)), share=q(rows), ci=boot(rows, q, 400), wait=mean(rows), wait_ci=boot(rows, mean, 400))

if __name__ == "__main__":
    n, reader, damage = int(sys.argv[1]), sys.argv[2], sys.argv[3]; got = {"content": {}, "count": {}}; kinds = {"content": 0, "count": 0}
    with mp.Pool(4) as pool:
        for seed, plan, d in pool.imap_unordered(one, [(s, reader, p, damage) for s in range(n) for p in got], 4): got[plan][seed] = d
    res = dict(networks=n, damage=damage, reader=READERS[reader], cells={}, plans_differ=sum(sorted(got["content"][s]["applied"]) != sorted(got["count"][s]["applied"]) for s in got["content"]))
    for plan, d in got.items():
        ts = [d[s]["rows"] for s in sorted(d)]
        for way in ("content", "arrival", "identity", "number", "uncontrolled", "oracle"):
            res["cells"][f"{plan}|{way}"] = {f"{c}|{'all' if k is None else 'cut' if k else 'open'}|{h or 'ever'}": share(ts, way, c, k, h) for c in "LFR" for k in (None, True, False) for h in (2, 15, None)}
        flat = [r for t in ts for r in t]; res[f"levels|{plan}"] = {c: st.fmean(r["level"] == 1 for r in flat if r["cls"] == c) for c in "LFR"}; res[f"applied|{plan}"] = st.fmean(len(d[s]["applied"]) for s in d)
    save(f"e16_{damage}_{reader}", res)
    for k, v in res["cells"].items(): print(f"{k:22}", {c: (v[c]["n"], round(v[c]["share"], 3), round(v[c]["wait"], 1)) for c in ("L|all|2", "L|cut|15", "L|cut|ever", "L|open|2", "F|all|15", "R|all|2")})
    print({k: v for k, v in res.items() if "|" in k}, "plans differ in", res["plans_differ"], "of", n)
