"""Discrete-event simulation around the gateway's own ordering code (lifeline.line.core.Line).

Every call is a separate caller of a hidden class; the gateway sees only what a real caller would
reveal. The same random trace is replayed under every policy (common random numbers)."""
from common import *
import heapq, itertools
from dataclasses import dataclass, replace, asdict
from lifeline.line.core import Line, Connect, Ask, Read
from lifeline.line.priority import Reading
from lifeline.models import SourceRole
CLASSES = ("danger", "injured", "registered", "everyday")

@dataclass(frozen=True)
class P:
    channels: int = 60
    load: float = 1.5          # offered traffic / channels
    hold: float = 180.0        # mean call length, s (the simulator's HOLDING_MIN)
    minutes: float = 60.0      # arrivals last this long
    patience: float = 1200.0   # mean time a caller keeps trying, s
    danger: float = .05
    injured: float = .10
    registered: float = .02
    respond: float = .6        # share of callers who answer the question
    respond_everyday: float | None = None  # if everyday callers answer less (or more) often
    delay: float = 25.0        # mean time to answer, s
    ai: float = 3.0            # time to read an answer, s
    words: float = .8          # share of answers that contain words
    sens: float = .95          # danger described and read as danger
    false_alarm: float = .03   # no danger, read as danger
    lie: float = .02           # everyday callers who claim danger, convincingly
    emergency: float = 0.0     # share of callers in danger who dial an emergency number
    emergency_others: float = 0.0  # share of all other callers who dial it
    redial: float = 15.0       # mean time between attempts without a gateway, s

def trace(p, seed):
    r = random.Random(seed); t, out = 0.0, []
    rate = p.load * p.channels / p.hold
    while True:
        t += r.expovariate(rate)
        if t > p.minutes * 60: return out
        u = r.random()
        cls = "danger" if u < p.danger else "injured" if u < p.danger + p.injured else \
              "registered" if u < p.danger + p.injured + p.registered else "everyday"
        out.append(dict(t=t, cls=cls, hold=r.expovariate(1 / p.hold), patience=r.expovariate(1 / p.patience),
                        delay=r.expovariate(1 / p.delay), u=[r.random() for _ in range(6)], rs=r.random()))

def through_line(p, calls, policy, distances=None, cells=None):
    known = {f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"} if policy != "fcfs" else {}
    line = Line(default_channels=p.channels, known_lines=known)
    if distances: line.set_distances(distances)
    q, n = [], itertools.count()
    push = lambda t, kind, i, x=None: heapq.heappush(q, (t, next(n), kind, i, x))
    for i, c in enumerate(calls): push(c["t"], "arrive", i)
    wait = [None] * len(calls)
    def carry(ds, now):
        for d in ds:
            i = int(d.call[1:]) if not isinstance(d, Read) else int(d.caller[1:])
            c = calls[i]
            if isinstance(d, Connect):
                wait[i] = now - c["t"]; push(now + c["hold"], "end", i)
            elif isinstance(d, Ask) and policy in ("lifeline", "oracle"):
                if c["cls"] == "registered": continue  # known in advance, answers nothing
                if policy == "oracle": push(now, "answer", i)
                elif c["u"][0] < (p.respond_everyday if c["cls"] == "everyday" and p.respond_everyday is not None else p.respond): push(now + c["delay"], "answer", i)
            elif isinstance(d, Read):
                push(now + (0 if policy == "oracle" else p.ai), "read", i, (d.revision, d.words))
    while q:
        now, _, kind, i, x = heapq.heappop(q); c = calls[i]; k, who = f"c{i}", f"n{i}"
        if kind == "arrive":
            em = c["cls"] == "danger" if policy == "oracle" else policy != "fcfs" and c["u"][1] < (p.emergency if c["cls"] == "danger" else p.emergency_others)
            carry(line.request(k, who, "S", now, emergency=em, cell=cells[i] if cells else ""), now); push(now + c["patience"], "leave", i)
        elif kind == "leave": carry(line.leave(k, now), now)
        elif kind == "end": carry(line.end(k, now), now)
        elif kind == "answer" and line.calls[k].state == "waiting":
            truth = {"danger": 1, "injured": 2, "everyday": 3}[c["cls"]]
            if c["cls"] == "everyday" and c["u"][2] < p.lie and policy != "oracle": truth = 1
            if policy == "oracle": text = f"{truth} said so"
            else: text = f"{truth} said so" if c["u"][3] < p.words else str(truth)
            carry(line.answer(who, text, now), now)
        elif kind == "read" and line.calls[k].state == "waiting":
            lied = c["cls"] == "everyday" and c["u"][2] < p.lie
            if policy == "oracle": risk = "yes" if c["cls"] == "danger" else "no"
            elif c["cls"] == "danger": risk = "yes" if c["u"][4] < p.sens else ("unclear" if c["u"][5] < .5 else "no")
            else: risk = "yes" if lied or c["u"][4] < p.false_alarm else "no"
            line.read(who, x[0], Reading(id="x", life_at_risk=risk, injured_or_ill=c["cls"] in ("danger", "injured"), quote="", summary="x"), now)
    return wait

def redialling(p, calls, seed):
    """No gateway: a blocked call is refused, and the caller dials again until patience runs out."""
    r = random.Random(seed ^ 0x5bd1); q, n, busy = [], itertools.count(), 0
    for i, c in enumerate(calls): heapq.heappush(q, (c["t"], next(n), "try", i))
    wait = [None] * len(calls)
    while q:
        now, _, kind, i = heapq.heappop(q); c = calls[i]
        if kind == "end": busy -= 1; continue
        if now > c["t"] + c["patience"]: continue
        if busy < p.channels:
            busy += 1; wait[i] = now - c["t"]; heapq.heappush(q, (now + c["hold"], next(n), "end", i))
        else: heapq.heappush(q, (now + r.expovariate(1 / p.redial), next(n), "try", i))
    return wait

def trial(p, seed, policies):
    calls = trace(p, seed); out = {}
    for pol in policies:
        w = redialling(p, calls, seed) if pol == "redial" else through_line(p, calls, pol)
        out[pol] = {c: [(x if x is not None else k["patience"], x is not None) for k, x in zip(calls, w) if k["cls"] == c] for c in CLASSES}
    return out

def summary(trials, pol, cls):
    rows = [t[pol][cls] for t in trials]; rows = [r for r in rows if r]
    flat = [x for r in rows for x in r]; con = [w for w, ok in flat if ok]
    mean = lambda ts: st.fmean(w for r in ts for w, _ in r)
    share = lambda ts: st.fmean(ok for r in ts for _, ok in r)
    fast = lambda ts: st.fmean(ok and w <= 60 for r in ts for w, ok in r)
    return dict(n=len(flat), wait=mean(rows), wait_ci=boot(rows, mean, 400), connected=share(rows), connected_ci=boot(rows, share, 400),
                within60=fast(rows), within60_ci=boot(rows, fast, 400), median=pct([w for w, _ in flat], .5), p90=pct([w for w, _ in flat], .9),
                wait_connected=st.fmean(con) if con else None)
ALL = ("lifeline", "identity", "fcfs", "redial", "oracle")
def study(p, policies=ALL, trials=60, base=1000):
    ts = [trial(p, base + s, policies) for s in range(trials)]
    return dict(params=asdict(p), trials=trials, res={pol: {c: summary(ts, pol, c) for c in CLASSES} for pol in policies})
