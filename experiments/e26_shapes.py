"""E26: the station of E3 when call durations and patience do not follow the exponential distribution, when callers in danger are less or
more patient than others, and when several people call about the same event at once. All means stay the same. Usage: python e26_shapes.py <trials>"""
from variants import *
import multiprocessing as mp
def draw(r, kind, mean):
    if kind == "exponential": return r.expovariate(1 / mean)
    if kind == "constant": return mean
    s = {"lognormal": 1.0, "heavy": 1.5}[kind]; return mean * math.exp(r.gauss(-s * s / 2, s))
SH = {"base": {}, "hold constant": dict(hold="constant"), "hold lognormal": dict(hold="lognormal"), "hold heavy": dict(hold="heavy"), "patience constant": dict(pat="constant"), "patience lognormal": dict(pat="lognormal"), "patience heavy": dict(pat="heavy"),
      "both heavy": dict(hold="heavy", pat="heavy"), "danger half as patient": dict(danger=.5), "danger twice as patient": dict(danger=2.0), "danger calls longer": dict(long=2.0), "groups of five": dict(group=5)}
def calls(p, seed, hold="exponential", pat="exponential", danger=1.0, long=1.0, group=1):
    r = random.Random(seed ^ 0x5151); c = trace(p, seed); t = 0
    for i, x in enumerate(c):
        if group > 1: t = x["t"] if i % group == 0 else t; x["t"] = t + (i % group) * .5   # five calls within two seconds, same mean rate
        x["hold"], x["patience"] = draw(r, hold, p.hold), draw(r, pat, p.patience)
        if x["cls"] == "danger": x["patience"] *= danger; x["hold"] *= long
    return sorted(c, key=lambda x: x["t"])
def one(a):
    n, l, pol, seed = a; p = replace(P(), load=l)
    return (f"{n}|{l}|{pol}", seed), groups(play(p, calls(p, seed, **SH[n]), V(), S(mix=(.98, 0, 0, .02)), seed, pol)[0])
if __name__ == "__main__":
    n = int(sys.argv[1]); got = {}
    with mp.Pool(6) as pool:
        for (k, s), g in pool.imap_unordered(one, [(k, l, pol, 1000 + s) for k in SH for l in (1.5, 3.0) for pol in ("lifeline", "fcfs") for s in range(n)], 4): got.setdefault(k, {})[s] = g
    out = {k: collect([x[s] for s in sorted(x)]) for k, x in got.items()}; save("e26_shapes", dict(trials=n, res=out))
    for k in SH: print(f"{k:26}", *[f"{l}: {out[f'{k}|{l}|lifeline']['danger']['wait']:.0f} vs {out[f'{k}|{l}|fcfs']['danger']['wait']:.0f} ({out[f'{k}|{l}|lifeline']['danger']['connected']:.0%} vs {out[f'{k}|{l}|fcfs']['danger']['connected']:.0%})  " for l in (1.5, 3.0)])
