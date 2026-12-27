"""E31: a congested station whose signalling is scarce as well. A call request, or an answer, reaches the gateway only if an attempt at the
radio station succeeds, and unsuccessful attempts are repeated after 15 seconds on average. The attempts do not depend on the urgency,
because the radio station does not know it. The wait is counted from the first attempt. The ordering code of the gateway is used.
Usage: python e31_signalling_loss.py [trials]"""
from gateway_des import *
import multiprocessing as mp
SUCCESS = (1.0, .5, .2, .1, .05); RETRY = 15.0
def one(a):
    g, seed = a; p = P(); calls = trace(p, seed); r = random.Random(seed ^ 0x31); keep = []; lost = []
    def radio():
        t = 0.0
        while r.random() >= g: t += r.expovariate(1 / RETRY)
        return t
    for c in calls:
        pre = radio(); c["pre"] = pre; c["delay"] += radio()
        if pre >= c["patience"]: lost.append(c); continue
        c["t"] += pre; c["patience"] -= pre; keep.append(c)
    keep.sort(key=lambda c: c["t"]); out = {}
    for pol in ("lifeline", "fcfs"):
        w = through_line(p, keep, pol); rows = {k: [] for k in CLASSES}
        for c, x in zip(keep, w): rows[c["cls"]].append((c["pre"] + (x if x is not None else c["patience"]), x is not None, c["pre"]))
        for c in lost: rows[c["cls"]].append((c["patience"], False, c["patience"]))
        out[pol] = rows
    return a, out
if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; acc = {}
    with mp.Pool(6) as pool:
        for (g, s), o in pool.imap(one, [(g, 31000 + s) for g in SUCCESS for s in range(n)]): acc.setdefault(g, []).append(o)
    res = {}
    for g in SUCCESS:
        for pol in ("lifeline", "fcfs"):
            for c in ("danger", "everyday"):
                R = [o[pol][c] for o in acc[g] if o[pol][c]]; m = lambda i: (lambda rs: st.fmean(x[i] for r in rs for x in r)); res[f"{g}|{pol}|{c}"] = dict(wait=m(0)(R), wait_ci=boot(R, m(0), 300), connected=m(1)(R), before=m(2)(R))
        print(g, {k.split("|", 1)[1]: (round(v["wait"]), [round(x) for x in v["wait_ci"]], round(v["connected"], 3), round(v["before"])) for k, v in res.items() if k.startswith(f"{g}|")}, flush=True)
    save("e31_signalling_loss", dict(trials=n, retry=RETRY, res=res))
