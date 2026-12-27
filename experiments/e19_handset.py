"""E19: telephones that end a held call by themselves after a fixed time. The user dials again after 20 s on average with a given
probability, and the gateway keeps the place. Without a gateway, every refused user dials again with the same probability.
Messages are counted per call: a held call needs INVITE, 100, 182 (repeated every 60 s), the question, a reminder after 30 s without
an answer, and an answer (each with its confirmation); ending it needs CANCEL, 200, 487, ACK; a refused attempt needs INVITE, 100,
503, ACK. Usage: python e19_handset.py <trials>"""
from gateway_des import *
import multiprocessing as mp
GAP = 20.0
def gateway(p, calls, limit, again, seed):
    r = random.Random(seed ^ 0x99); known = {f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"}
    line = Line(default_channels=p.channels, known_lines=known); q, n = [], itertools.count(); msgs = 0
    push = lambda t, kind, i, x=None: heapq.heappush(q, (t, next(n), kind, i, x)); wait, quit_, cur, held = [None] * len(calls), {}, {}, {}; answered = set()
    for i, c in enumerate(calls): push(c["t"], "dial", i, 0)
    def carry(ds, now):
        nonlocal msgs
        for d in ds:
            i = int((d.caller if isinstance(d, Read) else d.call.split("_")[0])[1:]); c = calls[i]
            if isinstance(d, Connect): wait[i] = now - c["t"]; msgs += int((now - held[i]) // 60); push(now + c["hold"], "end", i, d.call)
            elif isinstance(d, Ask):
                msgs += 2
                if c["cls"] != "registered" and c["u"][0] < p.respond: push(now + c["delay"], "answer", i)
                else: msgs += 2  # the reminder
            elif isinstance(d, Read): push(now + p.ai, "read", i, d.revision)
    while q:
        now, _, kind, i, x = heapq.heappop(q); c = calls[i]
        if kind == "dial" and i not in quit_ and now <= c["t"] + c["patience"]:
            cur[i] = f"c{i}_{x}"; held[i] = now; msgs += 3
            carry(line.request(cur[i], f"n{i}", "S", now), now)
            if wait[i] is None:
                if x == 0: push(c["t"] + c["patience"], "leave", i)
                if limit: push(now + limit, "drop", i, cur[i])
        elif kind == "drop" and wait[i] is None and cur[i] == x and i not in quit_:
            line.leave(x, now); msgs += 4 + int(limit // 60)  # held for exactly `limit`; a difference of times would be rounded up or down
            if r.random() < again: push(now + r.expovariate(1 / GAP), "dial", i, next(n))
            else: quit_[i] = now
        elif kind == "leave" and wait[i] is None and i not in quit_: line.leave(cur[i], now); msgs += 4
        elif kind == "end": carry(line.end(x, now), now)
        elif kind == "answer" and wait[i] is None:
            msgs += 2
            if line.calls[cur[i]].state != "waiting": push(now + 5, "answer", i) if i not in quit_ and now < c["t"] + c["patience"] else None; continue
            truth = {"danger": 1, "injured": 2, "everyday": 3}[c["cls"]]
            if c["cls"] == "everyday" and c["u"][2] < p.lie: truth = 1
            carry(line.answer(f"n{i}", f"{truth} said so" if c["u"][3] < p.words else str(truth), now), now)
        elif kind == "read":
            risk = ("yes" if c["u"][4] < p.sens else "unclear") if c["cls"] == "danger" else "yes" if (c["cls"] == "everyday" and c["u"][2] < p.lie) or c["u"][4] < p.false_alarm else "no"
            line.read(f"n{i}", x, Reading(id="x", life_at_risk=risk, injured_or_ill=c["cls"] in ("danger", "injured"), quote="", summary="x"), now)
    return wait, quit_, msgs
def without(p, calls, again, seed, gap):
    r = random.Random(seed ^ 0x5b); q, n, busy, msgs = [], itertools.count(), 0, 0; wait, quit_ = [None] * len(calls), {}
    for i, c in enumerate(calls): heapq.heappush(q, (c["t"], next(n), "try", i))
    while q:
        now, _, kind, i = heapq.heappop(q); c = calls[i]
        if kind == "end": busy -= 1; continue
        if now > c["t"] + c["patience"]: continue
        if busy < p.channels: busy += 1; wait[i] = now - c["t"]; msgs += 2; heapq.heappush(q, (now + c["hold"], next(n), "end", i)); continue
        msgs += 4
        if r.random() < again: heapq.heappush(q, (now + r.expovariate(1 / gap), next(n), "try", i))
        else: quit_[i] = now
    return wait, quit_, msgs
def one(a):
    (how, limit, again), seed = a; p = P(); calls = trace(p, seed)
    w, gone, m = gateway(p, calls, limit, again, seed) if how == "lifeline" else without(p, calls, again, seed, limit)
    return a, {k: [(x if x is not None else c["patience"], x is not None) for i, (x, c) in enumerate(zip(w, calls)) if c["cls"] == k] for k in ("danger", "everyday")}, m / len(calls)
SETS = [("lifeline", l, a) for a in (1.0, .8, .5) for l in (15, 30, 60, 120, 180, 0)] + [("without", g, a) for a in (1.0, .8, .5) for g in (15.0, 20.0)]
if __name__ == "__main__":
    n = int(sys.argv[1]); got = {}
    with mp.Pool(5) as pool:
        for (s, seed), r, m in pool.imap_unordered(one, [(s, 1000 + t) for t in range(n) for s in SETS], 4): got.setdefault(s, {})[seed] = (r, m)
    res = {}
    for s in SETS:
        rows = [got[s][k] for k in sorted(got[s])]; mean = lambda ts: st.fmean(w for t in ts for w, _ in t); share = lambda ts: st.fmean(o for t in ts for _, o in t); key = "|".join(map(str, s))
        res[key] = {k: dict(wait=mean([r[0][k] for r in rows]), ci=boot([r[0][k] for r in rows], mean, 400), connected=share([r[0][k] for r in rows]), connected_ci=boot([r[0][k] for r in rows], share, 400)) for k in ("danger", "everyday")} | dict(messages=st.fmean(r[1] for r in rows))
        print(key, {k: (round(res[key][k]["wait"]), round(100 * res[key][k]["connected"], 1)) for k in ("danger", "everyday")}, round(res[key]["messages"], 1), flush=True)
    save("e19_handset", dict(trials=n, res=res))
