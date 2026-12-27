"""E18: how fast the language model has to be. Twenty congested stations share one reader, whose queue is the gateway's
own (AnswerReader._next). Users answer in words only and choose no option, which is the case that depends most on the model;
3 of 10 dangers contain an expression that the rules know. Usage: python e18_reader.py <trials>"""
from gateway_des import *
import multiprocessing as mp
from lifeline.line.core import danger_words
from lifeline.line.reader import AnswerReader, MAX_BATCH
STATIONS = 20
KNOWN, UNKNOWN, OTHER = "he is not breathing", "the wall came down on him and he is stuck", "I want to call my sister"
class Oldest(AnswerReader):
    def _next(self): return [d for d in self.pending.values() if d not in self.reading][:MAX_BATCH]
def play(p, seed, rate, order="gateway", options=0.0, policy="lifeline"):
    calls = [dict(c, s=s) for s in range(STATIONS) for c in trace(p, seed * 100 + s)]; q, n = [], itertools.count()
    known = {f"n{i}": SourceRole.FACILITY for i, c in enumerate(calls) if c["cls"] == "registered"} if policy == "lifeline" else {}
    line = Line(default_channels=p.channels, known_lines=known); reader = (AnswerReader if order == "gateway" else Oldest)(None, line)
    push = lambda t, kind, i, x=None: heapq.heappush(q, (t, next(n), kind, i, x)); wait = [None] * len(calls); free, lag, most = int(rate > 0), [], 0; at = {}
    for i, c in enumerate(calls): push(c["t"], "arrive", i)
    def start(now):
        nonlocal free
        while free > 0 and (b := reader._next()): free -= 1; reader.reading.update(b); push(now + MAX_BATCH / rate, "read", 0, b)
    def carry(ds, now):
        for d in ds:
            if isinstance(d, Connect): i = int(d.call[1:]); wait[i] = now - calls[i]["t"]; push(now + calls[i]["hold"], "end", i)
            elif isinstance(d, Ask):
                i = int(d.call[1:]); c = calls[i]
                if policy == "lifeline" and c["cls"] != "registered" and c["u"][0] < p.respond: push(now + c["delay"], "answer", i)
            elif isinstance(d, Read): reader.pending[d.caller] = d; at[d.caller] = now
    while q:
        now, _, kind, i, x = heapq.heappop(q); c = calls[i]
        if kind == "arrive": carry(line.request(f"c{i}", f"n{i}", f"S{c['s']}", now), now); push(now + c["patience"], "leave", i)
        elif kind == "leave": carry(line.leave(f"c{i}", now), now)
        elif kind == "end": carry(line.end(f"c{i}", now), now)
        elif kind == "answer" and line.calls[f"c{i}"].state == "waiting":
            words = (KNOWN if c["u"][2] < .3 else UNKNOWN) if c["cls"] == "danger" else "my arm hurts" if c["cls"] == "injured" else OTHER
            opt = {"danger": "1 ", "injured": "2 ", "everyday": "3 "}[c["cls"]] if c["u"][3] < options else ""
            carry(line.answer(f"n{i}", opt + words, now), now)
        elif kind == "read":
            free += 1; reader.reading.difference_update(x)
            for d in x:
                k = int(d.caller[1:]); c = calls[k]; hurt = c["cls"] in ("danger", "injured"); reader.pending.pop(d.caller, None); lag.append(now - at[d.caller])
                risk = ("yes" if c["u"][4] < p.sens else "unclear") if c["cls"] == "danger" else "yes" if c["u"][4] < p.false_alarm else "no"
                line.read(d.caller, d.revision, Reading(id="x", life_at_risk=risk, injured_or_ill=hurt, quote="", summary="x"), now)
        most = max(most, len(reader.pending)); start(now)
    end = p.minutes * 60
    return {k: [(w if w is not None else c["patience"], w is not None) for w, c in zip(wait, calls) if c["cls"] == k] for k in ("danger", "everyday")}, dict(lag=st.fmean(lag) if lag else None, most=most, asked=len(at))
def one(a): return a, play(P(), a[1], *a[0])
# answers per second that the reader can manage for all stations together, in requests of ten, one after the other
SETS = [(k, o, 0.0) for k in (.5, 1, 2, 3, 4, 5, 10) for o in ("gateway", "oldest")] + [(k, "gateway", 1.0) for k in (0, 1, 3, 5)] + [(0, "gateway", 0.0), (0, "gateway", 0.0, "fcfs")]
if __name__ == "__main__":
    n = int(sys.argv[1]); got = {}
    with mp.Pool(5) as pool:
        for (s, seed), r in pool.imap_unordered(one, [(s, 700 + t) for t in range(n) for s in SETS]): got.setdefault(s, {})[seed] = r
    res = {}
    for s in SETS:
        rows = [got[s][k] for k in sorted(got[s])]; mean = lambda ts: st.fmean(w for t in ts for w, _ in t)
        res["|".join(map(str, s))] = {k: dict(wait=mean([r[0][k] for r in rows]), ci=boot([r[0][k] for r in rows], mean, 400), connected=st.fmean(o for r in rows for _, o in r[0][k])) for k in ("danger", "everyday")} | dict(lag=st.fmean(r[1]["lag"] for r in rows) if rows[0][1]["lag"] else None, most=st.fmean(r[1]["most"] for r in rows))
        print(s, {k: round(res["|".join(map(str, s))][k]["wait"], 1) for k in ("danger", "everyday")}, res["|".join(map(str, s))]["lag"], round(res["|".join(map(str, s))]["most"]), flush=True)
    save("e18_reader", dict(trials=n, stations=STATIONS, batch=MAX_BATCH, asked_per_s=st.fmean(got[SETS[0]][k][1]["asked"] for k in got[SETS[0]]) / 3600, res=res))
