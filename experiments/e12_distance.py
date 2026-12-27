"""E12: distance to help inside a level. Twelve cells share one link with 60 or 10 channels; their road travel times
from two sources of help come from the gateway's own map code. The same callers are replayed under four orders inside a
level: time waited only; travel time as a head start (the gateway's rule, levels 1 and 3); the same head start also for
unclear callers (level 4); and strictly farthest first (levels 1 and 3). Usage: python e12_distance.py <trials>"""
from gateway_des import *
import multiprocessing as mp
from lifeline.line.help import Distances, Help, HelpMap
R = random.Random(12); SIDE = 24.0  # km
def at(x, y): return dict(lat=47.5 + y / 111.2, lon=19 + x / 75.1)
CELLS = [dict(id=f"k{i}", **at(R.uniform(0, SIDE), R.uniform(0, SIDE)), roads="limited" if i % 4 == 0 else "open") for i in range(12)]
MAP = HelpMap.model_validate(dict(cells=CELLS, help=[dict(name="Hospital", **at(5, 6)), dict(name="Rescue base", **at(9, 15))]))
class StrictHelp(Help):
    @property
    def head_start_s(self): return super().head_start_s * 1e4
class Strict(Distances):
    def of(self, *a): h = super().of(*a); return StrictHelp(h.minutes, h.site, h.based_on)
HEAD, STRICT = Distances(MAP), Strict(MAP)
TRAVEL = {c["id"]: HEAD.of(c["id"], None).head_start_s for c in CELLS}
SPLIT = sorted(TRAVEL.values()); NEAR, FAR = SPLIT[3], SPLIT[8]  # the nearest and the farthest four cells
import lifeline.line.core as core
RULES = {"time": (None, {1, 3}), "head": (HEAD, {1, 3}), "unclear": (HEAD, {1, 3, 4}), "strict": (STRICT, {1, 3})}
def trial12(a):
    k, p, seed = a; calls = trace(p, seed); r = random.Random(seed ^ 0xD157); cells = [r.choice(CELLS)["id"] for _ in calls]; out = {}
    for name, (d, levels) in RULES.items():
        core.HELP_TRAVELS = levels
        w = through_line(p, calls, "lifeline", d, cells)
        out[name] = [(c["cls"], TRAVEL[x], x_ if x_ is not None else c["patience"], x_ is not None, c["u"][0] < p.respond and c["u"][3] < p.words and c["u"][4] < p.sens) for c, x, x_ in zip(calls, cells, w)]
    return k, out
def measures(rows):
    d = [r for r in rows if r[0] == "danger"]; ok = [r for r in d if r[3]]; total = [r[1] + r[2] for r in ok]; told = [r for r in d if r[4]]; tt = [r[1] + r[2] for r in told if r[3]]
    near, far = [r[2] for r in d if r[1] <= NEAR], [r[2] for r in d if r[1] >= FAR]
    mean = lambda v: st.fmean(v) if v else None
    return dict(told_wait=mean([r[2] for r in told]), told_near=mean([r[2] for r in told if r[1] <= NEAR]), told_far=mean([r[2] for r in told if r[1] >= FAR]), told_connected=sum(r[3] for r in told) / len(told), told_total=mean(tt), told_p95=pct(tt, .95), told_worst=max(tt), told_in30=sum(r[3] and r[1] + r[2] <= 1800 for r in told) / len(told), told_in45=sum(r[3] and r[1] + r[2] <= 2700 for r in told) / len(told), told_far45=mean([r[3] and r[1] + r[2] <= 2700 for r in told if r[1] >= FAR]), told_near45=mean([r[3] and r[1] + r[2] <= 2700 for r in told if r[1] <= NEAR]),
        wait=st.fmean(r[2] for r in d), near=st.fmean(near) if near else None, far=st.fmean(far) if far else None, connected=len(ok) / len(d),
        total=st.fmean(total), p95=pct(total, .95), worst=max(total), in30=sum(r[3] and r[1] + r[2] <= 1800 for r in d) / len(d), in45=sum(r[3] and r[1] + r[2] <= 2700 for r in d) / len(d), everyday=st.fmean(r[2] for r in rows if r[0] == "everyday"))
# Ordinary overload of the link, and a damaged link that kept 10 of its 60 channels while the same calls arrive.
SET = {f"{c}|{d}": replace(P(), channels=c, load=1.5 * 60 / c, danger=d) for c, d in ((60, .05), (60, .2), (10, .05), (10, .1), (10, .2), (10, .4))}
if __name__ == "__main__":
    n = int(sys.argv[1]); got = {k: {r: [] for r in RULES} for k in SET}
    with mp.Pool(6) as pool:
        for k, o in pool.imap(trial12, [(k, p, 1000 + s) for k, p in SET.items() for s in range(n)]):
            m = {r: measures(o[r]) for r in RULES}
            for r in RULES: got[k][r].append(m[r])
    res = {}
    for k, by in got.items():
        res[k] = {}
        for r, ms in by.items():
            res[k][r] = {}
            for f in ms[0]:
                v = [m[f] for m in ms if m[f] is not None]; res[k][r][f] = st.fmean(v); res[k][r][f + "_ci"] = boot(v, st.fmean, 400)
        for f in ("told_p95", "told_worst", "told_in45", "told_in30", "told_far45", "told_near45", "told_far", "told_near", "told_connected", "told_wait", "p95", "worst", "far", "near", "wait", "connected", "in30", "in45", "total"):  # paired: the same callers under both rules
            v = [a[f] - b[f] for a, b in zip(by["head"], by["time"]) if a[f] is not None and b[f] is not None]; res[k]["head"][f + "_change"] = [st.fmean(v), *boot(v, st.fmean, 400)]
    for k in res:
        for r in RULES: print(k.ljust(8), r.ljust(8), *(f"{f} {res[k][r][f] / (1 if f[-2:] in ('45', 'ed') else 60):.3f}" for f in res[k][r] if f.startswith("told") and not f.endswith(("_ci", "change"))))
        print("   change", *(f"{f} " + "/".join(f"{x:.3f}" for x in res[k]["head"][f]) for f in res[k]["head"] if f.startswith("told") and f.endswith("change")))
    save("e12_distance", dict(trials=n, travel_min={k: v / 60 for k, v in TRAVEL.items()}, cells=CELLS, results=res))
    print("travel min", [round(v / 60, 1) for v in SPLIT])
    for k in res:
        for r in RULES:
            m = res[k][r]; print(k.ljust(9), r.ljust(7), *(f"{f} {m[f] / 60:.1f}" for f in ("wait", "near", "far", "total", "p95", "worst", "everyday")), f"conn {m['connected']:.3f} in30 {m['in30']:.3f} in45 {m['in45']:.3f}", "change p95/worst/in45", *(f"{x / 60:.2f}" for x in m.get("p95_change", [])), "/", *(f"{x / 60:.1f}" for x in m.get("worst_change", [])), "/", *(f"{x:.3f}" for x in m.get("in45_change", [])))
