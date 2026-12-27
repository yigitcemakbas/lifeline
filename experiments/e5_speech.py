"""E5: recorded speech recognition against the scripts, and keyword floor against AI and reference labels."""
from common import *
import re
def norm(s): return re.findall(r"[a-z0-9]+", s.lower().replace("'", "").replace("’", "").replace("é", "e"))
def edits(a, b):
    d = list(range(len(b) + 1)); prev = [(j, 0, 0, j) for j in range(len(b) + 1)]
    for i, x in enumerate(a, 1):
        cur = [(i, 0, i, 0)]
        for j, y in enumerate(b, 1):
            s = prev[j - 1]; s = (s[0] + (x != y), s[1] + (x != y), s[2], s[3]); e = prev[j]; e = (e[0] + 1, e[1], e[2] + 1, e[3]); n = cur[j - 1]; n = (n[0] + 1, n[1], n[2], n[3] + 1)
            cur.append(min(s, e, n))
        prev = cur
    return prev[-1]
if __name__ == "__main__":
    rows = []
    for f in sorted((ROOT / "scenarios").glob("*.json")):
        sc = json.loads(f.read_text()); cache = json.loads((ROOT / "scenarios/cache" / f.name).read_text())
        tr = {k.split(":")[1]: v for k, v in cache.items() if k.startswith("transc")}
        for e in sc["events"]:
            p = e["payload"]
            if not p.get("script"): continue
            t = tr[p["id"]]["output"]; e_, s, d, i = edits(norm(p["script"]), norm(t["text"]))
            rows.append(dict(scenario=sc["meta"]["id"], id=p["id"], channel=e["channel"], n=len(norm(p["script"])), err=e_, sub=s, dele=d, ins=i, script=p["script"], text=t["text"], logprob=t.get("avg_logprob"), nospeech=t.get("no_speech_prob"), dur=t.get("duration_s"), model=t.get("model")))
    save("e5_speech", rows)
    for g in ("cellular", "tetra", None):
        r = [x for x in rows if g is None or x["channel"] == g]; n = sum(x["n"] for x in r)
        print(g, len(r), n, "WER", round(sum(x["err"] for x in r) / n, 4), "sub/del/ins", [sum(x[k] for x in r) for k in ("sub", "dele", "ins")], "perfect", sum(x["err"] == 0 for x in r), "sec", sum(x["dur"] or 0 for x in r))
    for x in rows:
        if x["err"]: print(x["scenario"][:12], x["id"], f"{x['err']}/{x['n']}", x["logprob"], "\n  S:", x["script"], "\n  T:", x["text"])
