"""E4: the gateway's ordering code against queueing theory (non-preemptive priority M/M/c), and Kleinrock's
conservation law. Stationary arrivals, exponential calls, infinite patience."""
from common import *
import heapq, itertools, math
from lifeline.line.core import Line, Connect
from lifeline.models import SourceRole
def erlang_c(c, a):
    b = 1.0
    for k in range(1, c + 1): b = a * b / (k + a * b)
    return b / (1 - (a / c) * (1 - b))
def theory(c, mu, lams):
    a = sum(lams) / mu; w0 = erlang_c(c, a) / (c * mu); s, out = 0.0, []
    for l in lams:
        p = s; s += l / (c * mu); out.append(w0 / ((1 - p) * (1 - s)))
    return out, w0 / (1 - a / c)
def sim(c, mu, lams, n, seed, prio):
    r = random.Random(seed); tot = sum(lams); known = {'-': SourceRole.FACILITY}
    line = Line(default_channels=c, known_lines=known); q = []; seq = itertools.count(); cls, t0, w = [], [], []
    heapq.heappush(q, (0.0, next(seq), "a", 0)); left = n
    def go(ds, now):
        for d in ds:
            if isinstance(d, Connect):
                i = int(d.call); w[i] = now - t0[i]; heapq.heappush(q, (now + r.expovariate(mu), next(seq), "e", i))
    while q:
        now, _, k, i = heapq.heappop(q)
        if k == "a":
            u = r.random() * tot; j = 0
            while u > lams[j]: u -= lams[j]; j += 1
            cls.append(j); t0.append(now); w.append(None)
            if prio and j == 1: known[f"p{i}"] = SourceRole.FACILITY
            go(line.request(str(i), f"p{i}", "S", now, emergency=prio and j == 0), now)
            left -= 1
            if left: heapq.heappush(q, (now + r.expovariate(tot), next(seq), "a", i + 1))
        else:
            go(line.end(str(i), now), now); line.calls.pop(str(i)); line.callers.pop(f"p{i}"); line._calls_of.pop(f"p{i}")
    a = n // 10
    return [st.fmean(w[i] for i in range(a, n) if cls[i] == j) for j in range(len(lams))], st.fmean(w[a:])
def job(a): return sim(*a)
if __name__ == "__main__":
    import multiprocessing as mp
    mu = 1 / 180; mix = (.1, .1, .8); out = []
    with mp.Pool(4) as pool:
        for c in (10, 60):
            for rho in (.7, .8, .9, .95):
                lams = [m * rho * c * mu for m in mix]; th, f = theory(c, mu, lams)
                n, reps = (60000 if rho < .95 else 120000), 8
                pr = pool.map(job, [(c, mu, lams, n, 10 + s, True) for s in range(reps)]); fc = pool.map(job, [(c, mu, lams, n, 10 + s, False) for s in range(reps)])
                m = [st.fmean(x[0][j] for x in pr) for j in range(3)]; h = [2.365 * st.stdev(x[0][j] for x in pr) / reps ** .5 for j in range(3)]
                out.append(dict(c=c, rho=rho, theory=th, sim=m, half=h, fcfs_theory=f, fcfs_sim=st.fmean(x[1] for x in fc), fcfs_half=2.365 * st.stdev(x[1] for x in fc) / reps ** .5,
                                conserved_priority=sum(a * b for a, b in zip(mix, m)), conserved_theory=sum(a * b for a, b in zip(mix, th))))
                print(c, rho, [round(x, 1) for x in th], [round(x, 1) for x in m], [round(x, 1) for x in h], round(f, 1), round(out[-1]["fcfs_sim"], 1), round(out[-1]["conserved_priority"], 1))
    save("e4_theory", out)
