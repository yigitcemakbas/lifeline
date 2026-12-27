"""E23: numerical check of the proposition on users who give up. A station with exponential calls and patience, a surge, a complete
outage and a partial return; users are placed at five levels at random, with different shares for users in danger and for others.
FCFS and the order by level run on independent random numbers. Usage: python e23_theorem.py <trials>, or
python e23_theorem.py symmetric <trials> for a closer look at one case in which both groups must wait equally long."""
from common import *
import heapq, random, statistics as st, multiprocessing as mp
CASES = {"steady": (lambda t: 1.5, lambda t: 1.0), "surge": (lambda t: .6 + (4.4 if 600 <= t < 1500 else 0), lambda t: 1.0),
         "outage": (lambda t: 1.0, lambda t: 0 if 600 <= t < 1800 else 1.0), "partial": (lambda t: 1.5, lambda t: 0 if 600 <= t < 1800 else .5 if t >= 1800 else 1.0)}
READ = {"good": ((.6, .1, .1, .2, 0), (.05, .05, .15, .35, .4)), "equal": ((.3, .1, .2, .3, .1), (.3, .1, .2, .3, .1)), "liars": ((.3, .1, .2, .3, .1), (.5, .1, .1, .2, .1))}
C, MU, TH, END, PD = 20, 1 / 120, 1 / 300, 3600, .15
def run(case, read, order, seed):
    """Exact simulation of the Markov chain; returns person-seconds, users who gave up, and users, for danger, others, and each level."""
    lam, cap = CASES[case]; r = random.Random(seed); t, busy, q, n = 0.0, 0, [], 0; W, G, N = [0.0] * 7, [0] * 7, [0] * 7
    marks = [600, 1500, 1800, END]; top = 5 * C * MU
    def leave(w, now, gone):
        for k in (0 if w[2] else 1, 2 + w[1]): W[k] += now - w[3]; G[k] += gone
    def pump(now):
        nonlocal busy
        while q and busy < round(C * cap(now)):
            w = min(q, key=lambda x: (x[1], x[0])) if order else q[0]; q.remove(w); busy += 1; leave(w, now, 0)
    while t < END or q:
        rate = (top if t < END else 0) + busy * MU + len(q) * TH; nx = t + r.expovariate(rate) if rate else 1e9; m = next((x for x in marks if x > t), 1e9)
        if nx > m: t = m; pump(t); continue
        t = nx; u = r.random() * rate
        if t > 4 * END: break
        if u < busy * MU: busy -= 1
        elif u < busy * MU + len(q) * TH: w = q.pop(int(r.random() * len(q))); leave(w, t, 1)
        elif r.random() < lam(t) / 5:
            d = r.random() < PD; l = r.choices(range(5), READ[read][0 if d else 1])[0]; n += 1; q.append((n, l, d, t))
            for k in (0 if d else 1, 2 + l): N[k] += 1
        pump(t)
    return [W, G, N]
def job(a): return a, run(*a)
def symmetric(n):
    """The surge with groups that differ in nothing: any difference between them is chance or an error of the simulation."""
    with mp.Pool(6) as pool: got = pool.map(job, [("surge", "equal", o, s) for s in range(50000, 50000 + n) for o in (0, 1)], 50)
    out = {}
    for o in (0, 1):
        x = [r for a, r in got if a[2] == o]; W = [sum(r[0][k] for r in x) / sum(r[2][k] for r in x) for k in (0, 1)]; N = [st.fmean(r[2][k] for r in x) for k in (0, 1)]
        rest = [(r[0][0] - W[0] * r[2][0]) / N[0] - (r[0][1] - W[1] * r[2][1]) / N[1] for r in x]
        out["order" if o else "fcfs"] = dict(danger=W[0], others=W[1], difference=W[0] - W[1], standard_error=st.stdev(rest) / n ** .5)
    print(out); save("e23_symmetric", dict(trials=n, res=out))
if __name__ == "__main__" and sys.argv[1] == "symmetric": symmetric(int(sys.argv[2]))
elif __name__ == "__main__":
    n = int(sys.argv[1]); jobs = [(c, r, o, s + (0 if o else 10 ** 6)) for c in CASES for r in READ for o in (0, 1) for s in range(n)]; acc = {}
    with mp.Pool(6) as pool:
        for (c, r, o, s), x in pool.imap(job, jobs, 20): acc.setdefault((c, r, o), []).append(x)
    out = {}
    for c in CASES:
        for r in READ:
            def per(o, i, k, sel): return sum(x[i][k] for x in sel) / max(1, sum(x[2][k] for x in sel))
            def stats(F, L):
                w = [per(1, 0, 2 + k, L) for k in range(5)]; S = READ[r][0]; O = READ[r][1]; Q = [PD * a + (1 - PD) * b for a, b in zip(S, O)]
                pred = sum((sum(S[:k + 1]) - sum(Q[:k + 1])) * (w[k + 1] - w[k]) for k in range(4))
                return dict(fcfs=per(0, 0, 0, F), order=per(1, 0, 0, L), gain=per(0, 0, 0, F) - per(1, 0, 0, L), predicted=pred, given_up_fcfs=per(0, 1, 0, F), given_up_order=per(1, 1, 0, L), theta=per(1, 1, 0, L) / per(1, 0, 0, L) / TH, levels=w,
                            total_fcfs=(sum(x[0][0] + x[0][1] for x in F) / sum(x[2][0] + x[2][1] for x in F)), total_order=(sum(x[0][0] + x[0][1] for x in L) / sum(x[2][0] + x[2][1] for x in L)))
            F, L = acc[c, r, 0], acc[c, r, 1]; b = random.Random(1); boot = [stats(b.choices(F, k=n), b.choices(L, k=n)) for _ in range(200)]; z = stats(F, L)
            diff = sorted(x["gain"] - x["predicted"] for x in boot); z["difference_ci"] = [diff[5], diff[194]]; out[f"{c}|{r}"] = z
            print(c, r, {k: ([round(y, 2) for y in v] if isinstance(v, list) else round(v, 3)) for k, v in z.items()}, flush=True)
    save("e23_theorem", dict(trials=n, res=out))
