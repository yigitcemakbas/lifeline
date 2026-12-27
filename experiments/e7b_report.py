"""Tables from E7b: accuracy by kind and language, where each caller would stand, and agreement between repeated runs."""
from common import *
from lifeline.line.core import danger_words
from lifeline.ingestion.danger import lost_supply
from lifeline.line.priority import Reading, place
from lifeline.models import SourceRole
def level(c, o, floor=True):
    r = Reading(id="x", life_at_risk=o["risk"], injured_or_ill=o["injured"], quote=o["quote"], summary="") if o else None
    return place(SourceRole.CITIZEN, False, None, c["words"], danger_words(c["words"]) if floor else [], r, lost_supply(c["words"]) if floor else []).level
def wilson(k, n):
    z = 1.96; p = k / n; d = 1 + z * z / n; m = p + z * z / 2 / n; h = z * (p * (1 - p) / n + z * z / 4 / n / n) ** .5; return [(m - h) / d, (m + h) / d]
out = {}
for m in ("gpt-oss-120b", "gpt-oss-20b"):
    d = stored(f"e7b_{m}"); C = {c["id"]: c for c in d["cases"]}; full = [r["out"] for r in d["runs"] if r["kind"] == "full"]; o = {}
    for f, by in (("kind", lambda c: c["kind"]), ("lang", lambda c: c["lang"])):
        for key in dict.fromkeys(by(c) for c in C.values()):
            ids = [i for i, c in C.items() if by(c) == key]
            o[f"{f}|{key}"] = dict(n=len(ids), accepted=[sum((r[i] or {}).get("risk") in C[i]["life_at_risk"] for i in ids) for r in full], yes=[sum((r[i] or {}).get("risk") == "yes" for i in ids) for r in full],
                level1=[sum(level(C[i], r[i]) == 1 for i in ids) for r in full], upto3=[sum(level(C[i], r[i]) <= 3 for i in ids) for r in full], level5=[sum(level(C[i], r[i]) == 5 for i in ids) for r in full], omitted=[sum(r[i] is None for i in ids) for r in full])
    danger = [i for i, c in C.items() if c["kind"] in ("acute",)]; safe = [i for i, c in C.items() if c["life_at_risk"] == ["no"]]
    r = full[0]; k = sum(r[i]["risk"] == "yes" for i in danger); f = sum(r[i]["risk"] == "yes" for i in safe)
    o["acute"] = dict(k=k, n=len(danger), ci=wilson(k, len(danger))); o["false"] = dict(k=f, n=len(safe), ci=wilson(f, len(safe)))
    o["wrong"] = [(i, C[i]["kind"], C[i]["words"], C[i]["life_at_risk"], [(r[i] or {}).get("risk") for r in full]) for i in C if any((r[i] or {}).get("risk") not in C[i]["life_at_risk"] for r in full)]
    for kind in ("fixed", "shuffled", "alone"):
        rs = [r for r in d["runs"] if r["kind"] == kind]
        if not rs: continue
        n = len(d["subset"]); q = [x for r in rs for x in r["requests"]]
        o["batch|" + kind] = dict(runs=len(rs), n=n, unstable=sum(len({(r["out"][i] or {}).get("risk") for r in rs}) > 1 for i in d["subset"]) if len(rs) > 1 else None, unstable_level=sum(len({level(C[i], r["out"][i]) for r in rs}) > 1 for i in d["subset"]) if len(rs) > 1 else None,
            accepted=[sum((r["out"][i] or {}).get("risk") in C[i]["life_at_risk"] for i in d["subset"]) for r in rs], tokens_per_answer=sum(x["tokens"] for x in q) / sum(x["n"] for x in q), service_s=st.median(x["seconds"] - x["waited"] for x in q), which=[(i, [(r["out"][i] or {}).get("risk") for r in rs]) for i in d["subset"] if len({(r["out"][i] or {}).get("risk") for r in rs}) > 1])
    o["words"] = {k: dict(n=len(ids), danger=sum(bool(danger_words(C[i]["words"])) for i in ids), supply=sum(bool(lost_supply(C[i]["words"])) for i in ids)) for k in dict.fromkeys(c["kind"] for c in C.values()) if (ids := [i for i, c in C.items() if c["kind"] == k])}
    out[m] = o
save("e7b_report", out)
if __name__ == "__main__":
    for m, o in out.items(): print("\n" + m); [print(" ", k, v) for k, v in o.items()]
