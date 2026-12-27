"""E24: the revised instruction on messages that nobody had looked at while it was written. All messages of the dataset of E14 whose
translation mentions rubble, debris, or being trapped, and that were not in the sample of E14, together with messages from the
floods in Pakistan (2010) and Hurricane Sandy (2012) and 40 unrelated messages. The labels below were set from the translations
before any model read the messages. The files stay outside the repository; only identifiers and levels are stored.
Continues where it stopped and waits when the free quota is used up.
Usage: python e24_unseen.py <folder of the csv files> <model> [answers per request]"""
from common import *
import csv, re, time
from dotenv import load_dotenv
from e14_haiti import FILES, level
from heldout import CASES
from lifeline.ai.groq import QuotaExhausted
from lifeline.line.core import shorten
from lifeline.line.reading import GroqAnswers
TRAPPED = {"73", "127", "656", "2400", "2630", "2746", "2957", "4366"}  # someone may still be alive under rubble or cannot get out
OPEN = {"1482", "1995", "14236"}                                      # cannot be decided from the words
WORDS = re.compile(r"trapped|buried|rubble|debris|under (the )?(house|concrete|building)|stuck|collapsed.*(alive|under)", re.I)

def sample(folder):
    rows = {r["id"]: r for r in csv.DictReader(open(Path(folder) / FILES["held"], encoding="utf-8")) if r["genre"] == "direct" and r["message"].strip()}
    seen = {x["id"] for x in stored("e14_held_original_gpt-oss-120b")["rows"]}; new = [r for i, r in rows.items() if i not in seen]
    h = [r for r in new if r["event"] == "haiti_earthquake" and r["original"].strip()]
    a = [r for r in h if WORDS.search(r["message"])]; b = [r for r in new if r["event"] != "haiti_earthquake" and (r["search_and_rescue"] == "1" or WORDS.search(r["message"]))]
    c = random.Random(24).sample([r for r in h if r["related"] == "0" and not WORDS.search(r["message"])], 40)
    kind = lambda r: "trapped" if r["id"] in TRAPPED else "open" if r["id"] in OPEN else "other"
    out = [(r["id"], kind(r) if g != "unrelated" else g, g, r["original"].strip() or r["message"].strip()) for g, s in (("rubble", a), ("elsewhere", b), ("unrelated", c)) for r in s]
    random.Random(24).shuffle(out); return sorted(out, key=lambda x: ("rubble", "elsewhere", "unrelated").index(x[2]))

if __name__ == "__main__":
    folder, model = sys.argv[1:3]; size = int(sys.argv[3]) if len(sys.argv) > 3 else 8; load_dotenv(ROOT / ".env"); use_instruction()
    name = "e24_" + model.split("/")[-1]; old = OUT / f"{name}.json"; rows = json.loads(old.read_text())["rows"] if old.exists() else []; done = {r["id"] for r in rows}
    own = [(f"own{i}", "danger" if c["life_at_risk"] == ["yes"] else "other", "own", c["words"]) for i, c in enumerate(json.loads((ROOT / "evaluation/answers.json").read_text()))]
    held = [(c["id"], c["kind"], "held", c["words"]) for c in CASES]; random.Random(24).shuffle(held)
    todo = [t for t in sample(folder) + own + held if t[0] not in done]; ai = GroqAnswers(model, model); ai.key = b"fixed for the experiment"
    while todo:
        batch = todo[:size]
        try: got = ai.read({i: shorten(w) for i, _, _, w in batch})
        except QuotaExhausted: ai = GroqAnswers(model, model); ai.key = b"fixed for the experiment"; time.sleep(150); continue
        for i, k, g, w in batch:
            r = got.get(i); rows.append(dict(id=i, kind=k, group=g, risk=r.life_at_risk if r else None, understood=getattr(r, "understood", None), level=level(w, r)))
        todo = todo[size:]; save(name, dict(model=model, rows=rows)); print(name, len(rows), len(todo), time.strftime("%H:%M"), flush=True)
