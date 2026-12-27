"""E7b: the held-out answers and the effect of batching. Usage: python e7b_heldout.py openai/gpt-oss-120b
Full set twice in requests of 10; then 30 answers three times each: alone, in 10s in a fixed order, in 10s shuffled."""
from common import *
import time
from dotenv import load_dotenv
from heldout import CASES
from lifeline.line.core import danger_words
from lifeline.ingestion.danger import lost_supply
from lifeline.line.reading import GroqAnswers
load_dotenv(ROOT / ".env"); use_instruction(); model = sys.argv[1]; name = model.split("/")[-1]; by = {c["id"]: c for c in CASES}
ids = [c["id"] for c in CASES]; full = random.Random(7).sample(ids, len(ids))
sub = [f"{l}{i}" for l, pick in zip(("en", "tr", "hu", "es", "de", "ar"), ((2, 6, 9, 13, 15), (4, 7, 8, 14, 16), (1, 5, 10, 12, 15), (3, 7, 9, 13, 16), (2, 6, 8, 14, 15), (4, 5, 10, 13, 16))) for i in pick]
runs = []
def run(kind, seed, order, size):
    ai = GroqAnswers(model, model); ai.key = b"fixed for the experiment"; got, req, t0 = {}, [], time.time()
    for i in range(0, len(order), size):
        b = next(iter(ai.backends.values())); w, k, s = b.waited_s, b.tokens_used, time.time()
        got |= {i: dict(risk=r.life_at_risk, injured=r.injured_or_ill, quote=r.quote, summary=r.summary) for i, r in ai.read({k: by[k]["words"] for k in order[i:i + size]}).items()}
        req.append(dict(n=len(order[i:i + size]), seconds=time.time() - s, waited=b.waited_s - w, tokens=b.tokens_used - k))
    runs.append(dict(kind=kind, seed=seed, size=size, out={i: got.get(i) for i in order}, requests=req, seconds=time.time() - t0))
    save(f"e7b_{name}", dict(model=model, cases=CASES, subset=sub, runs=runs, words={i: danger_words(by[i]["words"]) for i in ids}, supply={i: lost_supply(by[i]["words"]) for i in ids}))
    print(name, kind, seed, size, round(time.time() - t0), "s", sum(r["tokens"] for r in req), "tokens, omitted", sum(got.get(i) is None for i in order), flush=True)
try:
    run("full", 1, full, 10); run("full", 2, random.Random(8).sample(ids, len(ids)), 10)
    for s in (1, 2, 3): run("fixed", s, sub, 10)
    for s in (1, 2, 3): run("shuffled", s, random.Random(20 + s).sample(sub, len(sub)), 10)
    for s in (1, 2, 3): run("alone", s, sub, 1)
except Exception as e: print("stopped:", type(e).__name__, str(e)[:300])
