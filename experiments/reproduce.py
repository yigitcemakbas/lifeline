"""Run the experiments of the papers again and compare the new numbers with the published ones.

    python reproduce.py --list           what there is, what it needs, and how long it took here
    python reproduce.py quick            the exact experiments that take less than two minutes each
    python reproduce.py exact            every experiment that needs no service and no special program
    python reproduce.py computer         real sockets and running times (close other programs)
    python reproduce.py E3 E13           single experiments
    python reproduce.py exact --compare  only compare what an earlier run has written

New results go to `reproduced/` and never overwrite the published ones in `results/`. An "exact" experiment starts from fixed
random numbers, so it has to give the same numbers again. The others depend on a computer, on a service or on other programs, so their
numbers are shown and not judged. The exit code is 1 if an exact experiment fails or gives other numbers.
`experiments.json` lists every experiment with its commands, its settings, the files it writes and what it is evidence for."""

import argparse
import json
import math
import os
import platform
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PUBLISHED = HERE / "results"
KINDS = {
    "exact": "gives the same numbers again",
    "computer": "depends on the computer",
    "service": "needs the language or speech service, whose answers vary",
    "phones": "needs two SIP telephones",
    "docker": "needs Docker",
}
ROUNDING = 1e-9  # relative; other processors may round the last digits differently
QUICK_S = 120


def differences(old, new, path=""):
    """Yield (path, old, new, relative difference) for every value that is not the same."""
    if isinstance(old, bool) or isinstance(new, bool) or old is None or new is None:
        if old is not new:
            yield path, old, new, math.inf
    elif isinstance(old, (int, float)) and isinstance(new, (int, float)):
        if old != new and not (math.isnan(old) and math.isnan(new)):
            yield path, old, new, abs(old - new) / max(abs(old), abs(new))
    elif isinstance(old, dict) and isinstance(new, dict):
        for k in old.keys() | new.keys():
            if k in old and k in new:
                yield from differences(old[k], new[k], f"{path}/{k}")
            else:
                yield f"{path}/{k}", old.get(k), new.get(k), math.inf
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            yield path, f"{len(old)} items", f"{len(new)} items", math.inf
        for i, (a, b) in enumerate(zip(old, new, strict=False)):
            yield from differences(a, b, f"{path}/{i}")
    elif old != new:
        yield path, old, new, math.inf


def values(x) -> int:
    if isinstance(x, dict):
        return sum(map(values, x.values()))
    return sum(map(values, x)) if isinstance(x, list) else 1


def compare(name: str, out: Path) -> dict:
    new = out / f"{name}.json"
    if not new.exists():
        return dict(file=name, result="missing")
    a, b = (json.loads(f.read_text(encoding="utf-8")) for f in (PUBLISHED / f"{name}.json", new))
    diff = sorted(differences(a, b), key=lambda d: -d[3])
    r = dict(file=name, values=values(a), differ=len(diff))
    if not diff:
        return r | dict(result="identical")
    path, old, now, rel = diff[0]
    r |= dict(result="same" if rel <= ROUNDING else "different")
    return r | dict(largest=dict(at=path, published=old, now=now))


def missing(needs: list[str], haiti: str | None) -> list[str]:
    def there(n: str) -> bool:
        if n == "GROQ_API_KEY":
            env = HERE.parent / ".env"
            text = env.read_text(encoding="utf-8") if env.exists() else ""
            return bool(os.environ.get(n)) or any(
                line.startswith(n + "=") and line.strip() != n + "=" for line in text.splitlines()
            )
        return haiti is not None if n == "haiti" else shutil.which(n) is not None

    return [n for n in needs if not there(n)]


