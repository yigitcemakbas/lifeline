"""E32: may a call be placed last because the language model reads it as harmless, or only if the user has confirmed this with the digit 3?
Three rules are compared on the same calls: `current` (a harmless reading is enough), `strict` (without the digit 3, the call stays among
the calls of unknown urgency), and `between` (it is placed after them, but before the calls that the digit 3 confirms).
A missed danger is read as harmless and not as an illness, which is the least favourable case. The gateway itself is not changed.
Usage: python e32_confirmed.py [trials]"""
from gateway_des import *
import multiprocessing as mp
from lifeline.line import core
from lifeline.line.priority import place as gateway_place
SHIFT = {"current": 5, "strict": 4, "between": 4.5}
def play(p, calls, rule, digits):
    def place(role, emergency, choice, *rest, **kw):
        x = gateway_place(role, emergency, choice, *rest, **kw); return replace(x, level=SHIFT[rule]) if x.level == 5 and choice != 3 else x
    core.place = place if rule in SHIFT else gateway_place
    known = {f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"} if rule != "fcfs" else {}
    line = Line(default_channels=p.channels, known_lines=known); q, n = [], itertools.count(); wait = [None] * len(calls)
    push = lambda t, kind, i, x=None: heapq.heappush(q, (t, next(n), kind, i, x))
    for i, c in enumerate(calls): push(c["t"], "arrive", i); c["digit"] = c["rs"] < digits; c["replies"] = c["u"][0] < p.respond; c["lies"] = c["cls"] == "everyday" and c["u"][2] < p.lie; c["missed"] = c["cls"] == "danger" and c["u"][4] >= p.sens
    def carry(ds, now):
        for d in ds:
            if isinstance(d, Connect): i = int(d.call[1:]); wait[i] = now - calls[i]["t"]; push(now + calls[i]["hold"], "end", i)
            elif isinstance(d, Ask):
                i = int(d.call[1:]); c = calls[i]
                if rule != "fcfs" and c["cls"] != "registered" and c["replies"]: push(now + c["delay"], "answer", i)
            elif isinstance(d, Read): push(now + p.ai, "read", int(d.caller[1:]), d.revision)
    while q:
        now, _, kind, i, x = heapq.heappop(q); c = calls[i]; k, who = f"c{i}", f"n{i}"
        if kind == "arrive": carry(line.request(k, who, "S", now), now); push(now + c["patience"], "leave", i)
        elif kind == "leave": carry(line.leave(k, now), now)
        elif kind == "end": carry(line.end(k, now), now)
        elif kind == "answer" and line.calls[k].state == "waiting":
            true = 1 if c["cls"] == "danger" or c["lies"] else 2 if c["cls"] == "injured" else 3; carry(line.answer(who, f"{true} said so" if c["digit"] else "said so", now), now)
        elif kind == "read" and line.calls[k].state == "waiting":
            risk = ("no" if c["missed"] else "yes") if c["cls"] == "danger" else "yes" if c["lies"] or c["u"][4] < p.false_alarm else "no"
            line.read(who, x, Reading(id="x", life_at_risk=risk, injured_or_ill=c["cls"] == "injured", quote="", summary="x"), now)
    core.place = gateway_place; g = {}
    def add(name, i): g.setdefault(name, []).append((wait[i] if wait[i] is not None else calls[i]["patience"], wait[i] is not None))
    for i, c in enumerate(calls):
        if c["cls"] in ("danger", "everyday", "injured"): add(c["cls"], i); add(c["cls"] + (" silent" if not c["replies"] else " with digit" if c["digit"] else " words only"), i)
        if c["cls"] == "danger" and c["replies"] and c["missed"] and not c["digit"]: add("danger missed, words only", i)
    return g
SETS = [(1.5, s, o) for s in (.95, .8, .5) for o in (1.0, .75, .5, .25, 0.0)] + [(3.0, s, o) for s in (.95, .8, .5) for o in (.5, 0.0)]
def one(a): (load, sens, o), seed = a; p = P(load=load, sens=sens); return a, {r: play(p, trace(p, 32000 + seed), r, o) for r in ("current", "strict", "between", "fcfs")}
if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; acc = {}; res = {}
    with mp.Pool(6) as pool:
        for (s, seed), g in pool.imap_unordered(one, [(s, k) for s in SETS for k in range(n)], 2): acc.setdefault(s, {})[seed] = g
    mean = lambda rs: st.fmean(w for r in rs for w, _ in r)
    for s in SETS:
        T = [acc[s][k] for k in sorted(acc[s])]; e = res["|".join(map(str, s))] = {}
        for r in ("current", "strict", "between", "fcfs"):
            e[r] = {}
            for name in sorted({k for t in T for k in t[r]}):
                rows = [t[r][name] for t in T if name in t[r]]; e[r][name] = dict(n=sum(map(len, rows)), wait=mean(rows), wait_ci=boot(rows, mean, 300), connected=st.fmean(o for x in rows for _, o in x))
        d = lambda r: (lambda rows: [mean([x[1] for x in rows]) - mean([x[0] for x in rows]), boot(rows, lambda q: mean([x[1] for x in q]) - mean([x[0] for x in q]), 300)])([(t["current"]["danger"], t[r]["danger"]) for t in T])
        e["change_for_danger"] = {r: d(r) for r in ("strict", "between")}
        print(s, "| change", {r: (round(v[0], 1), [round(x, 1) for x in v[1]]) for r, v in e["change_for_danger"].items()}, "| fcfs", round(e["fcfs"]["danger"]["wait"]))
        for name in ("danger", "danger missed, words only", "danger silent", "injured", "everyday words only", "everyday with digit", "everyday silent"):
            if name in e["current"]: print("    ", name, {r: round(e[r][name]["wait"], 1) for r in ("current", "strict", "between")}, "n", e["current"][name]["n"], flush=True)
    save("e32_confirmed", dict(trials=n, res=res))
