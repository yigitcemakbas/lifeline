# How to check the claims and repeat the experiments

You do not have to trust the papers. This page shows how to inspect every number, how to produce it again, and which results nobody can repeat exactly. A program for this is part of the repository.

| You want to | Do this | Time | Needs |
|---|---|---|---|
| see which evidence belongs to which claim | read [`CLAIMS.md`](paper/experiments/CLAIMS.md) | – | – |
| check that the papers state what the result files say | `make check-claims` | 1 s | Python |
| repeat a part of the simulations | `make reproduce-quick` | 8 min | Python |
| repeat all simulations | `make reproduce` | 1 h | Python |
| check the proofs | read [`docs/derivations.md`](docs/derivations.md), run E4, E23 and E29 | – | Python |
| repeat the measurements with real signalling | `python reproduce.py computer` in `paper/experiments` | 11 min | Python |
| repeat the readings of the language models | see [below](#language-and-speech-models) | hours, because the free quota is small | Groq key |
| repeat the test in a 5G network | see [below](#5g-network) | 20 min | Docker |

The times were measured on a laptop with an Apple M3 processor and 8 GB of memory.

## Setup

```bash
git clone https://github.com/yigitcemakbas/lifeline.git
cd lifeline
python3 -m venv .venv
.venv/bin/pip install -r requirements-lock.txt
.venv/bin/pip install --no-deps -e .
```

`requirements-lock.txt` holds the versions that produced the published results, with Python 3.14.4. Python 3.12 or later is sufficient. If a version of the list is not available for your Python, `make install` installs current versions instead.

## The three steps from a claim to its evidence

1. **Claim.** [`CLAIMS.md`](paper/experiments/CLAIMS.md) lists the main claims with the sentence of the paper, the experiment and the result file. It includes the unfavourable ones. `check_claims.py` calculates the numbers from the result files and looks for the finished sentence in the paper, so the list cannot contain a number that the results do not support.
2. **Result.** [`paper/experiments/results`](paper/experiments/results) contains the numbers of every experiment as JSON. All numerical tables and charts of the papers are produced from these files by `paper/build/tables.py` and `paper/build/charts.py`.
3. **Experiment.** [`experiments.json`](paper/experiments/experiments.json) states for every experiment the commands with their settings, the files that it writes, what it needs and what it shows. The scripts are in [`paper/experiments`](paper/experiments), and each begins with a description. The fixed parameters are listed in Appendix B of the extended paper.

## Repeating the simulations

```bash
cd paper/experiments
../../.venv/bin/python reproduce.py --list        # all experiments, with times and requirements
../../.venv/bin/python reproduce.py E3            # one experiment
../../.venv/bin/python reproduce.py exact         # all simulations
```

New results are written to `paper/experiments/reproduced/`, and the published files are not changed. The program then compares both, value by value:

- **identical**: every value is equal.
- **same**: some values differ by less than one part in 10⁹, because processors round the last digits differently.
- **different**: the program names the largest difference and ends with an error.

The simulations start from fixed random numbers, so they have to give the same numbers. `check_claims.py --results reproduced` compares the papers with *your* results.

A test of the simulation by itself cannot show that its assumptions are right. Three things help to judge them: experiment E30 is a second program that was written from the description alone, experiments E3, E9, E15, E26, E27 and E31 vary the assumptions, and [the limitations](docs/limitations.md) state which of them are not supported by data.

### Record of repetitions

| Date | Computer | Python | Result |
|---|---|---|---|
| 27 December 2026 | Apple M3, macOS 15 | 3.14.4 | All 55 result files of the simulations have the published values (65,566 values). |

GitHub also repeats the simulations on its own computers with Linux ([workflow](.github/workflows/reproduce.yml), [runs](https://github.com/yigitcemakbas/lifeline/actions/workflows/reproduce.yml)). These repetitions were started by the author of the project. A repetition by somebody else does not exist yet.

## What cannot be repeated exactly

| Experiments | Reason | What you can do |
|---|---|---|
| E6, E8, E10, E11, E20 | They measure running times and real network traffic on one computer. | Run `reproduce.py computer` and compare the size of the values. |
| E7, E14, E24, E5 with noise | The models run at Groq, which does not guarantee equal answers to equal requests. | Inspect the stored readings, or read the texts again. |
| E19 with telephones | It needs baresip and PJSIP. | Run `reproduce.py E19-phones`. |
| E25 | It needs Docker, and its times vary. | Run `reproduce.py E25`. |
| Literature search | The database grows. | Compare your hits with `literature_hits.json`; the decisions are in `literature_screening.json`. |
| Assignment of labels | The labels were assigned once, with an AI tool. | Read them: `reference_labels.json`, `heldout.py`, `evaluation/answers.json`, and the sets `TRAPPED` and `OPEN` in `e24_unseen.py`. |

### Language and speech models

A free key from [Groq](https://console.groq.com) in the file `.env` is sufficient (`cp .env.example .env`). The free quota allows about 1,000 requests a day for each model, and the scripts wait or continue later.

```bash
cd paper/experiments
../../.venv/bin/python reproduce.py E7 E7-heldout                               # answers written for the project
../../.venv/bin/python fetch_messages.py ../../../haiti_messages                # real messages, from their publisher
../../.venv/bin/python reproduce.py E14 E24 --haiti ../../../haiti_messages
```

`fetch_messages.py` also works without a key. It checks that the files are the ones that the papers used, draws the samples again, and counts how many messages about rubble or trapped people reached each level.

The published readings were made with three versions of the instruction to the model. [`instructions/README.md`](paper/experiments/instructions/README.md) states which reading belongs to which version and how to select it. The models are openai/gpt-oss-120b, openai/gpt-oss-20b and whisper-large-v3-turbo. The weights of all three are public, so the readings do not depend on Groq in principle: `LIFELINE_AI_URL` directs the gateway to any server that offers `/v1/chat/completions`.

The scenarios (E1) do not need a key, because the outputs of the models were recorded once and are replayed from [`scenarios/cache`](scenarios/cache). `make record` records them again.

### 5G network

```bash
cd paper/experiments
docker build -t lifeline-5g-phones net5g
../../.venv/bin/python reproduce.py E25
```

The other images are downloaded at the first start: `gradiant/open5gs:2.7.2`, `gradiant/ueransim:3.2.6` and `mongo:7.0`. The core network needs a privileged container to create its tunnel. [`net5g/README.md`](paper/experiments/net5g/README.md) describes the parts. The test was run with Docker Desktop on macOS and needs zsh.

## Building the papers

```bash
cd paper/build
python3 charts.py && python3 diagrams.py && ./png.sh     # figures, needs Google Chrome
./short.sh                                               # short paper
python3 build.py ../Lifeline_paper.docx && python3 topdf.py ../Lifeline_paper.docx ../Lifeline_paper.pdf
```

The Word files can be built with any Python 3.12. The PDF files and the images need macOS. `../../.venv/bin/python derivations.py` writes `docs/derivations.md`.

## If you get other numbers

Please open an [issue](https://github.com/yigitcemakbas/lifeline/issues) with the file `reproduced/report.json`. It names your system, your Python version and every difference. A result that cannot be reproduced is a finding, and the papers would have to be corrected.
