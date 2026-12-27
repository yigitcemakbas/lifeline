"""E4c: the two statements about overload and outage, checked on the gateway's own ordering code.

1. Backlog. N requests wait, and connections become free at arbitrary times that do not depend on the order. With marked requests first, the
   mean connection time of users in danger is s*A + (1-s)*B, where s is the share of them that is marked and A and B are the mean times of the
   connections that go to marked and to unmarked requests.
2. Overload. With offered load rho >= 1 in total but rho*q < 1 for the marked requests, a marked request waits 1/(c*mu*(1-rho*q)) on average."""
from common import *
import heapq, itertools
from lifeline.line.core import Line, Connect
def order(marks, first):
    """Order in which the gateway connects a backlog that built up while the station carried nothing."""
    line = Line(default_channels=0); [line.request(str(i), f"p{i}", "S", float(i), emergency=first and m) for i, m in enumerate(marks)]; out = []
    t = 1e4; ds = line.set_channels("S", 1, t)
    while ds: out += [int(d.call) for d in ds if isinstance(d, Connect)]; t += 1; ds = line.end(ds[-1].call, t)
    return out
def releases(kind, n, r):
    if kind == "steady": g = [1.0] * n
    elif kind == "random": g = [r.expovariate(1) for _ in range(n)]
    elif kind == "bursts": g = [r.expovariate(1) * (0 if r.random() < .7 else 5) for _ in range(n)]
    else: g = [1 + 9 * i / n for i in range(n)]            # a station that gets slower
    return list(itertools.accumulate(g))
def backlog(kind, s, f, reps=60, n=200, d=.05):
    r = random.Random(4); err, gain, sim = [], [], []
    for _ in range(reps):
        danger = [r.random() < d for _ in range(n)]
        if not any(danger): continue
        marks = [r.random() < (s if x else f) for x in danger]; t = releases(kind, n, r); m = sum(marks)
        A = st.fmean(t[:m]) if m else 0; B = st.fmean(t[m:]); S = sum(a and b for a, b in zip(marks, danger)) / sum(danger); q = m / n
        # average over the arrival order, which the statement takes to be independent of the class
        o1, o0 = [], []
        for _ in range(4):
            k = list(range(n)); r.shuffle(k); D = [danger[i] for i in k]; M = [marks[i] for i in k]
            o1.append(st.fmean(t[j] for j, i in enumerate(order(M, True)) if D[i])); o0.append(st.fmean(t[j] for j, i in enumerate(order(M, False)) if D[i]))
        sim.append((st.fmean(o1), st.fmean(o0))); err.append(st.fmean(o1) - (S * A + (1 - S) * B)); gain.append((S - q) * (B - A))
    a, b = (st.fmean(x[k] for x in sim) for k in (0, 1)); half = 1.96 * st.stdev(err) / len(err) ** .5
    return dict(releases=kind, s=s, f=f, marked_first=a, arrival=b, gain=st.fmean(gain), error=st.fmean(err), error_half=half)
def overload(c, rho, q, seed, n=20000, mu=1 / 180):
    r = random.Random(seed); line = Line(default_channels=c); h = [(0.0, 0, "a", 0)]; k = itertools.count(1); t0, w = {}, []; lam = rho * c * mu
    def go(ds, now):
        for d in ds:
            i = int(d.call) if isinstance(d, Connect) else None
            if i is not None:
                heapq.heappush(h, (now + r.expovariate(mu), next(k), "e", i))
                if i in t0: w.append((i, now - t0.pop(i)))
    while h:
        now, _, what, i = heapq.heappop(h)
        if what == "a":
            if i >= n: break
            m = r.random() < q
            if m: t0[i] = now
            go(line.request(str(i), f"p{i}", "S", now, emergency=m), now); heapq.heappush(h, (now + r.expovariate(lam), next(k), "a", i + 1))
        else: go(line.end(str(i), now), now); line.calls.pop(str(i)); line.callers.pop(f"p{i}"); line._calls_of.pop(f"p{i}")
    return st.fmean(x for i, x in w if i > n // 5)
def job(a): return a, overload(*a)
if __name__ == "__main__":
    import multiprocessing as mp
    with mp.Pool(3) as pool:
        b = pool.starmap(backlog, [(k, s, f) for k in ("steady", "random", "bursts", "slowing") for s, f in ((1, 0), (.95, .05), (.6, .1), (.3, .3), (.1, .3))])
        got = {}
        for a, x in pool.imap(job, [(c, rho, q, 7 + i) for c in (10, 60) for rho in (1.0, 1.5, 3.0) for q in (.1, .25) for i in range(6)]): got.setdefault(a[:3], []).append(x)
    o = [dict(c=c, rho=rho, q=q, theory=180 / c / (1 - rho * q), sim=st.fmean(x), half=2.571 * st.stdev(x) / len(x) ** .5) for (c, rho, q), x in sorted(got.items())]
    save("e4c_backlog", dict(backlog=b, overload=o))
    for x in b: print({k: round(v, 2) if isinstance(v, float) else v for k, v in x.items()})
    for x in o: print({k: round(v, 2) if isinstance(v, float) else v for k, v in x.items()})
