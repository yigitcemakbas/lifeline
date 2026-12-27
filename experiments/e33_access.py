"""E33: the radio station restricts calls but lets most text messages through, as LTE and 5G allow. Every attempt to call succeeds with
a small probability, every attempt to send a text with a higher one, and unsuccessful attempts are repeated after 15 seconds on average.
"lifeline" asks once the call has arrived. "text" lets a share of the users who would answer know the number of Lifeline: they
send the text at the same time as the first attempt to call, so that their place exists before the call. The wait is counted from the first
attempt. The ordering code of the gateway is used. Usage: python e33_access.py [trials]"""
from gateway_des import *
import multiprocessing as mp
CALLS, TEXT, RETRY = (1.0, .3, .1, .05, .02), .7, 15.0          # the station lets 70% of the texts through
WAYS = {"fcfs": None, "lifeline": 0.0, "text 50%": .5, "text": 1.0}
def go(p, calls, knows):
    """The wait of every call from its first attempt, and whether it was connected."""
    line = Line(default_channels=p.channels, known_lines={f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"} if knows is not None else {})
    q, n = [], itertools.count(); push = lambda t, k, i, x=None: heapq.heappush(q, (t, next(n), k, i, x)); wait = [None] * len(calls); state = {}
    for i, c in enumerate(calls):
        asks = knows is not None and c["cls"] != "registered" and c["u"][0] < p.respond
        c["first"] = asks and c["know"] < knows; c["later"] = asks and not c["first"]
        if c["pre"] < c["patience"]: push(c["t"] + c["pre"], "arrive", i)
        if c["first"] and c["sent"] < c["patience"]: push(c["t"] + c["sent"], "answer", i)
        push(c["t"] + c["patience"], "leave", i)
    def carry(ds, now):
        for d in ds:
            if isinstance(d, Connect): i = int(d.call[1:]); wait[i] = now - calls[i]["t"]; push(now + calls[i]["hold"], "end", i)
            elif isinstance(d, Read): push(now + p.ai, "read", int(d.caller[1:]), d.revision)
            elif calls[int(d.call[1:])]["later"]: i = int(d.call[1:]); push(now + calls[i]["delay"] + calls[i]["back"], "answer", i)
    while q:
        now, _, k, i, x = heapq.heappop(q); c = calls[i]; cid, who = f"c{i}", f"n{i}"; lied = c["cls"] == "everyday" and c["u"][2] < p.lie
        if k == "arrive": state[i] = 1; carry(line.request(cid, who, "S", now), now)
        elif k == "leave": carry(line.leave(cid, now), now)
        elif k == "end": carry(line.end(cid, now), now)
        elif k == "answer" and (i not in state or line.calls[cid].state == "waiting"):
            truth = 1 if lied else {"danger": 1, "injured": 2, "everyday": 3}[c["cls"]]
            carry(line.answer(who, f"{truth} said so" if c["u"][3] < p.words else str(truth), now), now)
        elif k == "read" and (i not in state or line.calls[cid].state == "waiting"):
            risk = ("yes" if c["u"][4] < p.sens else "unclear" if c["u"][5] < .5 else "no") if c["cls"] == "danger" else "yes" if lied or c["u"][4] < p.false_alarm else "no"
            line.read(who, x, Reading(id="x", life_at_risk=risk, injured_or_ill=c["cls"] in ("danger", "injured"), quote="", summary="x"), now)
    return wait
def one(a):
    v, seed = a; p = P(); r = random.Random(seed ^ 0x33); calls = trace(p, seed)
    def until(g):
        t = 0.0
        while r.random() >= g: t += r.expovariate(1 / RETRY)
        return t
    for c in calls: c["pre"], c["sent"], c["back"], c["know"] = until(v), until(max(v, TEXT)), until(max(v, TEXT)), r.random()
    out = {}
    for name, knows in WAYS.items():
        w = go(p, calls, knows); out[name] = {k: [(x if x is not None else c["patience"], x is not None, min(c["pre"], c["patience"])) for c, x in zip(calls, w) if c["cls"] == k] for k in CLASSES}
    return a, out
if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; acc, res = {}, {}
    with mp.Pool(6) as pool:
        for (v, _), o in pool.imap(one, [(v, 33000 + s) for v in CALLS for s in range(n)]): acc.setdefault(v, []).append(o)
    for v in CALLS:
        for w in WAYS:
            for k in ("danger", "everyday"):
                R = [o[w][k] for o in acc[v] if o[w][k]]; m = lambda i: (lambda rs: st.fmean(x[i] for r in rs for x in r))
                res[f"{v}|{w}|{k}"] = dict(wait=m(0)(R), wait_ci=boot(R, m(0), 300), connected=m(1)(R), before=m(2)(R))
        print(v, {k.split("|", 1)[1]: (round(z["wait"]), [round(x) for x in z["wait_ci"]], round(z["connected"], 3), round(z["before"])) for k, z in res.items() if k.startswith(f"{v}|") and k.endswith("danger")}, flush=True)
    save("e33_access", dict(trials=n, text=TEXT, retry=RETRY, res=res))
