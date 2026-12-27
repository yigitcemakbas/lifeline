"""E7c: one pass over the 96 held-out answers with the present instruction, in the same requests of ten as the first pass of E7b.
The free plan allows few requests a day, so the script waits for the quota and carries on where it stopped.
The times that the service reports for each request are kept as well. Usage: python e7c_slow.py <model>"""
from common import *
import time
from dotenv import load_dotenv
from heldout import CASES
from lifeline.ai.groq import QuotaExhausted
from lifeline.line.reading import GroqAnswers
TIMES = []
def timed(backend):
    raw = backend.client.chat.completions.with_raw_response; create = raw.create
    class Raw:
        def create(self, **k):
            t = time.time(); r = create(**k); u = r.parse().usage
            TIMES.append(dict(seconds=time.time() - t, server=u.total_time, queue=u.queue_time, prompt=u.prompt_tokens, completion=u.completion_tokens)); return r
    class Shell: pass
    c = Shell(); c.chat = Shell(); c.chat.completions = Shell(); c.chat.completions.with_raw_response = Raw(); backend.client = c
if __name__ == "__main__":
    load_dotenv(ROOT / ".env"); use_instruction(); model = sys.argv[1]; name = f"e7c_{model.split('/')[-1]}"; by = {c["id"]: c for c in CASES}
    ids = [c["id"] for c in CASES]; full = random.Random(7).sample(ids, len(ids)); old = OUT / f"{name}.json"; out = json.loads(old.read_text())["out"] if old.exists() else {}
    for i in range(0, len(full), 10):
        part = [k for k in full[i:i + 10] if k not in out]
        while part:
            ai = GroqAnswers(model, model); ai.key = b"fixed for the experiment"; timed(next(iter(ai.backends.values())))
            try: got = ai.read({k: by[k]["words"] for k in part})
            except QuotaExhausted: time.sleep(120); continue
            for k in part: r = got.get(k); out[k] = r.model_dump(exclude={"id", "meaning"}) if r else None
            save(name, dict(model=model, cases=CASES, out=out, times=TIMES)); print(len(out), time.strftime("%H:%M"), flush=True); part = []