def run(e: dict, out: Path, haiti: str | None) -> tuple[float, bool]:
    env = os.environ | {"LIFELINE_RESULTS": str(out), "PYTHONUNBUFFERED": "1"}
    start, ok = time.monotonic(), True
    for r in e["runs"]:
        # A script that finds its own earlier output may continue from it, so it starts clean
        for w in r["writes"]:
            (out / f"{w}.json").unlink(missing_ok=True)
        args = [a.format(haiti=haiti, out=out) for a in shlex.split(r["command"])]
        log = out / "logs" / f"{r['writes'][0]}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("w", encoding="utf-8") as f:
            code = subprocess.run(
                [sys.executable, *args], cwd=HERE, env=env, stdout=f, stderr=subprocess.STDOUT
            ).returncode
        if code:
            print(f"  {e['id']}: `{r['command']}` ended with code {code}, see {log}", flush=True)
            ok = False
    return time.monotonic() - start, ok


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("what", nargs="*", help="quick, a kind of experiment, or names such as E3")
    p.add_argument("--list", action="store_true", help="list the experiments and stop")
    p.add_argument("--compare", action="store_true", help="compare without running anything")
    p.add_argument("--out", type=Path, default=HERE / "reproduced", help="folder for new results")
    p.add_argument("--haiti", help="folder that fetch_messages.py has filled")
    a = p.parse_args()
    out = a.out.resolve()
    if out == PUBLISHED:
        p.error("--out must not be the folder with the published results")
    todo = json.loads((HERE / "experiments.json").read_text(encoding="utf-8"))
    if a.list or not a.what:
        for e in todo:
            took = f"{e['seconds'] / 60:5.1f} min" if e.get("seconds") else "        -"
            needs = f" (needs {', '.join(e['needs'])})" if e.get("needs") else ""
            print(f"{e['id']:<12}{e['kind']:<10}{took}  {e['title']}{needs}")
        print("\n" + "\n".join(f"{k}: {v}" for k, v in KINDS.items()))
        return 0
    known = {e["id"].lower() for e in todo} | set(KINDS) | {"quick"}
    if wrong := [w for w in a.what if w.lower() not in known]:
        p.error(f"unknown: {', '.join(wrong)} (see --list)")
    want = {w.lower() for w in a.what}
    pick = [
        e
        for e in todo
        if e["id"].lower() in want
        or e["kind"] in want
        or ("quick" in want and e["kind"] == "exact" and e.get("seconds", QUICK_S) < QUICK_S)
    ]
    haiti = str(Path(a.haiti).resolve()) if a.haiti else None
    out.mkdir(parents=True, exist_ok=True)
    report, bad = [], False
    for e in pick:
        if not a.compare:
            if lack := missing(e.get("needs", []), haiti):
                print(f"{e['id']:<12}skipped, needs {', '.join(lack)}", flush=True)
                report.append(dict(id=e["id"], kind=e["kind"], skipped=lack))
                continue
            print(f"{e['id']:<12}{e['title']} ...", flush=True)
            took, ok = run(e, out, haiti)
        else:
            took, ok = None, True
        files = [compare(w, out) for r in e["runs"] for w in r["writes"]]
        report.append(dict(id=e["id"], kind=e["kind"], seconds=took, files=files))
        fine = ok and all(f["result"] in ("identical", "same") for f in files)
        if e["kind"] == "exact":
            bad |= not fine
        for f in files:
            line = f"  {f['file']:<34}{f['result']}"
            if "values" in f:
                line += f", {f['values'] - f['differ']} of {f['values']} values unchanged"
            if "largest" in f and f["result"] == "different":
                x = f["largest"]
                line += f"; for example {x['at']}: {x['published']} published, {x['now']} now"
            print(line, flush=True)
        if took is not None:
            print(f"  took {took:.0f} s", flush=True)
    machine = dict(system=platform.platform(), python=platform.python_version())
    summary = dict(date=time.strftime("%Y-%m-%d"), **machine, experiments=report)
    (out / "report.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    exact = [f for r in report if r["kind"] == "exact" for f in r.get("files", [])]
    if exact:
        good = sum(f["result"] in ("identical", "same") for f in exact)
        print(f"\n{good} of {len(exact)} exact result files have the published numbers.")
    print(f"Report: {out / 'report.json'}")
    return int(bad)


if __name__ == "__main__":
    sys.exit(main())
