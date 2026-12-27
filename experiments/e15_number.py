"""E15: the strongest rule that networks have today, priority for calls to an emergency number, with and without Lifeline.

"number" places calls to an emergency number and registered lines first and serves everyone else by arrival. "lifeline" does the
same and also asks and reads. The share of users in danger who dial the number and the share of all others who dial it are varied.
Usage: python e15_number.py <trials>"""
from gateway_des import *
import multiprocessing as mp
DANGER, OTHERS = (0, .25, .5, .75, .9, 1), (0, .02, .05, .1, .2, .4)
def one(a):
    x, y, seed = a; p = P(emergency=x, emergency_others=y); calls = trace(p, seed); out = {}
    for pol, name in (("identity", "number"), ("lifeline", "lifeline")) + ((("fcfs", "fcfs"),) if x == y == 0 else ()):
        g = {}
        for c, w in zip(calls, through_line(p, calls, pol)):
            v = (w if w is not None else c["patience"], w is not None); g.setdefault(c["cls"], []).append(v)
            if c["cls"] == "danger": g.setdefault("danger|dials" if c["u"][1] < x else "danger|does not dial", []).append(v)
        out[name] = g
    return x, y, seed, out
if __name__ == "__main__":
    n = int(sys.argv[1]); got = {}
    with mp.Pool(3) as pool:
        for x, y, seed, o in pool.imap_unordered(one, [(x, y, 1000 + s) for x in DANGER for y in OTHERS for s in range(n)], 4):
            for k, g in o.items(): got.setdefault(f"{x}|{y}|{k}", {})[seed] = g
    res = {}
    for key, d in got.items():
        res[key] = {}
        for k in sorted({k for g in d.values() for k in g}):
            rows = [d[s][k] for s in sorted(d) if k in d[s]]; mean = lambda ts: st.fmean(w for r in ts for w, _ in r); flat = [z for r in rows for z in r]
            res[key][k] = dict(n=len(flat), wait=mean(rows), wait_ci=boot(rows, mean, 300), connected=st.fmean(ok for _, ok in flat), within60=st.fmean(ok and w <= 60 for w, ok in flat))
    save("e15_number", dict(trials=n, res=res))
    for k in ("number", "lifeline"):
        print(k); [print(f"  others {y:4}", [round(res[f"{x}|{y}|{k}"]["danger"]["wait"], 1) for x in DANGER]) for y in OTHERS]
    print("fcfs", res["0|0|fcfs"]["danger"]); print(res["0.5|0.05|number"]); print(res["0.5|0.05|lifeline"])
