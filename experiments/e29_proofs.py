"""E29: checks of the propositions that use neither the gateway nor the other simulations.
(1) A Markov chain is solved numerically (two levels, users who give up, demand above the capacity) and compared with Propositions 1 and 3.
(2) Proposition 3 with arrivals that are not Poisson and durations that are not exponential, by simulation. The patience is exponential, as
    the proposition demands, and in a last case it is not, in order to show which assumption matters.
(3) Proposition 4 by enumeration: in small random cases, every possible order is compared with the rule, in exact whole numbers.
Usage: python e29_proofs.py [trials]"""
from common import *
import heapq, itertools, math, multiprocessing as mp

def chain(c, lam, mu, theta, q, N):
    """Two levels with shares q and 1-q; theta is the rate of giving up. Returns the mean waits (level 1, level 2, FCFS) from Little's law."""
    top = lam + c * mu + N * 2 * theta; P = {(b, 0, 0): 0.0 for b in range(c)}; P.update({(c, i, j): 0.0 for i in range(N) for j in range(N)}); P[0, 0, 0] = 1.0
    moves = {}
    for (b, i, j) in P:
        m = []
        if b < c: m.append(((b + 1, 0, 0), lam))
        else:
            if i + 1 < N: m.append(((c, i + 1, j), lam * q))
            if j + 1 < N: m.append(((c, i, j + 1), lam * (1 - q)))
        if b: m.append(((c, i - 1, j) if i else (c, i, j - 1) if j else (b - 1, 0, 0), b * mu))
        if i: m.append(((c, i - 1, j), i * theta))
        if j: m.append(((c, i, j - 1), j * theta))
        moves[b, i, j] = [(s, r / top) for s, r in m]
    for step in range(200000):
        new = dict.fromkeys(P, 0.0)
        for s, p in P.items():
            stay = p
            for t, r in moves[s]: new[t] += p * r; stay -= p * r
            new[s] += stay
        if step % 200 == 0 and max(abs(new[s] - P[s]) for s in P) < 1e-13: break
        P = new
    n1 = sum(p * i for (b, i, j), p in P.items()); n2 = sum(p * j for (b, i, j), p in P.items()); return n1 / (lam * q), n2 / (lam * (1 - q)), (n1 + n2) / lam

SHAPES = {"batches of 30, constant durations": ("batch", "constant", "exp"), "regular arrivals, lognormal durations": ("regular", "lognormal", "exp"),
          "Poisson arrivals, exponential durations": ("poisson", "exp", "exp"), "batches of 30, lognormal durations, constant patience": ("batch", "lognormal", "constant")}
S, O, PD = (.6, .1, .1, .2, 0), (.05, .05, .15, .35, .4), .15
def draw(r, kind, mean): return mean if kind == "constant" else r.expovariate(1 / mean) if kind == "exp" else r.lognormvariate(math.log(mean) - .72, 1.2)
def one(a):
    """A station with 20 channels for one hour at a load of 1.4, which loses all channels between minutes 15 and 30."""
    name, order, seed = a; arr, dur, pat = SHAPES[name]; r = random.Random(seed); C, D, T = 20, 120.0, 300.0; rate = 1.4 * C / D; t, users = 0.0, []
    while t < 3600:
        t += r.expovariate(rate) if arr == "poisson" else 1 / rate if arr == "regular" else r.expovariate(rate / 30)
        for _ in range(30 if arr == "batch" else 1): d = r.random() < PD; users.append((t, d, r.choices(range(5), S if d else O)[0], draw(r, dur, D), draw(r, pat, T)))
    ev = [(u[0], 1, i) for i, u in enumerate(users)] + [(u[0] + u[4], 2, i) for i, u in enumerate(users)] + [(900, 3, 0), (1800, 3, 1)]; heapq.heapify(ev); q, gone, busy, up = [], set(), 0, True; W, G, N = [0.0] * 7, [0] * 7, [0] * 7
    def out(i, now, lost):
        gone.add(i)
        for k in (0 if users[i][1] else 1, 2 + users[i][2]): W[k] += now - users[i][0]; G[k] += lost; N[k] += 1
    while ev:
        now, kind, i = heapq.heappop(ev)
        if kind == 0: busy -= 1
        elif kind == 1: heapq.heappush(q, (users[i][2] if order else 0, i))
        elif kind == 2 and i not in gone: out(i, now, 1)
        elif kind == 3: up = bool(i)
        while up and busy < C and q:
            _, j = heapq.heappop(q)
            if j not in gone: out(j, now, 0); busy += 1; heapq.heappush(ev, (now + users[j][3], 0, j))
    return a, (W, G, N)

