"""E9: remedies for the advantage of silence, strategic callers, misreadings that end last, uneven arrivals, and wrong
capacity figures. Usage: python e9_variants.py <trials> <parts...>"""
from variants import *
import multiprocessing as mp
B = P(); base = (.98, 0, 0, .02)
VS = [V("current"), *[V(f"head {h}", head=h) for h in (0, 60, 300, 600, 1200)],
      V("demote 60", demote=60), V("demote 180", demote=180), V("demote 60 signs", demote=60, sign_danger=.5, sign_everyday=.15), V("demote 0 signs", demote=0, sign_danger=.5, sign_everyday=.15),
      V("demote 0 copied", demote=0, sign_danger=.5, sign_everyday=1.0), *[V(f"floor {f}", floor=f) for f in (.1, .25, .5, .75)]]
EQ = [V("current"), V("head 0", head=0), V("head 300", head=300), V("floor 0.5", floor=.5), V("demote 0 signs", demote=0, sign_danger=.5, sign_everyday=.15), V("demote 0 copied", demote=0, sign_danger=.5, sign_everyday=1.0)]
J = lambda key, p=B, v=V(), s=S(mix=base), pol="lifeline", kind="constant": (key, p, v, s, pol, kind)
PARTS = {
 "remedies": [J(f"{l}|{v.name}", replace(B, load=l), v) for l in (1.5, 3.0) for v in VS],
 "honesty": [J(f"{v.name}|{h}", v=v, s=S(mix=(h, 1 - h, 0, 0))) for v in EQ for h in (.02, .25, .5, .75, .98)],
 "redial": [J(f"{g}", s=S(mix=base, redial=g)) for g in (.1, .3, .6)],
 "fakes": [J(f"{how}|{y}|{pol}", s=S(mix=base, fakes=(0, 3600, .5 * y, how) if y else None), pol=pol) for how in ("worded", "bare") for y in (0, .05, .1, .2, .5) for pol in ("lifeline", "fcfs")],
 "pessimistic": [J(f"{m}|{x}", replace(B, sens=x), s=S(mix=base, miss=m)) for m in ("injured", "unclear", "everyday") for x in (.5, .7, .8, .9, .95, 1.0)],
 "bursts": [J(f"{k}|{pol}", s=S(mix=base, outage=(600, 1800, .5) if k == "outage" else None), pol=pol, kind=k) for k in ("constant", "surge", "sharp", "double", "outage") for pol in ("lifeline", "identity", "fcfs")],
 "capacity": [J(f"{c}|{a}", replace(B, channels=c, load=1.5 * 60 / c), s=S(mix=base, actual=60, adapt=a)) for a in (False, True) for c in (40, 50, 60, 70, 80, 120)],
}
def one(a):
    part, (key, p, v, s, pol, kind), seed = a
    rows, info = play(p, arrivals(p, seed, kind), v, s, seed, "lifeline" if pol == "identity" else pol) if pol != "identity" else play(replace(p, respond=0), arrivals(p, seed, kind), v, s, seed)
    return part, key, seed, groups(rows), info
def learn(a):
    """Everyday callers who see the question move, round by round, to whatever connected people like them soonest."""
    v, cost, pay = a; mix = [.94, .02, .02, .02]; hist = []
    for rd in range(24):
        gs = [groups(play(B, trace(B, 5000 + 100 * rd + k), v, S(mix=tuple(mix)), rd * 100 + k)[0]) for k in range(6)]; m = collect(gs)
        w = [m.get(f"everyday|{x}", {}).get("wait") for x in ("honest", "silent", "bare", "lie")]; w[1] = m["everyday|silent"]["wait"]
        hist.append(dict(mix=list(mix), waits=w, danger=m["danger"]["wait"], danger_silent=m["danger|silent"]["wait"], danger_answered=m["danger|answered"]["wait"], everyday=m["everyday"]["wait"]))
        u = [-(x + c) / 60 for x, c in zip(w, (0, 0, cost, cost))]; top = max(u); q = [math.exp(x - top) for x in u]; z = sum(q)
        mix = [max(.02, .7 * a_ + .3 * b / z) for a_, b in zip(mix, q)]; mix = [x / sum(mix) for x in mix]
    return f"{v.name}|{cost}", hist
if __name__ == "__main__":
    n = int(sys.argv[1]); parts = sys.argv[2:]
    with mp.Pool(6) as pool:
        if "learning" in parts:
            save("e9_learning", dict(pool.imap(learn, [(v, c, 0) for v in (V("current"), V("head 0", head=0), V("floor 0.5", floor=.5)) for c in (0, 300, 900)]))); parts.remove("learning"); print("learning done", flush=True)
        for q in parts:
            got = {}
            for part, key, seed, g, info in pool.imap_unordered(one, [(q, j, 1000 + s) for s in range(n) for j in PARTS[q]], 4): got.setdefault(key, {})[seed] = (g, info)
            save("e9_" + q, {j[0]: dict(trials=n, groups=collect([got[j[0]][s][0] for s in sorted(got[j[0]])]), blocked=st.fmean(x[1]["blocked"] for x in got[j[0]].values()), calls=st.fmean(x[1]["calls"] for x in got[j[0]].values())) for j in PARTS[q]}); print(q, "done", flush=True)
