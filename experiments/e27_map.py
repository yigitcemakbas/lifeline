"""E27: when silence and lies remove the benefit. Share of callers in danger who answer against the share of the other answers that
invent a danger with a description. All other callers answer in 60% of cases. For each pair, the shares that decide in the
proposition are computed from the parameters. Usage: python e27_map.py <trials>"""
from variants import *
import multiprocessing as mp
AD, LIES, LOADS = (.1, .3, .6, .9), (0.0, .1, .25, .5, .75, 1.0), (1.5, 3.0)
def calls(p, seed, a):
    c = trace(p, seed)
    for x in c:
        if x["cls"] == "danger": x["u"][0] *= p.respond / a   # answers with probability a instead of p.respond
    return c
def one(j):
    l, a, lie, pol, seed = j; p = replace(P(), load=l)
    return (f"{l}|{a}|{lie}|{pol}", seed), groups(play(p, calls(p, seed, a), V(), S(mix=(1 - lie, 0, 0, lie)), seed, pol)[0])
def holds(a, lie, p=P()):
    """Do callers in danger reach every level at least as often as all callers do (S_k >= Q_k)?"""
    r, w, f = p.respond, p.words, p.false_alarm
    dg = [a * w * p.sens, a * (1 - w), a * w * (1 - p.sens), 1 - a, 0]                       # described danger, option only, injured, silent, everyday
    inj = [r * w * f, 0, r * (1 - w * f), 1 - r, 0]; reg = [0, 1, 0, 0, 0]
    ev = [r * (lie + (1 - lie) * w * f), 0, 0, 1 - r, r * (1 - lie) * (1 - w * f)]
    al = [p.danger * d + p.injured * i + p.registered * g + (1 - p.danger - p.injured - p.registered) * e for d, i, g, e in zip(dg, inj, reg, ev)]
    return [round(sum(dg[:k + 1]) - sum(al[:k + 1]), 3) for k in range(4)]
if __name__ == "__main__":
    n = int(sys.argv[1]); got = {}
    jobs = [(l, a, x, "lifeline", 1000 + s) for l in LOADS for a in AD for x in LIES for s in range(n)] + [(l, .6, 0.0, "fcfs", 1000 + s) for l in LOADS for s in range(n)]
    with mp.Pool(6) as pool:
        for (k, s), g in pool.imap_unordered(one, jobs, 4): got.setdefault(k, {})[s] = {x: g[x] for x in ("danger", "everyday")}
    out = {k: collect([x[s] for s in sorted(x)]) for k, x in got.items()}
    save("e27_map", dict(trials=n, res=out, condition={f"{a}|{x}": holds(a, x) for a in AD for x in LIES}))
    for l in LOADS:
        f = out[f"{l}|0.6|0.0|fcfs"]["danger"]["wait"]; print(f"load {l}, FCFS {f:.0f} s; rows: danger answers; columns: lies {LIES}; * = condition holds at every level")
        for a in AD: print(f"  {a:.0%}", *[f"{out[f'{l}|{a}|{x}|lifeline']['danger']['wait']:5.0f}{'*' if min(holds(a, x)) >= 0 else ' '}" for x in LIES])
