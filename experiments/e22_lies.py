"""E22: non-urgent callers who claim a danger at higher loads. Usage: python e22_lies.py <trials>"""
from variants import *
import multiprocessing as mp
MIX = {"honest": (.98, 0, 0, .02), "learned": (.02, .02, .48, .48), "described": (.02, .02, .02, .94)}  # learned: where the callers of E9 end up without an aversion to lying
def one(a):
    l, m, pol, seed = a; p = replace(P(), load=l)
    return (f"{l}|{m}|{pol}", seed), groups(play(p, trace(p, seed), V(), S(mix=MIX[m]), seed, pol)[0])
if __name__ == "__main__":
    n = int(sys.argv[1]); jobs = [(l, m, pol, 1000 + s) for l in (1.5, 2.0, 2.5, 3.0) for m, pol in (("honest", "lifeline"), ("learned", "lifeline"), ("described", "lifeline"), ("honest", "fcfs")) for s in range(n)]; got = {}
    with mp.Pool(6) as pool:
        for (k, s), g in pool.imap_unordered(one, jobs, 4): got.setdefault(k, {})[s] = g
    out = {k: collect([x[s] for s in sorted(x)]) for k, x in sorted(got.items())}; save("e22_lies", dict(trials=n, res=out))
    for k, g in out.items(): print(k, {x: (round(g[x]["wait"]), round(g[x].get("connected", 0), 2)) for x in ("danger", "danger|answered", "danger|silent", "everyday") if x in g})
