"""E3b: base configuration in detail: answered against silent callers, wait distribution, the queue over time.
E4b: closed form for imperfect classification against the gateway's ordering code."""
from gateway_des import *
from e4_theory import erlang_c
import multiprocessing as mp
from bisect import bisect_right
def detail(a):
    load, seed = a; p = P(load=load); calls = trace(p, seed); w = through_line(p, calls, "lifeline"); f = through_line(p, calls, "fcfs"); r = redialling(p, calls, seed)
    rows = [(c["cls"], c["cls"] != "registered" and c["u"][0] < p.respond, c["patience"], x, y, z, c["t"]) for c, x, y, z in zip(calls, w, f, r)]
    return rows
def imperfect(a):
    s, f, seed = a; c, mu, rho, p, n = 10, 1 / 180, .9, .1, 60000
    r = random.Random(seed); lam = rho * c * mu; line = Line(default_channels=c); q = []; seq = itertools.count(); tr, t0, w = [], [], []
    heapq.heappush(q, (0.0, next(seq), "a", 0)); left = n
    def go(ds, now):
        for d in ds:
            if isinstance(d, Connect): i = int(d.call); w[i] = now - t0[i]; heapq.heappush(q, (now + r.expovariate(mu), next(seq), "e", i))
    while q:
        now, _, k, i = heapq.heappop(q)
        if k == "a":
            u = r.random() < p; tr.append(u); t0.append(now); w.append(None)
            go(line.request(str(i), f"p{i}", "S", now, emergency=r.random() < (s if u else f)), now); left -= 1
            if left: heapq.heappush(q, (now + r.expovariate(lam), next(seq), "a", i + 1))
        else: go(line.end(str(i), now), now); line.calls.pop(str(i)); line.callers.pop(f"p{i}"); line._calls_of.pop(f"p{i}")
    g = range(n // 10, n); m = st.fmean(w[i] for i in g)
    return st.fmean(w[i] for i in g if tr[i]) / m, st.fmean(w[i] for i in g if not tr[i]) / m
if __name__ == "__main__":
    with mp.Pool(6) as pool:
        out = {}
        for load in (1.2, 1.5, 2.0, 3.0):
            ts = pool.map(detail, [(load, 1000 + s) for s in range(40)]); g = {}
            for cls in CLASSES:
                for ans in (True, False):
                    rows = [x for t in ts for x in t if x[0] == cls and x[1] == ans]
                    if rows: g[f"{cls}|{'answered' if ans else 'silent'}"] = {k: dict(n=len(rows), wait=st.fmean(x[i] if x[i] is not None else x[2] for x in rows), connected=st.fmean(x[i] is not None for x in rows), within60=st.fmean(x[i] is not None and x[i] <= 60 for x in rows)) for k, i in (("lifeline", 3), ("fcfs", 4), ("redial", 5))}
            grid = [0, 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 300, 420, 600, 900, 1200, 1800]
            cdf = {}
            for cls in ("danger", "everyday"):
                rows = [x for t in ts for x in t if x[0] == cls]
                cdf[cls] = {k: [sum(x[i] is not None and x[i] <= v for x in rows) / len(rows) for v in grid] for k, i in (("lifeline", 3), ("fcfs", 4), ("redial", 5))}
            out[load] = dict(groups=g, grid=grid, cdf=cdf)
        save("e3b_detail", out)
        for l, o in out.items():
            print(l); [print("  ", k, {p: (v["n"], round(v["wait"]), round(v["connected"], 3), round(v["within60"], 3)) for p, v in x.items()}) for k, x in o["groups"].items()]
        rep = 8; G = [(s, f) for s in (.5, .7, .9, 1.0) for f in (0, .05, .2, .5)]; res = pool.map(imperfect, [(s, f, 50 + i) for s, f in G for i in range(rep)]); tab = []
        for j, (s, f) in enumerate(G):
            x = [v[0] for v in res[j * rep:(j + 1) * rep]]; y = [v[1] for v in res[j * rep:(j + 1) * rep]]; qh = .1 * s + .9 * f
            tab.append(dict(s=s, f=f, theory=(1 - .9 * s) / (1 - .9 * qh), sim=st.fmean(x), half=2.365 * st.stdev(x) / rep ** .5, theory_other=(1 - .9 * f) / (1 - .9 * qh), sim_other=st.fmean(y)))
            print({k: round(v, 3) for k, v in tab[-1].items()})
        save("e4b_imperfect", tab)
