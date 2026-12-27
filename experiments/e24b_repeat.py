"""E24b: the smaller model read one answer about a heart attack as harmless in E24. The same request is sent twice again, and the
answer is read alone, at the first place of the request, and among other answers. Only identifiers of the published messages are stored.
Usage: python e24b_repeat.py <folder of the csv files>"""
from e24_unseen import *

if __name__ == "__main__":
    load_dotenv(ROOT / ".env"); model = "openai/gpt-oss-20b"; text = {r[0]: r[3] for r in sample(sys.argv[1])}
    own = [(f"own{i}", c["words"]) for i, c in enumerate(json.loads((ROOT / "evaluation/answers.json").read_text()))]
    others = [(i, text[i]) for i in ("9155", "6803", "10580", "2347", "5466", "8550", "2142")]; out = []
    for name, batch in (("same request", others + own[:1]), ("alone", own[:1]), ("same request again", others + own[:1]), ("first in the request", own[:1] + others), ("among own answers", own[:8])):
        while True:
            try: ai = GroqAnswers(model, model); ai.key = b"fixed for the experiment"; got = ai.read({i: shorten(w) for i, w in batch}); break
            except QuotaExhausted: time.sleep(120)
        r = got.get("own0"); out.append(dict(name=name, answers=len(batch), risk=r and r.life_at_risk, injured=r and r.injured_or_ill, level=level(own[0][1], r)))
        save("e24b_repeat", dict(model=model, answer="own0", rows=out)); print(out[-1], flush=True)
