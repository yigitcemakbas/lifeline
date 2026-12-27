"""Changed ordering rules, strategic callers, uneven arrivals, and wrong capacity figures, on the gateway's own Line.

Nothing here is part of the gateway. Each variant overrides only the sort key or the choice of the next call."""
from gateway_des import *

@dataclass(frozen=True)
class V:
    name: str = "current"
    head: float | None = None     # everyday calls join level 4, treated as if they had arrived this much later (s)
    demote: float | None = None   # a silent caller who gives no other sign is treated as everyday after this long (s)
    floor: float = 0.0            # share of the connections below level 3 that goes to everyday calls
    sign_danger: float = 0.0      # share of silent callers in danger (or hurt) who show a sign, such as calling again
    sign_everyday: float = 0.0    # the same for silent everyday callers

class VLine(Line):
    def __init__(self, v, **k):
        super().__init__(**k); self.v, self.signed, self.late, self.low, self.credit = v, set(), set(), [], 0.0
    def _rank(self, c):
        super()._rank(c); p, v = self.callers[c.caller], self.v
        silent = p.answered_t is None and c.level == 4
        everyday = c.level == 5 or (silent and v.demote is not None and c.caller in self.late and c.caller not in self.signed)
        if v.head is not None and everyday: key = (4, True, p.since + v.head)
        elif everyday: key = (5, True, p.since)
        else: key = c.key
        if key != c.key or v.floor: c.key = key; heapq.heappush(self.low if v.floor and key[0] == 5 else self._heaps[c.station], (key, next(self._seq), c.id))
    def _top(self, h):
        while h:
            k, _, i = h[0]; c = self.calls.get(i)
            if c is not None and c.state == "waiting" and c.key == k: return h[0]
            heapq.heappop(h)
        return None
    def _pump(self, station, now):
        if not self.v.floor: return super()._pump(station, now)
        out, main, used = [], self._heaps.setdefault(station, []), self.in_use.setdefault(station, set())
        while self.free(station) > 0:
            a, b = self._top(main), self._top(self.low)
            if a is None and b is None: break
            pick = main if b is None else self.low if a is None else main
            if a and b and a[0][0] == 4:
                self.credit += self.v.floor
                if self.credit >= 1: self.credit -= 1; pick = self.low
            _, _, i = heapq.heappop(pick); c = self.calls[i]; c.state, c.connected = "connected", now; used.add(i); out.append(Connect(i))
        return out

# ---- arrivals: offered load as a function of time (s), sampled by thinning
def shape(kind):
    e = math.exp
    return {"constant": lambda t: 1.5,
            "surge": lambda t: .6 + (4.4 * e(-(t - 600) / 1200) if t >= 600 else 0),
            "sharp": lambda t: .6 + (9.4 * e(-(t - 600) / 600) if t >= 600 else 0),
            "double": lambda t: .6 + (4.4 * e(-(t - 600) / 900) if t >= 600 else 0) + (4.4 * e(-(t - 2700) / 900) if t >= 2700 else 0),
            "outage": lambda t: .6 + (4.4 * e(-(t - 600) / 1200) if t >= 600 else 0)}[kind]
import math
PEAK = dict(constant=1.5, surge=5.0, sharp=10.0, double=6.0, outage=5.0)
def arrivals(p, seed, kind="constant"):
    if kind == "constant" and p.load != 1.5: return trace(p, seed)
    r = random.Random(seed); f, top = shape(kind), PEAK[kind]; big = trace(replace(p, load=top), seed)
    return big if kind == "constant" else [c for c in big if r.random() < f(c["t"]) / top]

HONEST, SILENT, BARE, LIE = range(4)
@dataclass(frozen=True)
class S:
    """What everyday callers who see the question do with it, and how the reader fails."""
    mix: tuple = (1.0, 0.0, 0.0, 0.0)  # answer truthfully, stay silent, send only "1", describe an invented danger
    miss: str = "injured"               # where a danger that was read as none ends up: injured (3), unclear (4), everyday (5)
    actual: int | None = None           # channels that really exist, if the figure given to the gateway is wrong
    adapt: bool = False                 # correct the figure from refusals
    outage: tuple | None = None         # (start, end, share of channels left)
    fakes: tuple | None = None          # (start, end, calls per second, 'worded' or 'bare'): invented dangers from many identities
    redial: float = 0.0                 # share of everyday callers who hang up and call again every 20 s

