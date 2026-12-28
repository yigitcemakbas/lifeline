# How to repeat the experiments

You do not have to trust the papers. This page shows how to inspect every number, how to produce it again, and which results nobody can repeat exactly. A program for this is part of the repository.

| You want to | Do this | Time | Needs |
|---|---|---|---|
| look at the published numbers | open [`experiments/results`](experiments/results) | – | – |
| repeat a part of the simulations | `make reproduce-quick` | 8 min | Python |
| repeat all simulations | `make reproduce` | 1 h | Python |
| check the proofs | read [`docs/derivations.md`](docs/derivations.md), run E4, E23 and E29 | – | Python |
| repeat the measurements with real signalling | `python reproduce.py computer` in `experiments` | 11 min | Python |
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

## From a number to its evidence

1. **Experiment.** The papers name the experiment behind each result, for example E3. [`experiments/README.md`](experiments/README.md) lists all experiments and what they show.
2. **Result.** [`experiments/results`](experiments/results) contains the numbers of every experiment as JSON, including the unfavourable ones.
3. **Command.** [`experiments.json`](experiments/experiments.json) states for every experiment the commands with their settings, the files that it writes, and what it needs. The scripts are in [`experiments`](experiments). The fixed parameters are listed in Appendix B of the [extended paper](paper/Lifeline_paper.pdf).

## Repeating the simulations

```bash
cd experiments
../.venv/bin/python reproduce.py --list        # all experiments, with times and requirements
../.venv/bin/python reproduce.py E3            # one experiment
../.venv/bin/python reproduce.py exact         # all simulations
```

New results are written to `experiments/reproduced/`, and the published files are not changed. The program then compares both, value by value:

- **identical**: every value is equal.
- **same**: some values differ by less than one part in 10⁹, because processors round the last digits differently.
- **different**: the program names the largest difference and ends with an error.

The simulations start from fixed random numbers, so they have to give the same numbers.

A test of the simulation by itself cannot show that its assumptions are right. Three things help to judge them: experiment E30 is a second program that was written from the description alone, experiments E3, E9, E15, E26, E27, E31, and E33 to E37 vary the assumptions, and [the limitations](docs/limitations.md) state which of them are not supported by data.

### Record of repetitions

| Date | Computer | Python | Result |
|---|---|---|---|
| 27 December 2026 | Apple M3, macOS 15 | 3.14.4 | All 55 result files of the simulations that existed at this time had the published values (65,566 values). |
| 27 December 2026 | Linux computers of GitHub, [run 52166386956](https://github.com/yigitcemakbas/lifeline/actions/runs/52166386956) | 3.14 | All 60 result files of the simulations have the published values (68,474 values). |

Between the two repetitions, a rule of the gateway was changed: words that are not clear no longer lower a call whose caller has chosen the digit 1 or 2. The affected experiments were therefore calculated again, and experiments E33 to E37 were added. Of the 2,071 mean waits that changed, 2,025 changed by one second or less, and the largest change was 9 seconds.

GitHub also repeats the simulations on its own computers with Linux ([workflow](.github/workflows/reproduce.yml), [runs](https://github.com/yigitcemakbas/lifeline/actions/workflows/reproduce.yml)). These repetitions were started by the author of the project. A repetition by somebody else does not exist yet.

## What cannot be repeated exactly

| Experiments | Reason | What you can do |
|---|---|---|
| E6, E8, E10, E11, E20 | They measure running times and real network traffic on one computer. | Run `reproduce.py computer` and compare the size of the values. |
| E7, E14, E24, E5 with noise | The models run at Groq, which does not guarantee equal answers to equal requests. | Inspect the stored readings, or read the texts again. |
| E19 with telephones | It needs baresip and PJSIP. | Run `reproduce.py E19-phones`. |
| E25 | It needs Docker and a key from Groq. Its times vary, and the language model does not always give the same reading. | Run `reproduce.py E25`, or inspect the stored readings. |
| Assignment of labels | The labels were assigned once, with an AI tool. | Read them: `reference_labels.json`, `heldout.py`, `evaluation/answers.json`, and the sets `TRAPPED` and `OPEN` in `e24_unseen.py`. |

### Language and speech models

A free key from [Groq](https://console.groq.com) in the file `.env` is sufficient (`cp .env.example .env`). The free quota allows about 1,000 requests a day for each model, and the scripts wait or continue later.

```bash
cd experiments
../.venv/bin/python reproduce.py E7 E7-heldout                               # answers written for the project
../.venv/bin/python fetch_messages.py ../../haiti_messages                # real messages, from their publisher
../.venv/bin/python reproduce.py E14 E24 --haiti ../../haiti_messages
```

`fetch_messages.py` also works without a key. It checks that the files are the ones that the papers used, draws the samples again, and counts how many messages about rubble or trapped people reached each level.

The published readings were made with three versions of the instruction to the model. [`instructions/README.md`](experiments/instructions/README.md) states which reading belongs to which version and how to select it. The models are openai/gpt-oss-120b, openai/gpt-oss-20b and whisper-large-v3-turbo. The weights of all three are public, so the readings do not depend on Groq in principle: `LIFELINE_AI_URL` directs the gateway to any server that offers `/v1/chat/completions`.

The scenarios (E1) do not need a key, because the outputs of the models were recorded once and are replayed from [`scenarios/cache`](scenarios/cache). `make record` records them again.

### 5G network

```bash
cd experiments
docker build -t lifeline-5g-phones net5g
../.venv/bin/python reproduce.py E25
```

The other images are downloaded at the first start: `gradiant/open5gs:2.7.2`, `gradiant/ueransim:3.2.6` and `mongo:7.0`. The core network needs a privileged container to create its tunnel. [`net5g/README.md`](experiments/net5g/README.md) describes the parts. The language model reads the answers, so the file `.env` has to contain a key from Groq, and the container uses the client library in `.venv`. The test was run with Docker Desktop on macOS and needs zsh.

## If you get other numbers

Please open an [issue](https://github.com/yigitcemakbas/lifeline/issues) with the file `reproduced/report.json`. It names your system, your Python version and every difference. A result that cannot be reproduced is a finding, and the papers would have to be corrected.
