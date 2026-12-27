"""E17: the gateway finds out by itself what a station can carry (lifeline.line.room), instead of being told.

The network has a real capacity that changes with time and refuses calls beyond it. The gateway is given a figure and learns
only from the answers of the network. "told" is a gateway whose figure is corrected at the moment of every change, "fixed" does
not learn: refused users dial again. Usage: python e17_discovery.py <trials>"""
from gateway_des import *
from lifeline.line.room import Room
import multiprocessing as mp
A, Z, ANSWER = 600.0, 1800.0, .5           # outage from minute 10 to 30; the network answers a call after half a second
CASES = {"no fault": (60, "", 0), "outage": (60, "out", 0), "half fails": (60, "half", 0), **{f"stated {c}": (c, "", 0) for c in (40, 50, 70, 80, 120)},
         **{f"unreachable {int(100 * s)}%": (60, "", s) for s in (.05, .2)}}
def real(kind, t): return 60 if kind == "" or not A <= t < Z else 0 if kind == "out" else 30

def run(p, calls, case, how, seed):
    stated, kind, dead = CASES[case]; policy = "fcfs" if how == "fcfs" else "lifeline"; r = random.Random(seed ^ 0x3a1)
    known = {f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"} if policy != "fcfs" else {}
    gone = [r.random() < dead for _ in calls]                # the line that they call cannot be reached
    line = Line(default_channels=60 if how == "told" else stated, known_lines=known); q, n = [], itertools.count()
    push = lambda t, kind, i, x=None: heapq.heappush(q, (t, next(n), kind, i, x)); wait, live, refused, left = [None] * len(calls), 0, 0, set(); cur = {}
    for i, c in enumerate(calls): push(c["t"], "arrive", i); push(c["t"] + c["patience"], "leave", i)
    if how == "told" and kind: push(A, "told", 0, real(kind, A)); push(Z, "told", 0, 60)
    end = p.minutes * 60 + 3600; t = 1.0
    if how != "fixed" : push(1.0, "tick", 0)
    def carry(ds, now):
        for d in ds:
            if isinstance(d, Connect): push(now + ANSWER, "sent", int(d.call[1:].split("_")[0]), d.call)
            elif isinstance(d, Ask):
                i = int(d.call[1:].split("_")[0]); c = calls[i]
                if policy != "fcfs" and c["cls"] != "registered" and c["u"][0] < p.respond: push(now + c["delay"], "answer", i)
            elif isinstance(d, Read): push(now + p.ai, "read", int(d.caller[1:]), d.revision)
    while q:
        now, _, k, i, x = heapq.heappop(q); c = calls[i]; who = f"n{i}"
        if k == "arrive": cur[i] = f"c{i}_{next(n)}"; carry(line.request(cur[i], who, "S", now), now)
        elif k == "again" and i not in left: cur[i] = f"c{i}_{next(n)}"; carry(line.request(cur[i], who, "S", now), now)
        elif k == "leave":
            left.add(i)
            if wait[i] is None: carry(line.leave(cur[i], now), now)
        elif k == "sent" and line.calls[x].state == "connected":
            if live < real(kind, now) and not gone[i]:
                live += 1; wait[i] = now - c["t"]; push(now + c["hold"], "end", i, x)
                if how != "fixed": carry(line.taken(x, now), now)
            else:
                refused += 1
                if how == "fixed": carry(line.end(x, now, completed=False), now); push(now + r.expovariate(1 / p.redial), "again", i)
                else: carry(line.back(x, now, refused=True), now)
        elif k == "end": live -= 1; carry(line.end(x, now), now)
        elif k == "told": carry(line.set_channels("S", x, now), now)
        elif k == "tick":
            carry(line.tick(now), now)
            if now < end: push(now + 1, "tick", 0)
        elif k in ("answer", "read") and i in cur and line.calls.get(cur[i]) and line.calls[cur[i]].state == "waiting":
            lied = c["cls"] == "everyday" and c["u"][2] < p.lie
            if k == "answer":
                truth = 1 if lied else {"danger": 1, "injured": 2, "everyday": 3}[c["cls"]]; carry(line.answer(who, f"{truth} said so" if c["u"][3] < p.words else str(truth), now), now)
            else:
                risk = ("yes" if c["u"][4] < p.sens else "unclear" if c["u"][5] < .5 else "no") if c["cls"] == "danger" else "yes" if lied or c["u"][4] < p.false_alarm else "no"
                line.read(who, x, Reading(id="x", life_at_risk=risk, injured_or_ill=c["cls"] in ("danger", "injured"), quote="", summary="x"), now)
    g = {}
    for i, c in enumerate(calls):
        w = wait[i] if wait[i] is not None else c["patience"]; ok = wait[i] is not None
        if gone[i]: continue                                   # nobody can connect these, under any rule
        g.setdefault(c["cls"], []).append((w, ok))
        if kind == "out" and A <= c["t"] < Z and c["t"] + w >= Z: g.setdefault(c["cls"] + "|waiting", []).append((c["t"] + w - Z, ok))
    return g, refused
def one(a):
    case, how, seed = a; p = P(); return case, how, seed, *run(p, trace(p, seed), case, how, seed)
if __name__ == "__main__":
    n = int(sys.argv[1]); got = {}; ways = lambda c: ("told", "finds", "fixed", "fcfs") if CASES[c][1] else ("finds", "fixed", "fcfs")
    with mp.Pool(3) as pool:
        for case, how, seed, g, b in pool.imap_unordered(one, [(c, h, 1000 + s) for c in CASES for h in ways(c) for s in range(n)], 2): got.setdefault(f"{case}|{how}", {})[seed] = (g, b)
    res = {}
    for key, d in got.items():
        res[key] = dict(refused=st.fmean(b for _, b in d.values()), groups={})
        for k in sorted({k for g, _ in d.values() for k in g}):
            rows = [d[s][0][k] for s in sorted(d) if k in d[s][0]]; mean = lambda ts: st.fmean(w for r in ts for w, _ in r); flat = [z for r in rows for z in r]
            res[key]["groups"][k] = dict(n=len(flat), wait=mean(rows), wait_ci=boot(rows, mean, 300), connected=st.fmean(ok for _, ok in flat))
    save("e17_discovery", dict(trials=n, res=res))
    for c in CASES:
        for h in ways(c): r_ = res[f"{c}|{h}"]; print(f"{c:16} {h:6} refused {r_['refused']:8.0f}", {k: (round(v['wait'], 1), round(v['connected'], 3)) for k, v in r_["groups"].items() if k.split("|")[0] in ("danger", "everyday")})
