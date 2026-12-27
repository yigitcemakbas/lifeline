"""E30: a second simulation of the congested station, written from the description in the paper. It does not import the gateway or the
first simulation (E3) and uses other random numbers, so an error in the code of one of them would show as a difference.
Usage: python e30_second_simulation.py [trials]"""
import json, os, random, statistics as st, sys
from pathlib import Path
GROUPS = (("danger", .05), ("injured", .10), ("registered", .02), ("everyday", .83))

def station(rng, load, by_urgency, channels=60, call=180.0, patience=1200.0, arrivals=3600.0):
    """Advances from event to event with plain lists. A user is [arrival, group, gives up at, level, evidence in words, changes of the place]."""
    now, users = 0.0, []
    while (now := now + rng.expovariate(load * channels / call)) < arrivals:
        group = rng.choices([g for g, _ in GROUPS], [s for _, s in GROUPS])[0]; changes = []; level = 2 if group == "registered" else 4
        if group != "registered" and rng.random() < .6:
            t = now + rng.expovariate(1 / 25); lie = group == "everyday" and rng.random() < .02; digit = 1 if group == "danger" or lie else 2 if group == "injured" else 3
            changes.append((t, {1: 1, 2: 3, 3: 5}[digit], 0))
            if rng.random() < .8:
                seen = rng.random() < .95 if group == "danger" else lie or rng.random() < .03
                # Half of the dangers that the model misses are read as an illness. The others are unclear, which does not take back the digit 1.
                changes.append((t + 3, 1, 1) if seen else (t + 3, 5 if group == "everyday" else 3 if group == "injured" or rng.random() < .5 else 1, 0))
        users.append([now, group, now + rng.expovariate(1 / patience), level, 0, changes])
    waiting, ends, waits, k, now = [], [], {g: [] for g, _ in GROUPS}, 0, 0.0
    while k < len(users) or waiting:
        now = min([users[k][0]] if k < len(users) else [], default=9e9); now = min(now, min(ends, default=9e9), min((u[2] for u in waiting), default=9e9))
        ends = [e for e in ends if e > now]
        while k < len(users) and users[k][0] <= now: waiting.append(users[k]); k += 1
        for u in [u for u in waiting if u[2] <= now]: waits[u[1]].append((u[2] - u[0], 0)); waiting.remove(u)
        while waiting and len(ends) < channels:
            if by_urgency:
                for u in waiting:
                    while u[5] and u[5][0][0] <= now: _, u[3], u[4] = u[5].pop(0)
                best = min(waiting, key=lambda u: (u[3], -u[4], u[0]))
            else: best = min(waiting, key=lambda u: u[0])
            waiting.remove(best); waits[best[1]].append((now - best[0], 1)); ends.append(now + rng.expovariate(1 / call))
    return waits

if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40; here = Path(os.environ.get("LIFELINE_RESULTS") or Path(__file__).resolve().parent / "results"); out = {}
    for load in (1.0, 1.5, 2.0, 3.0):
        for order in (True, False):
            runs = [station(random.Random(f"{load}{order}{s}"), load, order) for s in range(n)]
            for g in ("danger", "everyday"):
                each = [r[g] for r in runs if r[g]]; stat = lambda rs: st.fmean(w for r in rs for w, _ in r); rng = random.Random(1); boot = sorted(stat(rng.choices(each, k=len(each))) for _ in range(300))
                out[f"{load}|{'lifeline' if order else 'fcfs'}|{g}"] = dict(wait=stat(each), wait_ci=[boot[7], boot[292]], connected=st.fmean(c for r in each for _, c in r))
        print(load, {k.split("|", 1)[1]: (round(v["wait"], 1), [round(x) for x in v["wait_ci"]], round(v["connected"], 3)) for k, v in out.items() if k.startswith(str(load))}, flush=True)
    (here / "e30_second_simulation.json").write_text(json.dumps(dict(trials=n, res=out), indent=1))
