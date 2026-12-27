"""E35: several unfavourable assumptions at the same time, which E3 and E9 change one by one. In E3, every written answer also contains
the correct digit. Here the digit is missing or wrong, the words are read as badly as the messages from Haiti (E14), fewer users answer,
more of them lie, and the users in danger call in the first minutes of a surge. The ordering code of the gateway is used.
Usage: python e35_unfavourable.py [trials]"""
from gateway_des import *
import multiprocessing as mp
# Of 21 messages from Haiti about rubble or trapped people, 10 were read as a danger, 6 as an injury or a lack, 2 as unclear, 3 as harmless.
HAITI = ((10 / 21, "yes", True), (16 / 21, "no", True), (18 / 21, "unclear", False), (1.0, "no", False))
BAD = dict(respond=.4, haiti=True, lie=.1, wrong=.2)
SET = {"base": {}, "words only": dict(form="words"), "digit only": dict(form="digit"), "words only, Haiti": dict(form="words", haiti=True), "all": BAD, "all, words only": BAD | dict(form="words"),
       "all, load 3": BAD | dict(load=3.0), "all, 50% dial": BAD | dict(dial=.5), "all, 90% dial": BAD | dict(dial=.9), "surge": dict(surge=True), "surge, early": dict(surge=True, early=True), "all, surge, early": BAD | dict(surge=True, early=True)}
def arrivals(g, seed):
    """As in E3. In a surge, the load is 3 for 20 minutes and .7 afterwards; "early" lets 30% of the calls of the first 5 minutes concern a danger, and 2% later."""
    r = random.Random(seed); t, out, p = 0.0, [], P(load=g.get("load", 1.5))
    while True:
        t += r.expovariate((3.0 if g.get("surge") else p.load) * p.channels / p.hold)
        if t > p.minutes * 60: return p, out
        if g.get("surge") and t >= 1200 and r.random() > .7 / 3: continue
        d = (.3 if t < 300 else .02) if g.get("early") else p.danger; u = r.random()
        cls = "danger" if u < d else "injured" if u < d + p.injured else "registered" if u < d + p.injured + p.registered else "everyday"
        out.append(dict(t=t, cls=cls, hold=r.expovariate(1 / p.hold), patience=r.expovariate(1 / p.patience), delay=r.expovariate(1 / p.delay), u=[r.random() for _ in range(9)]))
def go(g, p, calls, policy):
    line = Line(default_channels=p.channels, known_lines={f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"} if policy != "fcfs" else {})
    q, n = [], itertools.count(); push = lambda t, k, i, x=None: heapq.heappush(q, (t, next(n), k, i, x)); wait = [None] * len(calls); form = g.get("form", "both")
    for i, c in enumerate(calls): push(c["t"], "arrive", i)
    def carry(ds, now):
        for d in ds:
            i = int((d.caller if isinstance(d, Read) else d.call)[1:]); c = calls[i]
            if isinstance(d, Connect): wait[i] = now - c["t"]; push(now + c["hold"], "end", i)
            elif isinstance(d, Read): push(now + p.ai, "read", i, d.revision)
            elif policy == "lifeline" and c["cls"] != "registered" and c["u"][0] < g.get("respond", p.respond): push(now + c["delay"], "answer", i)
    while q:
        now, _, k, i, x = heapq.heappop(q); c = calls[i]; cid, who = f"c{i}", f"n{i}"; lied = c["cls"] == "everyday" and c["u"][2] < g.get("lie", p.lie)
        if k == "arrive":
            dials = policy != "fcfs" and "dial" in g and c["u"][1] < (g["dial"] if c["cls"] == "danger" else .05)
            carry(line.request(cid, who, "S", now, emergency=dials), now); push(now + c["patience"], "leave", i)
        elif k == "leave": carry(line.leave(cid, now), now)
        elif k == "end": carry(line.end(cid, now), now)
        elif k == "answer" and line.calls[cid].state == "waiting":
            digit = 1 if lied else {"danger": 1, "injured": 2, "everyday": 3}[c["cls"]]
            if c["u"][7] < g.get("wrong", 0): digit = [z for z in (1, 2, 3) if z != digit][c["u"][8] < .5]
            words = form == "words" or form == "both" and c["u"][3] < p.words
            carry(line.answer(who, "said so" if form == "words" else f"{digit} said so" if words else str(digit), now), now)
        elif k == "read" and line.calls[cid].state == "waiting":
            risk, hurt = "yes" if lied or c["u"][4] < p.false_alarm else "no", c["cls"] == "injured"
            if c["cls"] == "danger": risk, hurt = next((a, b) for z, a, b in HAITI if c["u"][4] <= z) if g.get("haiti") else ("yes" if c["u"][4] < p.sens else "unclear" if c["u"][5] < .5 else "no", True)
            line.read(who, x, Reading(id="x", life_at_risk=risk, injured_or_ill=hurt, quote="", summary="x"), now)
    return wait
def one(a):
    k, seed = a; p, calls = arrivals(SET[k], seed); out = {}
    for pol in ("lifeline", "number", "fcfs"):
        w = go(SET[k], p, calls, pol); out[pol] = {c: [(x if x is not None else z["patience"], x is not None) for z, x in zip(calls, w) if z["cls"] == c] for c in ("danger", "everyday")}
    return k, out
if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; acc, res = {}, {}
    with mp.Pool(6) as pool:
        for k, o in pool.imap(one, [(k, 35000 + s) for k in SET for s in range(n)]): acc.setdefault(k, []).append(o)
    for k in SET:
        for pol in ("lifeline", "number", "fcfs"): res[f"{k}|{pol}"] = {c: summary(acc[k], pol, c) for c in ("danger", "everyday")}
        print(k, {pol: (round((z := res[f"{k}|{pol}"]["danger"])["wait"]), [round(x) for x in z["wait_ci"]], round(z["connected"], 3)) for pol in ("lifeline", "number", "fcfs")}, flush=True)
    save("e35_unfavourable", dict(trials=n, settings=SET, res=res))
