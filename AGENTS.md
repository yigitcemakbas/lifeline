# AGENTS.md: working on Lifeline

Conventions for contributors and coding agents. Keep this file short.

## Setup and commands
```bash
python3 -m venv .venv && make install   # editable install with dev tools
cp .env.example .env                    # GROQ_API_KEY (free): the dashboard runs the AI live
make run                                # Streamlit dashboard
make check                              # ruff lint + format check, mypy, pytest
make gateway ARGS="--next-hop IP:PORT" # run Lifeline in the path of real calls
make check-ai                           # measure the live AI on realistic answers
make evaluate                           # replay recordings; compare with FCFS and no gateway
make record                             # re-record Whisper + Groq outputs (needs GROQ_API_KEY)
make audio                              # regenerate scenario audio from scripts (macOS + ffmpeg)
make fmt                                # auto-format + autofix
make check-claims                       # the papers state what the result files say
make reproduce-quick                    # repeat the quick experiments of the papers (see REPRODUCING.md)
```
Run `make check` before every commit. CI (`.github/workflows/ci.yml`) runs the same targets plus a wheel build.

## Commits, branches, PRs
- **Conventional Commits**: `<type>(<scope>): <summary>`. Types: `feat fix docs refactor test chore ci perf`. Scope: the module (`line`, `sip`, `gateway`, `ingestion`, `ai`, `optimization`, `simulation`, `dashboard`, `scenarios`) or `paper`/`docs`/`ci`. The template is in `.gitmessage` (`git config commit.template .gitmessage`).
- Small, self-contained commits may go straight to `main`. For larger work, open a branch and a PR using the template; the PR title must be a Conventional Commit (enforced in CI) and the PR is squash-merged.
- Update docs in the same change: `README.md` (introduction and main results), `docs/gateway.md` and `docs/simulator.md` (behaviour, options, tests), `docs/architecture.md` (design), `scenarios/README.md` (scenario schema). `tests/test_documentation.py` checks links, commands, options, and the results in the README.
- After a change of the simulator's order, update its tables with `python -m lifeline.evaluation --write docs/simulator.md`.

## The papers
- **Published results are never edited by hand.** `paper/experiments/results/` is written by the scripts, which `experiments.json` lists with their settings. A change under `lifeline/` that alters an exact experiment means that its results and the papers have to be updated in the same change.
- **Every main claim is checked.** `check_claims.py` fills its numbers from the results and looks for the sentence in the papers. Run it with `--write` after changing a claim, and `paper/build/derivations.py` after changing a proof or an axiom.
- **Do not commit texts of real people.** Result files store only the identifiers and readings of the Haiti messages (`docs/data.md`).

## The gateway comes first
`lifeline/gateway.py`, `line/` and `sip/` handle real calls; the simulator is secondary. In the gateway:
- **Software only.** No app, no hardware, nothing that has to be sent anywhere.
- **Only the order changes.** Calls are held and connected, never refused, never called back, never cut off.
- **The AI reads words; rules set the order.** It never sees the option chosen, a phone number or the line. Doubt, silence and AI failure never put anyone behind everyday calls.
- **Test with real calls.** Behaviour is proven over sockets with `tests/phones.py`, which must stay independent of `lifeline/sip`. Run `make check-ai` after touching the prompt and `make check-phones` after touching `lifeline/sip`.

## Architecture invariants of the simulator (do not break)
1. **Event-agnostic core.** Nothing under `lifeline/` may contain hazard-specific logic or words (`earthquake`, `quake`, `seismic`). This is enforced by `tests/test_scenarios.py`. Hazards and outages are described only in `scenarios/*.json`.
2. **Scenarios are data.** You add a scenario by adding a JSON file, not code. Scenario files never contain expected recommendations.
3. **AI vs deterministic separation.** The AI layer (`lifeline/ai/`) transcribes, interprets and synthesises: what a session is about, facts, incidents, dependencies, contradictions, gaps. It never ranks, admits, computes capacity, or decides feasibility. `lifeline/optimization/` contains no model calls.
4. **Evidence or it didn't happen.** Every AI fact carries verbatim evidence references, which are validated against the source text. Facts are labelled `verified`, `reported` or `inferred`. Unknowns stay unknown.
5. **Fail-safe priority.** Rule-based pre-triage sets a floor that AI uncertainty or AI failure cannot lower; a session awaiting analysis is held above routine traffic. Connected sessions are never pre-empted, routine traffic is never reordered among itself, and nothing is dropped.
6. **Explicit decision authority.** Interventions are approved either by an operator or, in automatic mode, by the engine in plan order; every decision is logged with its actor and reason. All interventions are simulated: there are no real network integrations, and the UI says so.
7. **Live AI, reproducible evaluation.** The dashboard always runs Whisper and the Groq models live; there is no offline or rules-only mode. The evaluation and CI replay `scenarios/cache/`, which must be real output from `make record`, never hand-written; replay is strict (a missing or stale entry is an error).
8. **Every channel end to end.** Each `Channel` has exactly one adapter, appears in the scenarios, and is tested through interception, analysis, ranking and admission (`tests/test_ingestion.py`).

## Code style
- Python 3.12+, typed, pydantic models in `lifeline/models.py` as the single source of truth.
- Keep modules small and testable. The engine (`lifeline/simulation/engine.py`) has no Streamlit imports.
- Tests live in `tests/`; the AI services are replaced by deterministic test doubles (`tests/fakes.py`), so tests make no network calls.
