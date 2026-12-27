"""E14: how the gateway reads real messages from a disaster, with labels that this project did not make.

Text messages that people sent to the number 4636 after the earthquake in Haiti in 2010 (Munro 2012, CC BY 4.0,
https://github.com/rmunro/disaster_response_messages; the files are kept outside the repository). The labels were assigned by
the people who worked with the messages. They describe topics and not urgency, so they do not state who was in danger.
The prompt was developed on disaster_response_test.csv ("dev") and measured on disaster_response_training.csv ("held"), which
was not looked at before. `original` is the message as it was sent, mostly in Haitian Creole, and `message` its English translation.
Usage: python e14_haiti.py <folder of the csv files> <dev|held> <original|message> <model> [medical,request,unrelated sample sizes] [tag]"""
from common import *
import csv, time
from dotenv import load_dotenv
from lifeline.ingestion.danger import lost_supply
from lifeline.line.core import danger_words, shorten
from lifeline.line.priority import Reading, place
from lifeline.line.reading import GroqAnswers
from lifeline.models import SourceRole
FILES = {"dev": "disaster_response_test.csv", "held": "disaster_response_training.csv"}

def group(r):
    """One group per message, the first that fits."""
    if r["search_and_rescue"] == "1": return "rescue"
    if r["medical_help"] == "1": return "medical"
    if r["request"] == "1": return "request"        # water, food, shelter, and other requests
    if r["related"] == "0": return "unrelated"      # not about the disaster
    return None

def sample(folder, part, sizes):
    rows = [r for r in csv.DictReader(open(Path(folder) / FILES[part], encoding="utf-8")) if r["event"] == "haiti_earthquake" and r["genre"] == "direct" and r["original"].strip() and r["message"].strip()]
    g = {}
    for r in rows: g.setdefault(group(r), []).append(r)
    rnd = random.Random(14); pick = list(g["rescue"])
    for k, n in zip(("medical", "request", "unrelated"), sizes): pick += rnd.sample(g[k], min(n, len(g[k])))
    rnd.shuffle(pick); return pick, {k: len(v) for k, v in g.items() if k}

def level(words, r):
    return place(SourceRole.CITIZEN, False, None, words, danger_words(words), r, lost_supply(words)).level

if __name__ == "__main__":
    folder, part, field, model = sys.argv[1:5]; sizes = [int(x) for x in sys.argv[5].split(",")] if len(sys.argv) > 5 else (62, 60, 100); tag = sys.argv[6] if len(sys.argv) > 6 else ""
    load_dotenv(ROOT / ".env"); use_instruction(); pick, available = sample(folder, part, sizes)
    ai = GroqAnswers(model, model); ai.key = b"fixed for the experiment"; out = []; name = f"e14_{part}_{field}_{model.split('/')[-1]}{tag}"
    todo = [(r["id"], group(r), shorten(r[field].strip())) for r in pick]; old = OUT / f"{name}.json"
    if old.exists(): out = json.loads(old.read_text())["rows"]; done = {r["id"] for r in out}; todo = [t for t in todo if t[0] not in done]  # carry on after a used-up quota
    for i in range(0, len(todo), 10):
        batch = todo[i:i + 10]; t0 = time.time(); got = ai.read({k: w for k, _, w in batch}); tokens = sum(b.tokens_used for b in ai.backends.values())
        for k, g, w in batch:
            r = got.get(k)
            out.append(dict(id=k, group=g, reading=r.model_dump(exclude={"id", "quote", "meaning", "summary"}) if r else None, level=level(w, r), level_without_ai=level(w, None), danger_words=danger_words(w)))
        save(name, dict(model=model, part=part, field=field, available=available, rows=out)); print(name, len(out), len(todo), round(time.time() - t0), tokens, flush=True)
