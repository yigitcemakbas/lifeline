"""E2: one congested cell, the project's load sweep widened: all classes, background, more loads,
identity-based priority, no reservation, intervals over trials. Usage: e2_cell.py <load> <trials>"""
from common import *
from lifeline.evaluation import _sweep_network, _sweep_sessions, SWEEP_HORIZON_MIN
from lifeline.optimization.admission import AdmissionController
from lifeline.optimization.network import analyse
class Cell(AdmissionController):
    def __init__(self, policy, seed=0, reserve=True):
        super().__init__(policy, seed=seed); self.reserve = reserve; self.offered = self.served = 0.0
    def _background(self, *a):
        n = len(self.chunks) if self.started else 0; old = {id(c) for c in self.chunks} if n else set()
        super()._background(*a); self.offered += sum(c.units for c in self.chunks if id(c) not in old)
    def _serve_chunk(self, c, units, net):
        b = c.units; super()._serve_chunk(c, units, net); self.served += b - c.units
    def _reserve(self, *a):
        if self.reserve: super()._reserve(*a)
load, trials = float(sys.argv[1]), int(sys.argv[2])
rng = random.Random(7); assets, zones, dpp = _sweep_network(load); snap = analyse(assets, zones, dpp)
rows = {k: [] for k in ("lifeline", "no_reserve", "identity", "arrival", "uncontrolled")}
for trial in range(trials):
    specs, tier = _sweep_sessions(rng)
    ident = {s: 1 if t == 2 else 4 for s, t in tier.items()}  # registered facilities and responders only
    g = {"lifeline": (Cell("lifeline"), tier), "no_reserve": (Cell("lifeline", reserve=False), tier),
         "identity": (Cell("lifeline"), ident), "arrival": (Cell("arrival"), tier), "uncontrolled": (Cell("uncontrolled", seed=trial), tier)}
    for m in range(SWEEP_HORIZON_MIN + 1):
        arrived = [s for s in specs if s.t_arrival <= m]
        for c, ti in g.values():
            ranked = [s.id for s in sorted(arrived, key=lambda s: (ti[s.id], s.t_arrival))]
            c.tick(float(m), arrived, ranked, ti, assets, zones, snap, dpp)
    for k, (c, _) in g.items():
        d = {"bg": [c.served, c.offered]}
        for name, sel in (("life", lambda s: tier[s.id] == 1), ("data", lambda s: s.demand > 1), ("fvoice", lambda s: tier[s.id] == 2 and s.demand <= 1), ("routine", lambda s: tier[s.id] >= 4)):
            d[name] = [(c.wait(s.id, 60.0), c.states[s.id].first_connected_t is not None) for s in specs if sel(s)]
        rows[k].append(d)
out = {}
for k, ts in rows.items():
    o = {"background_served": sum(t["bg"][0] for t in ts) / sum(t["bg"][1] for t in ts)}
    for name in ("life", "data", "fvoice", "routine"):
        rs = [t[name] for t in ts if t[name]]; f = [w for r in rs for w, _ in r]
        mean = lambda x: st.fmean(w for r in x for w, _ in r); q = lambda x: st.fmean(w <= 2 and ok for r in x for w, ok in r)
        o[name] = dict(n=len(f), mean=mean(rs), ci=boot(rs, mean, 500), p90=pct(f, .9), quick=q(rs), quick_ci=boot(rs, q, 500), connected=st.fmean(ok for r in rs for _, ok in r))
    out[k] = o
save(f"e2_{load}", dict(load=load, trials=trials, res=out))
print(load, {k: (round(o["life"]["mean"], 2), round(o["data"]["mean"], 1), round(o["routine"]["mean"], 1), round(o["background_served"], 3)) for k, o in out.items()})
