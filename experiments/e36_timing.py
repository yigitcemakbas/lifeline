"""E36: the proposition on users who give up requires that being in danger does not depend on the time of the call. Here a surge with a load
of 3 for 20 minutes and .7 afterwards, 20 channels, two levels. The users in danger call evenly, or mostly in the first five minutes,
or mostly in the last five minutes of the surge. s and f are the shares of users in danger and of others who reach the first level.
The simulation does not use the ordering code of the gateway. Usage: python e36_timing.py [trials]"""
from common import *
import heapq, multiprocessing as mp
C, HOLD, PATIENCE = 20, 120.0, 1200.0; RATES = ((.9, .05), (.5, .3), (.3, .3)); WHEN = ("even", "early", "late")
def share(when, t): return .1 if when == "even" else .3 if (t < 300 if when == "early" else 900 < t < 1200) else .02
def serve(calls, order, r):
    """calls: time, in danger, level, patience. Returns the waits."""
    line, ev, busy, w = [], [(c[0], 0, i) for i, c in enumerate(calls)], 0, [None] * len(calls); heapq.heapify(ev)
    while ev:
        t, kind, i = heapq.heappop(ev)
        if kind == 0: heapq.heappush(line, (calls[i][2] if order else 0, t, i)); heapq.heappush(ev, (t + calls[i][3], 1, i))
        elif kind == 1: w[i] = calls[i][3] if w[i] is None else w[i]
        else: busy -= 1
        while busy < C and line:
            _, a, j = heapq.heappop(line)
            if w[j] is None: w[j] = t - a; busy += 1; heapq.heappush(ev, (t + r.expovariate(1 / HOLD), 2, -1))
    return w
def one(a):
    when, (s, f), seed = a; r = random.Random(seed); calls, t = [], 0.0
    while True:
        t += r.expovariate(3 * C / HOLD)
        if t > 3600: break
        if t >= 1200 and r.random() > .7 / 3: continue
        d = r.random() < share(when, t); calls.append((t, d, 1 if r.random() < (s if d else f) else 2, r.expovariate(1 / PATIENCE)))
    w, z = (serve(calls, o, random.Random(seed + 10 ** 7)) for o in (True, False)); pick = lambda v, k, x: [y for y, c in zip(v, calls) if c[k] == x]
    return a[:2], dict(gain=sum(pick(z, 1, True)) - sum(pick(w, 1, True)), danger=len(pick(w, 1, True)), top=len(pick([1] * len(calls), 2, 1)), top_danger=sum(c[1] and c[2] == 1 for c in calls), n=len(calls),
                       level=[(sum(pick(w, 2, k)), len(pick(w, 2, k))) for k in (1, 2)], all=(sum(w), sum(z)))
if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1500; acc, res = {}, {}
    with mp.Pool(6) as pool:
        for k, o in pool.imap(one, [(w, x, 36000 + s) for w in WHEN for x in RATES for s in range(n)], 25): acc.setdefault(k, []).append(o)
    for (w, (s, f)), R in acc.items():
        tot = lambda k: sum(r[k] for r in R); W = [sum(r["level"][i][0] for r in R) / sum(r["level"][i][1] for r in R) for i in (0, 1)]; S, Q = tot("top_danger") / tot("danger"), tot("top") / tot("n")
        gain = lambda rs: sum(r["gain"] for r in rs) / sum(r["danger"] for r in rs)
        z = res[f"{w}|{s}|{f}"] = dict(S=S, Q=Q, formula=(S - Q) * (W[1] - W[0]), gain=gain(R), gain_ci=boot(R, gain, 300), all_order=sum(r["all"][0] for r in R) / tot("n"), all_fcfs=sum(r["all"][1] for r in R) / tot("n")); print(w, s, f, {k: [round(x, 1) for x in v] if isinstance(v, list) else round(v, 3) for k, v in z.items()}, flush=True)
    save("e36_timing", dict(trials=n, res=res))
