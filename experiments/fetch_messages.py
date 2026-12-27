"""Fetch the disaster messages of E14 and E24 from their publisher and check that they are the files that the papers used.

    python fetch_messages.py <folder>           download both files (6.4 MB), check them, and check the samples
    python fetch_messages.py <folder> --check   check files that are already there

The messages were published by Robert Munro (https://github.com/rmunro/disaster_response_messages, CC BY 4.0). Real people sent
them in an emergency, so this repository holds only their identifiers and the levels, and the files should stay outside it.
The second part of the check draws the samples again and compares them with the identifiers behind the published tables, which
shows without any language model that no message was left out or exchanged."""

import csv
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "1657e1c4e11acbfa56241d2b5cd627adbd989ca2"  # 12 November 2021
SOURCE = f"https://raw.githubusercontent.com/rmunro/disaster_response_messages/{COMMIT}/"
FILES = {
    "disaster_response_test.csv": "566402713139ad7c910737cf5f18f3fef9ba6cc711b6aa5054c65e3fa0ecfc48",
    "disaster_response_training.csv": "3fd06465488100a51f97f60b3e27eb58bf8dfda568ee92ec6e574e78c84b12dd",
}
RUBBLE = ("rubble", "debris", "trapped", "buried", "under a building")


def published(name: str) -> list[dict]:
    return json.loads((HERE / "results" / f"{name}.json").read_text(encoding="utf-8"))["rows"]


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1]).resolve()
    if folder.is_relative_to(HERE.parent):
        print("Please choose a folder outside the repository, so that the messages are not published.")
        return 2
    folder.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        f = folder / name
        if "--check" not in sys.argv:
            with urllib.request.urlopen(SOURCE + name, timeout=60) as r:
                f.write_bytes(r.read())
        if hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            print(f"{name}: not the file that the papers used")
            return 1
        print(f"{name}: the file that the papers used")

    from e14_haiti import sample as haiti
    from e24_unseen import sample as unseen

    first = [r["id"] for r in haiti(folder, "held", (40, 40, 60))[0]]
    second = [r[0] for r in unseen(folder)]
    same = True
    for model in ("gpt-oss-120b", "gpt-oss-20b"):
        ours = [r["id"] for r in published(f"e14_held_original_{model}")]
        theirs = [r["id"] for r in published(f"e24_{model}") if r["group"] in ("rubble", "elsewhere", "unrelated")]
        a, b = sorted(first) == sorted(ours), sorted(second) == sorted(theirs)
        same &= a and b
        print(f"{model}: E14 sample of {len(first)} {'agrees' if a else 'DIFFERS'}, E24 sample of {len(second)} {'agrees' if b else 'DIFFERS'}")

    with (folder / "disaster_response_training.csv").open(encoding="utf-8") as f:
        english = {r["id"]: r["message"].lower() for r in csv.DictReader(f)}
    for model in ("gpt-oss-120b", "gpt-oss-20b"):
        rows = [r for r in published(f"e14_held_original_{model}") if r["group"] == "rescue"]
        rows = [r["level"] for r in rows if any(w in english[r["id"]] for w in RUBBLE)]
        levels = {k: rows.count(k) for k in sorted(set(rows))}
        print(f"{model}: {len(rows)} messages mention rubble or trapped people; messages at each level: {levels}")
    return int(not same)


if __name__ == "__main__":
    sys.exit(main())
