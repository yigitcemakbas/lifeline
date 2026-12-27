"""E4d: the statement about a backlog with all levels of the gateway, checked on its own ordering code.

Requests wait until a station returns. Users in danger are placed at level k or higher with probability S_k, all users with Q_k. If B_k is the
mean connection time of the requests at level k, users in danger are connected sum_k (S_k - Q_k)(B_(k+1) - B_k) earlier than by arrival, and
hence never later when S_k >= Q_k for every k. A danger that was described counts as a level of its own above the bare option 1."""
from common import *
import itertools
from lifeline.models import SourceRole
from lifeline.line.core import Line, Connect
WAYS = ("number", "option 1", "registered", "option 2", "silent", "option 3")        # from the highest to the lowest place
def order(ways):
    line = Line(default_channels=0, known_lines={f"p{i}": SourceRole.FACILITY for i, w in enumerate(ways) if w == "registered"}); out = []
    for i, w in enumerate(ways):
        line.request(str(i), f"p{i}", "S", float(i), emergency=w == "number")
        if w.startswith("option"): line.answer(f"p{i}", w[-1], float(i) + .5)
    t = 1e4; ds = line.set_channels("S", 1, t)
    while ds: out += [int(d.call) for d in ds if isinstance(d, Connect)]; t += 1; ds = line.end(ds[-1].call, t)
    assert len(out) == len(ways); return out
def one(danger_mix, other_mix, r, n=150, d=.1, shuffles=4):
    danger = [r.random() < d for _ in range(n)]
    if not any(danger) or all(danger): return None
    ways = [r.choices(range(6), danger_mix if x else other_mix)[0] for x in danger]; t = list(itertools.accumulate(r.expovariate(1) * (0 if r.random() < .5 else 3) for _ in range(n)))
    cnt = [ways.count(k) for k in range(6)]; B, pos = [], 0
    for k in range(6): B.append(st.fmean(t[pos:pos + cnt[k]]) if cnt[k] else (B[-1] if B else t[0])); pos += cnt[k]
    S = [sum(x and w <= k for x, w in zip(danger, ways)) / sum(danger) for k in range(6)]; Q = [sum(cnt[:k + 1]) / n for k in range(6)]
    gain = sum((S[k] - Q[k]) * (B[k + 1] - B[k]) for k in range(5)); got = []
    for _ in range(shuffles):
        p = list(range(n)); r.shuffle(p); D = [danger[i] for i in p]
        got.append(st.fmean(t) - st.fmean(t[j] for j, i in enumerate(order([WAYS[ways[i]] for i in p])) if D[i]))
    return gain, st.fmean(got), all(a >= b - 1e-12 for a, b in zip(S, Q)), st.fmean(t)
if __name__ == "__main__":
    r = random.Random(11); mix = lambda: [r.expovariate(1) ** 2 for _ in range(6)]; rows = []
    while len(rows) < 150:
        x = one(mix(), mix(), r)
        if x: rows.append(x)
    dom = [x for x in rows if x[2]]; err = [(b - a) / m for a, b, _, m in rows]
    o = dict(settings=len(rows), dominated=len(dom), smallest_measured_gain_when_dominated=min(b / m for _, b, _, m in dom), mean_error=st.fmean(err), sd_error=st.stdev(err), half=1.96 * st.stdev(err) / len(err) ** .5,
             correlation=st.correlation([a for a, *_ in rows], [b for _, b, *_ in rows]), gain_range=[min(a / m for a, _, _, m in rows), max(a / m for a, _, _, m in rows)])
    save("e4d_levels", o); print(o)
