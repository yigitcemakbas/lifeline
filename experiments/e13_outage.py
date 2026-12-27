"""E13: a station that fails completely and returns, on the gateway's own ordering code.

The station carries nothing from minute 10 for 10, 20, or 40 minutes and then returns with all of its channels, or after 20
minutes with half of them. Everything
else is as in E3 (load 1.5, 60 minutes of arrivals). Requests are assumed to keep reaching the gateway while the station
is down, for example because its damaged link still carries short messages but not speech. "redial" has no gateway: calls fail, and users dial again.
Calls that were running when the station failed are left to end; nearly all have ended by the time it returns.
Usage: python e13_outage.py <trials>"""
from variants import *
import multiprocessing as mp
A = 600.0
CASES = {"1.0": (20, 1.0), "0.5": (20, .5), "10min": (10, 1.0), "40min": (40, 1.0)}  # length in minutes, share that returns
BASE = (.98, 0, 0, .02)

def redial(p, calls, seed, back, Z):
    r = random.Random(seed ^ 0x5bd1); q, n, busy = [], itertools.count(), 0
    for i, c in enumerate(calls): heapq.heappush(q, (c["t"], next(n), "try", i))
    wait = [None] * len(calls)
    while q:
        now, _, kind, i = heapq.heappop(q); c = calls[i]
        if kind == "end": busy -= 1; continue
        if now > c["t"] + c["patience"]: continue
        room = p.channels if now < A else 0 if now < Z else round(p.channels * back)
        if busy < room: busy += 1; wait[i] = now - c["t"]; heapq.heappush(q, (now + c["hold"], next(n), "end", i))
        else: heapq.heappush(q, (now + r.expovariate(1 / p.redial), next(n), "try", i))
    return wait

def one(a):
    case, pol, seed = a; minutes, back = CASES[case]; Z = A + 60 * minutes; p = P(); calls = trace(p, seed)
    if pol == "redial":
        w = redial(p, calls, seed, back, Z); rows = [(c["cls"], "", x if x is not None else c["patience"], x is not None) for c, x in zip(calls, w)]
    else:
        q = replace(p, respond=0) if pol == "identity" else p
        got, _ = play_until(q, calls, S(mix=BASE, outage=(A, Z, 0.0)), seed, "fcfs" if pol == "fcfs" else "lifeline", back, Z)
        rows = [(r[0], "|silent" if r[1] == SILENT else "|answered", r[2], r[3]) for r in got]
    g = {}
    for c, (cls, how, w, ok) in zip(calls, rows):
        if A <= c["t"] < Z:
            g.setdefault(cls + "|called", []).append((w, ok))
            if c["t"] + w >= Z:  # still waiting when the station returns: time after the return
                for k in {cls, cls + (how if pol == "lifeline" else "")}: g.setdefault(k + "|waiting", []).append((c["t"] + w - Z, ok))
    return case, pol, seed, g

def play_until(p, calls, s, seed, policy, back, Z):
    """`play` restores all channels at the end of an outage; here a share of them can return instead."""
    if back == 1.0: return play(p, calls, V(), s, seed, policy)
    # p.channels before the failure, back * p.channels after it
    full = p.channels
    class Half(VLine):
        def _pump(self, station, now):
            if now >= Z and self.channels.get("S") == full: self.channels["S"] = round(full * back)
            return super()._pump(station, now)
    g = play.__globals__; old = g["VLine"]; g["VLine"] = Half
    try: return play(p, calls, V(), s, seed, policy)
    finally: g["VLine"] = old

if __name__ == "__main__":
    n = int(sys.argv[1]); out = {}
    with mp.Pool(4) as pool:
        for case, pol, seed, g in pool.imap_unordered(one, [(b, q, 1000 + s) for b in CASES for q in ("lifeline", "identity", "fcfs", "redial") for s in range(n)], 2):
            out.setdefault(f"{case}|{pol}", {})[seed] = g
    res = {k: dict(trials=n, groups=collect([v[s] for s in sorted(v)])) for k, v in sorted(out.items())}
    save("e13_outage", res)
    for k, v in res.items():
        for c in ("danger", "everyday"):
            w, a = v["groups"][c + "|waiting"], v["groups"][c + "|called"]
            print(f"{k:14} {c:9} n={w['n']:5} after return {w['wait']:6.1f} {[round(x,1) for x in w['wait_ci']]} connected {w['connected']:.3f} | called in outage: connected {a['connected']:.3f}")
