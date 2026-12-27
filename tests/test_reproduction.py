"""The experiments of the papers can be run again, and the papers say what the results say."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
EXPERIMENTS = PAPER / "experiments"
sys.path.insert(0, str(EXPERIMENTS))

import reproduce  # noqa: E402

LIST = json.loads((EXPERIMENTS / "experiments.json").read_text(encoding="utf-8"))
# Readings made with an earlier instruction, explained in instructions/README.md
ARCHIVE = {
    "e14_dev_first_gpt-oss-120b",
    "e14_dev_original_gpt-oss-120b",
    "e7c_dev_gpt-oss-120b",
    "e7c_dev_gpt-oss-20b",
    "e7c_gpt-oss-120b",
    "e7c_held_gpt-oss-20b",
}


def script(name: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PAPER / name), *args],
        cwd=EXPERIMENTS,
        env=os.environ | env,
        capture_output=True,
        text=True,
    )


def test_every_result_has_a_command_and_every_command_a_result() -> None:
    written = [w for e in LIST for r in e["runs"] for w in r["writes"]]
    assert len(written) == len(set(written))
    stored = {f.stem for f in (EXPERIMENTS / "results").glob("*.json")}
    assert stored == set(written) | ARCHIVE
    for e in LIST:
        assert e["kind"] in reproduce.KINDS
        for r in e["runs"]:
            assert (EXPERIMENTS / r["command"].split()[0]).exists()


def test_the_papers_state_what_the_results_say() -> None:
    done = script("experiments/check_claims.py")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("name", ["example", "e5_speech", "e7b_report"])
def test_an_exact_experiment_gives_the_published_numbers_again(name: str, tmp_path: Path) -> None:
    done = script(f"experiments/{name}.py", LIFELINE_RESULTS=str(tmp_path))
    assert done.returncode == 0, done.stderr
    assert reproduce.compare(name, tmp_path)["result"] in ("identical", "same")


def test_a_changed_number_is_noticed() -> None:
    old = {"wait": 25.0, "ci": [24.0, 26.0], "none": None}
    assert list(reproduce.differences(old, {"wait": 25.0, "ci": [24.0, 26.0], "none": None})) == []
    (path, *_, size), *rest = reproduce.differences(old, old | {"ci": [24.0, 27.0]})
    assert path == "/ci/1" and size > reproduce.ROUNDING and not rest
    assert [d[0] for d in reproduce.differences(old, {"wait": 25.0, "ci": [24.0]})]


def test_the_instruction_in_use_is_the_latest_of_the_documented_ones() -> None:
    from lifeline.line.reading import SYSTEM

    text = (EXPERIMENTS / "instructions" / "instruction_3.txt").read_text(encoding="utf-8")
    assert text == SYSTEM


def test_the_derivations_are_those_of_the_paper(tmp_path: Path) -> None:
    done = script("build/derivations.py", str(tmp_path / "derivations.md"))
    assert done.returncode == 0, done.stderr
    new = (tmp_path / "derivations.md").read_text(encoding="utf-8")
    assert new == (ROOT / "docs" / "derivations.md").read_text(encoding="utf-8")


def test_the_repository_holds_no_message_of_a_real_person() -> None:
    allowed = {"id", "group", "kind", "reading", "level", "level_without_ai", "danger_words"}
    allowed |= {"risk", "injured", "quoted", "understood"}
    for f in (EXPERIMENTS / "results").glob("e[12]4*.json"):
        if f.stem == "e24b_repeat":
            continue
        for row in json.loads(f.read_text(encoding="utf-8"))["rows"]:
            assert set(row) <= allowed, f.name
            assert not {"quote", "meaning", "summary"} & set(row.get("reading") or {}), f.name
