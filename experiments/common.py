"""Shared helpers for the paper's experiments. Everything runs the project's own code."""
from __future__ import annotations
import json, os, random, statistics as st, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
PUBLISHED = HERE / "results"  # the numbers in the papers
OUT = Path(os.environ.get("LIFELINE_RESULTS") or PUBLISHED)  # reproduce.py writes somewhere else, so the published files stay as they are
def stored(name):
    """A result that a script builds on: the new one if there is one, or else the published one."""
    f = OUT / f"{name}.json"; return json.loads((f if f.exists() else PUBLISHED / f"{name}.json").read_text())
def save(name, data): OUT.mkdir(parents=True, exist_ok=True); (OUT / f"{name}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
def labels(): return json.loads((HERE / "reference_labels.json").read_text())["labels"]
def pct(v, q):
    v = sorted(v); return v[min(len(v) - 1, int(q * len(v)))] if v else float("nan")
def boot(trials, stat, n=1000, seed=1):
    """95% percentile bootstrap interval, resampling whole trials (trials are independent)."""
    r = random.Random(seed); k = len(trials)
    s = sorted(stat([trials[r.randrange(k)] for _ in range(k)]) for _ in range(n))
    return [s[int(.025 * n)], s[int(.975 * n) - 1]]
def use_instruction():
    """LIFELINE_INSTRUCTION=1 or 2 reads answers with an earlier instruction, as some published readings were (instructions/README.md)."""
    n = os.environ.get("LIFELINE_INSTRUCTION", "3")
    if n == "3": return
    from typing import Literal
    from pydantic import BaseModel, create_model
    from lifeline.line import priority, reading
    reading.SYSTEM = (HERE / "instructions" / f"instruction_{n}.txt").read_text()
    if n == "1":  # its answers did not have the fields `meaning`, `understood`, and `lacks_essentials`
        class First(BaseModel):
            id: str; life_at_risk: Literal["yes", "no", "unclear"]; injured_or_ill: bool; quote: str; summary: str
        reading.Readings = create_model("Readings", items=(list[First], ...)); check = reading.checked
        reading.checked = lambda r, words: check(priority.Reading(**r.model_dump()), words)
