"""The documentation agrees with the repository: links, commands, options, and tables."""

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


def test_the_tables_of_the_simulator_are_current() -> None:
    page = text("docs/simulator.md")
    published = page.split(evaluation.MARKS[0])[1].split(evaluation.MARKS[1])[0]
    assert published.strip() == evaluation.full_report().strip()


def test_only_the_two_papers_are_published() -> None:
    papers = {f for f in tracked() if f.startswith("paper/")}
    assert papers <= {"paper/Lifeline_paper.pdf", "paper/Lifeline_short_paper.pdf"}
