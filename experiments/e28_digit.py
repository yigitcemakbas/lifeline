"""E28: only a digit gets through. Everybody who answers sends 1, 2, or 3 and nothing else, so no language model takes part
and the gateway's fixed rules decide alone. The calls are those of E3 and E13, at a congested station and at one that fails
for 20 minutes. A share of the callers chooses one of the two wrong digits. Usage: python e28_digit.py <trials>"""
from variants import *
import multiprocessing as mp
A, Z = 600.0, 1800.0
PLACES = {"1.5": (1.5, None), "3.0": (3.0, None), "outage": (1.5, (A, Z, 0.0))}
HOW = ("fcfs", "words", "digit|0.0", "digit|0.1", "digit|0.2", "digit|0.3")

class Digits(VLine):
    slip, seed, sent, read_asked = 0.0, 0, 0, 0
    def answer(self, caller, text, now):
        r = random.Random(f"{self.seed}|{caller}")
        if r.random() < self.slip: text = r.choice([x for x in "123" if x != text])
        out = super().answer(caller, text, now); Digits.sent += 1; Digits.read_asked += sum(isinstance(d, Read) for d in out)
        return out

def one(a):
    place, how, seed = a; load, out = PLACES[place]; digit = how.startswith("digit")
    p = replace(P(), load=load, words=0.0 if digit else P().words); calls = trace(p, seed)
    s = S(mix=(.98, 0, .02, 0) if digit else (.98, 0, 0, .02), outage=out); g = play.__globals__; old = g["VLine"]
    if digit: Digits.slip, Digits.seed, Digits.sent, Digits.read_asked = float(how.split("|")[1]), seed, 0, 0; g["VLine"] = Digits
    try: rows, _ = play(p, calls, V(), s, seed, "fcfs" if how == "fcfs" else "lifeline")
    finally: g["VLine"] = old
    if digit: assert Digits.sent > 0 and Digits.read_asked == 0, "a digit must not reach the language model"
    if out: rows = [(c, k, x + w - Z, ok, z) for (c, k, w, ok, z), x in ((r, c["t"]) for r, c in zip(rows, calls)) if A <= x < Z and x + w >= Z]
    return a, groups(rows)

if __name__ == "__main__":
    n = int(sys.argv[1]); got = {}
    with mp.Pool(5) as pool:
        for (pl, how, seed), g in pool.imap_unordered(one, [(pl, h, 1000 + s) for pl in PLACES for h in HOW for s in range(n)], 2): got.setdefault(f"{pl}|{how}", {})[seed] = g
    res = {f"{pl}|{h}": collect([got[f"{pl}|{h}"][s] for s in sorted(got[f"{pl}|{h}"])]) for pl in PLACES for h in HOW}
    save("e28_digit", dict(trials=n, res=res))
    for k, v in res.items(): print(f"{k:18}", {c: (round(v[c]["wait"], 1), [round(x) for x in v[c]["wait_ci"]], round(v[c]["connected"], 3)) for c in ("danger", "danger|answered", "danger|silent", "injured", "everyday") if c in v}, flush=True)
