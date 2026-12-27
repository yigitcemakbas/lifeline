"""E34: the lines of an emergency centre are full. Every caller has dialled the emergency number, so the number does not distinguish
them. "lifeline" gives the centre a line of its own, "number" treats every call to the number as a danger, as the gateway does where
such calls compete with others. A connection lasts three minutes on average, as in E3. Usage: python e34_centre.py [trials]"""
import gateway_des
from gateway_des import *
from functools import partial
import multiprocessing as mp
from lifeline.line.core import EMERGENCY
LINES = 30; BASE = P(channels=LINES, danger=.2, injured=.3, registered=0.0, emergency=1.0, emergency_others=1.0)
SET = {"base": BASE, "load 1.2": replace(BASE, load=1.2), "load 3": replace(BASE, load=3.0), "danger 5%": replace(BASE, danger=.05), "danger 40%": replace(BASE, danger=.4),
       "answer 30%": replace(BASE, respond=.3), "lies 25%": replace(BASE, lie=.25), "lies 50%": replace(BASE, lie=.5), "recognised 50%": replace(BASE, sens=.5)}
def one(a):
    k, seed = a; p = SET[k]; calls = trace(p, seed); out = {}
    for pol, own in (("lifeline", True), ("number", False), ("fcfs", False)):
        gateway_des.Line = partial(Line, channels={EMERGENCY: p.channels} if own else {})
        w = through_line(p, calls, "lifeline" if pol == "number" else pol)
        out[pol] = {c: [(x if x is not None else z["patience"], x is not None) for z, x in zip(calls, w) if z["cls"] == c] for c in ("danger", "injured", "everyday")}
        out[pol]["danger|silent"] = [(x if x is not None else z["patience"], x is not None) for z, x in zip(calls, w) if z["cls"] == "danger" and z["u"][0] >= p.respond]
    return k, out
if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; acc, res = {}, {}
    with mp.Pool(6) as pool:
        for k, o in pool.imap(one, [(k, 34000 + s) for k in SET for s in range(n)]): acc.setdefault(k, []).append(o)
    for k in SET:
        for pol in ("lifeline", "number", "fcfs"): res[f"{k}|{pol}"] = {c: summary(acc[k], pol, c) for c in ("danger", "danger|silent", "injured", "everyday")}
        print(k, {pol: {c: (round(z["wait"]), [round(x) for x in z["wait_ci"]], round(z["connected"], 3)) for c, z in res[f"{k}|{pol}"].items()} for pol in ("lifeline", "number", "fcfs")}, flush=True)
    save("e34_centre", dict(trials=n, lines=LINES, params={k: asdict(p) for k, p in SET.items()}, res=res))