def play(p, calls, v=V(), s=S(), seed=0, policy="lifeline"):
    calls = [dict(c, fake=False) for c in calls]; r = random.Random(seed ^ 0x77)
    if s.fakes:
        a, b, rate, how = s.fakes; t = a
        while (t := t + r.expovariate(rate)) < b:
            calls.append(dict(t=t, cls="fake", hold=r.expovariate(1 / p.hold), patience=r.expovariate(1 / p.patience), delay=5.0, u=[r.random() for _ in range(6)], rs=r.random(), fake=True))
    known = {f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"} if policy != "fcfs" else {}
    line = VLine(v, default_channels=p.channels, known_lines=known); q, n = [], itertools.count()
    push = lambda t, kind, i, x=None: heapq.heappush(q, (t, next(n), kind, i, x))
    wait, sees, plan, cur, live, blocked, last_block = [None] * len(calls), [], [], {}, 0, 0, -1e9
    for i, c in enumerate(calls):
        push(c["t"], "arrive", i); see = c["u"][0] < p.respond or c["fake"]; sees.append(see); k = SILENT
        if see: k = HONEST
        if see and c["cls"] == "everyday":
            x, k = c["rs"] * sum(s.mix), 0
            while x >= s.mix[k] and k < 3: x -= s.mix[k]; k += 1
        if c["fake"]: k = LIE if s.fakes[3] == "worded" else BARE
        plan.append(k)
    if s.outage: push(s.outage[0], "cut", 0, s.outage[2]); push(s.outage[1], "cut", 0, 1.0)
    if s.adapt: push(30, "probe", 0)
    real = lambda: s.actual if s.actual is not None else 10 ** 9
    def carry(ds, now):
        nonlocal live, blocked, last_block
        todo = list(ds)
        while todo:
            d = todo.pop(0)
            if isinstance(d, Connect):
                i = int(d.call[1:].split("_")[0]); c = calls[i]
                if live >= real():
                    blocked += 1; last_block = now
                    if s.adapt: line.channels["S"] = live
                    todo += line.end(d.call, now, completed=False); push(now + r.expovariate(1 / p.redial), "again", i); continue
                live += 1; wait[i] = now - c["t"]; push(now + c["hold"], "end", i, d.call)
            elif isinstance(d, Ask):
                i = int(d.call[1:].split("_")[0]); c = calls[i]
                if policy != "fcfs" and c["cls"] != "registered" and plan[i] != SILENT: push(now + c["delay"], "answer", i)
            elif isinstance(d, Read):
                i = int(d.caller[1:]); push(now + p.ai, "read", i, d.revision)
    def request(i, now, k=0): cur[i] = f"c{i}_{k}"; carry(line.request(cur[i], f"n{i}", "S", now, emergency=False), now)
    waiting = lambda i: line.calls[cur[i]].state == "waiting"
    while q:
        now, _, kind, i, x = heapq.heappop(q); c = calls[i]; who = f"n{i}"
        if kind == "arrive":
            request(i, now)
            if wait[i] is None:
                push(now + c["patience"], "leave", i)
                if plan[i] == SILENT and c["cls"] != "registered":
                    if v.demote is not None: push(now + v.demote, "late", i)
                    if c["u"][5] < (v.sign_everyday if c["cls"] == "everyday" else v.sign_danger): push(now + r.expovariate(1 / 45), "sign", i)
                if c["cls"] == "everyday" and c["u"][1] < s.redial: push(now + 20, "redial", i, 1)
        elif kind == "leave": c["gone"] = True; carry(line.leave(cur[i], now), now)
        elif kind == "end": live -= 1; carry(line.end(x, now), now)
        elif kind == "again" and not c.get("gone"): request(i, now, next(n))
        elif kind == "redial" and not c.get("gone") and wait[i] is None:
            line.leave(cur[i], now); request(i, now, next(n)); push(now + 20, "redial", i)
        elif kind in ("late", "sign") and wait[i] is None and not c.get("gone"):
            (line.late if kind == "late" else line.signed).add(who)
            if waiting(i): line._rank(line.calls[cur[i]])
        elif kind == "cut": line.channels["S"] = round(p.channels * x); carry(line._pump("S", now), now)
        elif kind == "probe":
            if now - last_block >= 30 and len(line.in_use.get("S", ())) >= line.channels.get("S", p.channels): carry(line.set_channels("S", line.channels.get("S", p.channels) + 1, now), now)
            if now < p.minutes * 60: push(now + 30, "probe", 0)
        elif kind == "answer" and waiting(i):
            k = plan[i]; truth = {"danger": 1, "injured": 2, "everyday": 3, "fake": 1}[c["cls"]]
            if k in (BARE, LIE): truth = 1
            missed = c["cls"] == "danger" and c["u"][4] >= p.sens
            words = k == LIE or (k == HONEST and c["u"][3] < p.words)
            text = "said so" if words and missed and s.miss == "everyday" else f"{truth} said so" if words else str(truth)
            carry(line.answer(who, text, now), now)
        elif kind == "read" and waiting(i):
            hurt = c["cls"] in ("danger", "injured")
            if c["cls"] == "danger":
                risk = "yes" if c["u"][4] < p.sens else "no" if s.miss != "injured" else ("unclear" if c["u"][5] < .5 else "no")
                if risk != "yes" and s.miss != "injured": hurt = False
            else: risk = "yes" if plan[i] == LIE or c["u"][4] < p.false_alarm else "no"
            line.read(who, x, Reading(id="x", life_at_risk=risk, injured_or_ill=hurt, quote="", summary="x"), now)
    rows = [(c["cls"], plan[i], wait[i] if wait[i] is not None else c["patience"], wait[i] is not None, c["cls"] == "everyday" and c["u"][1] < s.redial) for i, c in enumerate(calls)]
    return rows, dict(blocked=blocked, calls=len(calls))

def groups(rows):
    g = {}
    for cls, k, w, ok, rd in rows:
        keys = [cls]
        if cls in ("danger", "injured"): keys.append(f"{cls}|{'silent' if k == SILENT else 'answered'}")
        if cls == "everyday": keys += [f"everyday|{('honest', 'silent', 'bare', 'lie')[k]}", f"everyday|{'redials' if rd else 'stays'}"]
        for x in keys: g.setdefault(x, []).append((w, ok))
    return g
def collect(trials):
    out = {}
    for k in sorted({k for t in trials for k in t}):
        rows = [t[k] for t in trials if k in t]; flat = [x for r in rows for x in r]
        mean = lambda ts: st.fmean(w for r in ts for w, _ in r)
        out[k] = dict(n=len(flat), wait=mean(rows), wait_ci=boot(rows, mean, 300), connected=st.fmean(ok for _, ok in flat), within60=st.fmean(ok and w <= 60 for w, ok in flat))
    return out
