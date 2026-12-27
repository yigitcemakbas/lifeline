"""The documentation agrees with the repository: links, commands, options, and results."""

import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import pytest

from lifeline import evaluation, gateway

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted(
    p
    for p in ROOT.rglob("*.md")
    if not {".venv", "paper", "node_modules", ".pytest_cache", ".claude"}
    & set(p.relative_to(ROOT).parts)
)
OWN = "https://github.com/yigitcemakbas/lifeline"
FENCE = re.compile(r"^```.*?^```", re.M | re.S)


def text(page: str) -> str:
    return (ROOT / page).read_text(encoding="utf-8")


def anchors(page: Path) -> set[str]:
    """The names that GitHub gives to the headings of a page."""
    seen: Counter[str] = Counter()
    out = set()
    for heading in re.findall(r"^#{1,6} +(.+)$", FENCE.sub("", page.read_text("utf-8")), re.M):
        plain = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", heading).replace("`", "")
        name = re.sub(r"[^\w\- ]", "", plain.strip().lower()).replace(" ", "-")
        out.add(f"{name}-{seen[name]}" if seen[name] else name)
        seen[name] += 1
    return out


def tracked() -> set[str]:
    done = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True
    )
    files = set(done.stdout.split("\n")) - {""}
    return files | {str(p) for f in files for p in Path(f).parents}


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_every_link_leads_somewhere(page: Path) -> None:
    files = tracked()
    if not files:
        pytest.skip("not a git checkout")
    body = FENCE.sub("", page.read_text(encoding="utf-8"))
    for link in re.findall(r"\]\(([^)\s]+)\)", body):
        own = re.match(rf"{OWN}/(?:raw|blob|tree)/main/(.+)", link)
        if own:
            target, anchor = ROOT / own[1], ""
        elif re.match(r"\w+:", link):
            continue
        else:
            path, _, anchor = unquote(link).partition("#")
            target = (page.parent / path).resolve() if path else page
        name = str(target.relative_to(ROOT))
        assert name in files, f"{link} is not in the repository"
        if anchor:
            assert anchor in anchors(target), f"{link} names a heading that does not exist"


def test_every_make_command_exists() -> None:
    targets = set(re.findall(r"^([a-z][\w-]*):", text("Makefile"), re.M))
    for page in PAGES:
        body = page.read_text(encoding="utf-8")
        used = re.findall(r"^make ([a-z][\w-]*)", body, re.M) + re.findall(
            r"`make ([a-z][\w-]*)", body
        )
        assert set(used) <= targets, page


def test_the_gateway_page_lists_every_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        gateway.main(["--help"])
    options = set(re.findall(r"--[a-z][a-z-]+", capsys.readouterr().out)) - {"--help"}
    listed = set(re.findall(r"^\| `(--[a-z-]+)`", text("docs/gateway.md"), re.M))
    assert listed == options


def test_the_list_of_experiments_is_complete() -> None:
    experiments = json.loads(text("experiments/experiments.json"))
    rows = re.findall(r"^\| (\S+) \| ([^|]+) \| ([^|]+) \| \[", text("experiments/README.md"), re.M)
    assert rows == [(e["id"], e["title"], e["shows"]) for e in experiments]


def test_the_tables_of_the_simulator_are_current() -> None:
    page = text("docs/simulator.md")
    published = page.split(evaluation.MARKS[0])[1].split(evaluation.MARKS[1])[0]
    assert published.strip() == evaluation.full_report().strip()


def result(name: str):
    return json.loads(text(f"experiments/results/{name}.json"))


def test_the_results_in_the_readme_are_those_of_the_experiments() -> None:
    page = text("README.md")
    load, digit = result("e3_load"), result("e28_digit")["res"]
    wait = lambda at, rule, who="danger": round(load[at]["res"][rule][who]["wait"])  # noqa: E731
    fcfs = wait("1.5", "fcfs")
    right, wrong = (round(digit[f"1.5|digit|{x}"]["danger"]["wait"]) for x in ("0.0", "0.2"))
    everyday = [wait("1.5", rule, "everyday") for rule in ("lifeline", "fcfs")]
    outage = [
        round(result("e13_outage")[f"1.0|{rule}"]["groups"]["danger|waiting"]["wait"])
        for rule in ("lifeline", "fcfs")
    ]
    number = [
        round(result("e15_number")["res"][f"0.5|0.02|{rule}"]["danger"]["wait"])
        for rule in ("lifeline", "number")
    ]
    cells = result("e16_moderate_good")["cells"]
    share = [
        f"{cells[f'content|{r}']['L|all|2']['share']:.0%}" for r in ("content", "number", "arrival")
    ]
    lies = result("e22_lies")["res"]
    lied, honest = (
        round(lies[k]["danger"]["wait"]) for k in ("3.0|described|lifeline", "3.0|honest|fcfs")
    )
    lost = [
        round(result("e31_signalling_loss")["res"][f"0.05|{r}|danger"]["wait"])
        for r in ("lifeline", "fcfs")
    ]
    silent = round(result("e3_respond")["0"]["res"]["lifeline"]["danger"]["wait"])
    paid = result("e3b_detail")["1.5"]["groups"]
    told, quiet = (round(paid[f"everyday|{k}"]["lifeline"]["wait"]) for k in ("answered", "silent"))
    plans = [
        result(f"e16_{a}_{b}")["plans_differ"]
        for a in ("moderate", "severe")
        for b in ("good", "poor")
    ]
    half = round(result("e9_pessimistic")["everyday|0.5"]["groups"]["danger"]["wait"])
    for piece in (
        f"| Congested station | {wait('1.5', 'lifeline')} s | {fcfs} s with FCFS |",
        f"all digits correct | {right} s | {fcfs} s with FCFS |",
        f"20% of them wrong | {wrong} s | {fcfs} s with FCFS |",
        f"| After an outage of 20 minutes | {outage[0]} s | {outage[1]} s with FCFS |",
        f"dial an emergency number | {number[0]} s | {number[1]} s with priority",
        f"damaged networks | {share[0]} | {share[1]} with that priority, {share[2]} with FCFS |",
        f"People in danger wait {silent} s, which",
        f"wait {wait('3.0', 'lifeline')} s, compared with {wait('3.0', 'fcfs')} s with FCFS",
        f"wait {lied} s, compared with {honest} s with FCFS",
        f"wait {lost[0]} s, compared with {lost[1]} s with FCFS",
        f"They wait {everyday[0]} s instead of {everyday[1]} s.",
        f"wait {told} s, and those who stay silent wait {quiet} s",
        f"in only {min(plans)} to {max(plans)} of 200 networks",
        f"people in danger wait {half} seconds",
    ):
        assert piece in page


def test_only_the_two_papers_are_published() -> None:
    papers = {f for f in tracked() if f.startswith("paper/")}
    assert papers <= {"paper/Lifeline_paper.pdf", "paper/Lifeline_short_paper.pdf"}
