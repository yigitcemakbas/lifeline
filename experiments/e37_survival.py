"""E37: what the travel time inside a level could mean for survival. The chance of survival is assumed to fall exponentially with the time
until help arrives, by the factor e in 10, 20, 40, or 80 minutes; no medical data stand behind these values. Users who are not connected
count as lost. The calls and the two orders are those of E12: by the time of the call, or with the travel time as a head start.
Usage: python e37_survival.py [trials]"""
from e12_distance import *
import math
TAU = (10, 20, 40, 80); USED = [f"{c}|{d}" for c, d in ((60, .05), (10, .05), (10, .2), (10, .4))]
def chance(rows, tau):
    d = [r for r in rows if r[0] == "danger"]
    return sum(math.exp(-(r[1] + r[2]) / 60 / tau) for r in d if r[3]) / len(d) if d else None
if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 48; got, res = {k: [] for k in USED}, {}
    with mp.Pool(6) as pool:
        for k, o in pool.imap(trial12, [(k, SET[k], 37000 + s) for k in USED for s in range(n)]): got[k].append(o)
    for k in USED:
        for tau in TAU:
            v = [(chance(o["time"], tau), chance(o["head"], tau)) for o in got[k]]; v = [x for x in v if x[0] is not None]
            z = res[f"{k}|{tau}"] = dict(time=st.fmean(a for a, _ in v), head=st.fmean(b for _, b in v), change=st.fmean(b - a for a, b in v), change_ci=boot([b - a for a, b in v], st.fmean, 400)); print(k, tau, {a: [round(100 * x, 1) for x in b] if isinstance(b, list) else round(100 * b, 1) for a, b in z.items()}, flush=True)
    save("e37_survival", dict(trials=n, res=res))