def shapes(n):
    acc = {}
    with mp.Pool(6) as pool:
        for (name, o, s), x in pool.imap(one, [(k, o, s + 10 ** 6 * o) for k in SHAPES for o in (0, 1) for s in range(n)], 40): acc.setdefault((name, o), []).append(x)
    out = {}
    for name in SHAPES:
        F, L = acc[name, 0], acc[name, 1]; Q = [PD * a + (1 - PD) * b for a, b in zip(S, O)]
        def z(F, L):
            m = lambda X, i, k: sum(x[i][k] for x in X) / sum(x[2][k] for x in X); w = [m(L, 0, 2 + k) for k in range(5)]; al = lambda X: sum(x[0][0] + x[0][1] for x in X) / sum(x[2][0] + x[2][1] for x in X)
            return dict(fcfs=m(F, 0, 0), order=m(L, 0, 0), gain=m(F, 0, 0) - m(L, 0, 0), predicted=sum((sum(S[:k + 1]) - sum(Q[:k + 1])) * (w[k + 1] - w[k]) for k in range(4)), all_fcfs=al(F), all_order=al(L), fewer_give_up=m(F, 1, 0) - m(L, 1, 0), predicted_fewer=(m(F, 0, 0) - m(L, 0, 0)) / 300)
        b = random.Random(1); v = z(F, L); B = [z(b.choices(F, k=n), b.choices(L, k=n)) for _ in range(200)]
        for k, f in (("difference_ci", lambda x: x["gain"] - x["predicted"]), ("total_ci", lambda x: x["all_order"] - x["all_fcfs"])): d = sorted(map(f, B)); v[k] = [d[5], d[194]]
        out[name] = v; print(name, {k: [round(y, 2) for y in x] if isinstance(x, list) else round(x, 3) for k, x in v.items()}, flush=True)
    return out

def enumerate_orders(cases):
    """The rule gives waits until help that are at least as equal as under every other order (majorisation), and the smallest maximum."""
    r = random.Random(4); orders = strict = 0
    for _ in range(cases):
        n = r.randint(2, 6); a = [r.randint(0, 40) for _ in range(n)]; d = [r.randint(0, 60) for _ in range(n)]; T, t = [], 0
        for k in range(n): t = max(t + r.randint(1, 15), sorted(a)[k]); T.append(t)
        free = set(range(n)); rule = []
        for t in T: i = min((i for i in free if a[i] <= t), key=lambda i: (a[i] - d[i], a[i], i)); free.remove(i); rule.append(t - a[i] + d[i])
        R = sorted(rule, reverse=True)
        for p in itertools.permutations(range(n)):
            if any(a[i] > t for i, t in zip(p, T)): continue
            X = sorted((t - a[i] + d[i] for i, t in zip(p, T)), reverse=True); orders += 1; assert sum(X) == sum(R) and all(sum(R[:k]) <= sum(X[:k]) for k in range(1, n + 1)), (a, d, T, p); strict += X != R
    return dict(cases=cases, orders=orders, orders_less_equal=strict)

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3000; out = dict(orders=enumerate_orders(3000)); print(out["orders"], flush=True)
    c, mu, p, s, f = 3, 1.0, .1, .8, .1; q = p * s + (1 - p) * f; out["chain"] = []
    for rho, theta, N in ((.7, 0.0, 45), (1.5, .3, 40), (3.0, .5, 40)):
        w1, w2, _ = chain(c, rho * c * mu, mu, theta, q, N); _, _, wf = chain(c, rho * c * mu, mu, theta, 1 - 1e-12, N); danger = s * w1 + (1 - s) * w2; mean = q * w1 + (1 - q) * w2
        row = dict(load=rho, giving_up=theta, wait_1=w1, wait_2=w2, fcfs=wf, mean=mean, ratio=danger / wf, formula=(1 - rho * s) / (1 - rho * q) if not theta else None, gain=wf - danger, gain_formula=(s - q) * (w2 - w1)); out["chain"].append(row); print({k: round(v, 7) if v is not None else None for k, v in row.items()}, flush=True)
    out["shapes"] = shapes(n); save("e29_proofs", dict(trials=n, **out))
