"""E7: the live model on the 48 labelled answers, three orders per model, against danger words alone."""
from common import *
import time
from dotenv import load_dotenv
from lifeline.line.core import danger_words
from lifeline.line.reading import MAX_BATCH, GroqAnswers
load_dotenv(ROOT / ".env"); use_instruction(); model = sys.argv[1]; name = model.split("/")[-1]
cases = json.loads((ROOT / "evaluation/answers.json").read_text()); runs = []
for seed in (1, 2, 3):
    order = list(range(len(cases))); random.Random(seed).shuffle(order); ai = GroqAnswers(model, model); t = time.time(); got = {}; lat = []
    for i in range(0, len(order), MAX_BATCH):
        w0 = sum(getattr(b, "waited_s", 0) for b in getattr(ai, "backends", [])); s = time.time()
        got |= ai.read({f"C{k}": cases[k]["words"] for k in order[i:i + MAX_BATCH]}); lat.append(time.time() - s)
    runs.append(dict(seed=seed, seconds=time.time() - t, tokens=ai.tokens_used, batch_seconds=lat,
        out=[(lambda r: dict(risk=r.life_at_risk, injured=r.injured_or_ill, quote=r.quote, summary=r.summary) if r else None)(got.get(f"C{k}")) for k in range(len(cases))]))
    save(f"e7_{name}", dict(model=model, runs=runs, cases=cases, words=[danger_words(c["words"]) for c in cases]))
for r in runs:
    miss = [c["words"][:50] for c, o in zip(cases, r["out"]) if c["life_at_risk"] == ["yes"] and (o or {}).get("risk") != "yes"]
    fa = [c["words"][:50] for c, o in zip(cases, r["out"]) if "yes" not in c["life_at_risk"] and (o or {}).get("risk") == "yes"]
    print(name, r["seed"], round(r["seconds"]), r["tokens"], "missed", miss, "false", fa, "none", sum(o is None for o in r["out"]))
