"""Measure the live AI on answers people might really type (evaluation/answers.json).

Reports the two mistakes that matter: danger that was missed, and ordinary calls taken for
danger. Usage: make check-ai   (or: python scripts/check_ai.py openai/gpt-oss-120b)
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from lifeline.line.reading import MAX_BATCH, GroqAnswers


def main(models: list[str]) -> int:
    load_dotenv()
    cases = json.loads(
        (Path(__file__).resolve().parents[1] / "evaluation" / "answers.json").read_text()
    )
    random.Random(1).shuffle(cases)  # neighbours in a batch should not share an answer
    bad = 0
    for model in models or [""]:
        ai = GroqAnswers(*([model, model] if model else []))
        t, got = time.time(), {}
        for i in range(0, len(cases), MAX_BATCH):
            got |= ai.read(
                {f"C{i + j}": c["words"] for j, c in enumerate(cases[i : i + MAX_BATCH])}
            )
        missed, false, other = [], [], []
        for n, c in enumerate(cases):
            r = got.get(f"C{n}")
            said = r.life_at_risk if r else "no answer"
            line = f"    {said:9} {c['words'][:70]}"
            if "yes" in c["life_at_risk"] and "unclear" not in c["life_at_risk"] and said != "yes":
                missed.append(line)
            elif said == "yes" and "yes" not in c["life_at_risk"]:
                false.append(line)
            elif said not in c["life_at_risk"]:
                other.append(line)
            elif r and c["injured_or_ill"] not in (None, r.injured_or_ill):
                other.append(f"    injured={r.injured_or_ill} {c['words'][:60]}")
        print(f"{ai.name}: {len(cases)} answers, {time.time() - t:.0f} s, {ai.tokens_used} tokens")
        for name, lines in (
            ("danger missed", missed),
            ("ordinary call taken for danger", false),
            ("other differences", other),
        ):
            print(f"  {name}: {len(lines)}", *lines, sep="\n")
        bad += len(missed) + len(false)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
