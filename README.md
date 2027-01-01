# Lifeline

**Content-based admission ordering for congested emergency communications**

[![CI](https://github.com/yigitcemakbas/lifeline/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/yigitcemakbas/lifeline/actions/workflows/ci.yml)

When more people call than a network can carry, the network has to decide who is connected first. Today it generally connects calls in the order in which they arrive, so a call on which a life depends waits behind a call that could be made hours later. Lifeline is a research project that examines a different rule and implements it for voice calls.

> **When a network cannot connect everybody, what is at stake should decide who is connected first, and not who called first. This order should be maintained however little of the network is left.**

[Papers](#the-two-papers) · [Axioms](#the-six-axioms) · [Mathematics](#the-mathematical-framework) · [Architecture](#architecture) · [Results](#results) · [Limitations](#limitations) · [Getting started](#getting-started) · [Repository](#repository-guide) · [Reproduce the results](REPRODUCING.md)

> [!IMPORTANT]
> Lifeline is a research prototype. The papers have not been peer reviewed, and the results come from simulations and laboratory tests. Lifeline has not been tested with an operator, with a real radio cell, with mobile telephones, or with users, and it must not be used for real emergencies.

## The two papers

Both papers describe the same work and make the same main claims. They differ in their length and purpose.

| | Short paper | Extended paper |
|---|---|---|
| **Read** | [**PDF, 31 pages**](paper/Lifeline_short_paper.pdf) | [**PDF, 231 pages**](paper/Lifeline_paper.pdf) |
| **Download** | [PDF](https://github.com/yigitcemakbas/lifeline/raw/main/paper/Lifeline_short_paper.pdf) (0.9 MB) | [PDF](https://github.com/yigitcemakbas/lifeline/raw/main/paper/Lifeline_paper.pdf) (8 MB) |
| **Preprint** | Research Square, [doi:10.21203/rs.3.rs-12242603/v1](https://doi.org/10.21203/rs.3.rs-12242603/v1) | – |
| **Purpose** | The argument from the axioms to the main results, for readers who want to understand and assess the work | The complete documentation, for readers who want to examine, repeat, or extend a part of the work |
| **Contains in addition** | – | The full literature review, all experiments with their parameters, further propositions, the design of the simulator, the technical documentation, and the commands of the experiments |

| Question | Short paper | Extended paper |
|---|---|---|
| Why should content determine the order? | Sections 1 and 3 | Sections 1 and 3 |
| What existed before, and what is new? | Section 2 | Section 2, Appendix G |
| How does the system work? | Section 4 | Sections 5 to 7, Appendix C |
| Under which conditions does the order help or harm? | Section 5 | Section 6.11, Appendix A |
| How was it tested, and with which results? | Sections 6 and 7 | Sections 8 and 9, Appendix B |
| What do the results mean, and what remains open? | Section 8 | Sections 10 to 12 |

The papers number their propositions differently, and [the page with the proofs](docs/derivations.md) lists the corresponding numbers.

## The problem

After the Great East Japan Earthquake of 2011, voice traffic in the network of NTT DoCoMo rose to 50 to 60 times its usual volume, and operators restricted up to 70% to 95% of voice calls, as the Japanese Ministry of Internal Affairs and Communications reported. A disaster thus increases demand while it damages the network that has to meet it.

Networks already give preference to emergency numbers and to users who were registered in advance. However, people in danger also call relatives, neighbours, or colleagues who could help them, and these calls do not receive any preference. The network cannot recognise their urgency, because it decides before anybody has said what the call is about.

The proposition has to hold in every state of a damaged network. The less gets through, the less Lifeline knows about each call, but the same rules determine the order:

| State of the network | What can reach Lifeline | What determines the place of a call |
|---|---|---|
| Capacity for everybody | Call requests | An order is not needed, and the call is connected immediately |
| Congested | Call requests, and answers in words | A language model reads the words, and fixed rules determine the place |
| Hardly anything gets through | Short messages, for example a single digit | The fixed rules alone |
| Station failed | Requests that arrived earlier or on another path | The same rules, and the order is kept until the station returns |
| Telephone without any contact | Nothing | Lifeline cannot help |

## The six axioms

The order is derived from six axioms, which state principles that any prioritization of emergency calls should fulfil, whichever system performs it. The axioms are value judgements. They cannot be proved, and a reader who rejects one of them can see in the table which part of the order would lose its reason.

| Axiom | Statement, abridged | Consequence for the order |
|---|---|---|
| 1. Relevance | Priority depends on the harm that waiting can cause, and not on status, payment, or the time of arrival. | The content of a request determines its priority. |
| 2. Primacy of life | An immediate threat to life takes precedence over every lesser harm, and lesser harms cannot be added up to outweigh it. | The order consists of levels and not of a weighted score. |
| 3. Equal claims | Among people whose need is equally severe, whoever would otherwise wait longest for *help* takes precedence. | The travel time of help counts as time already waited. |
| 4. Precaution | Missing information about a danger is not evidence that there is no danger. | Silence and doubt are placed above calls that are known to be able to wait. |
| 5. Constancy | The claim of one request relative to another does not depend on the capacity of the network. | The same rules apply during congestion and outages. |
| 6. Accountability | The order is decided by rules that are fixed in advance, and every reason is open to inspection. | A language model may provide evidence, but it does not determine the order. |

The full statements, their justification, and an order that violates each axiom are in [Axioms, model, propositions and proofs](docs/derivations.md#32-the-six-axioms).

## The mathematical framework

The gateway connects the waiting call with the smallest key, whose entries are compared from left to right:

```math
k_i = (\ell_i,\; 1 - e_i,\; a_i - \delta_i,\; a_i)
```

Here $\ell_i$ is the level of call $i$ from 1 to 5, $e_i$ is 1 if a danger was described in words, or if an emergency number was dialled and the caller did not deny a danger, and 0 otherwise, $a_i$ is the time of the call, and $\delta_i$ is the time that help needs to reach the caller.

The analysis asks when such an order helps people in danger and when it harms them. Let $S_k$ be the share of callers in danger who are placed at level $k$ or a higher one, $Q_k$ the same share of all callers, $W_k$ the mean wait at level $k$, and $\tau$ the mean patience. In comparison with first come, first served (FCFS), callers in danger then wait less by

```math
G = \sum_{k=1}^{K-1} (S_k - Q_k)(W_{k+1} - W_k), \qquad G \ge 0 \;\text{ if }\; S_k \ge Q_k \text{ for every } k,
```

and the share of them who give up decreases by $G / \tau$. This holds for any course of demand and capacity, including outages, and for any distribution of the call durations, but it requires that patience is exponentially distributed, that the urgency is known at the time of the call, and that callers in danger do not differ from others in the times of their calls or in their distance to help.

| Result | Extended paper | Short paper |
|---|---|---|
| Admission over a damaged network produces the lexicographically largest set of requests that fits. | [Proposition 1](docs/derivations.md#68-admission-over-a-capacity-network) | – |
| Below saturation, a classifier helps people in danger if and only if its sensitivity exceeds its false-alarm rate. | [Proposition 2](docs/derivations.md#6112-imperfect-classification) | Proposition 1 |
| No order can protect silent people in danger without also rewarding silence. | [Proposition 3](docs/derivations.md#6114-silence-and-honesty) | – |
| Connecting the smallest $a_i - \delta_i$ first makes the times until help as equal as possible, which is not the same as the largest number of survivors. | [Proposition 4](docs/derivations.md#6115-order-within-a-level) | Proposition 4 |
| The gain of people in danger in a backlog after an outage has a closed form. | [Proposition 5](docs/derivations.md#6116-overload-and-the-backlog-after-an-outage) | Proposition 2 |
| The formula for $G$ above holds if callers give up. | [Proposition 6](docs/derivations.md#6117-callers-who-give-up) | Proposition 3 |

Propositions 2, 4, 5, and 6 of the extended paper were compared with simulations, a Markov chain, or all possible orders in small cases. An expert in queueing theory has not examined the proofs.

## Architecture

```mermaid
flowchart TB
    U["Calls and short messages"]
    W["<b>1. Learn from words</b><br>read by the language model"]
    D["<b>1. Learn without words</b><br>digit, number, line, location"]
    O["<b>2. Set the order</b><br>level, distance to help, waiting time"]
    K["<b>3. Keep the order</b><br>hold calls and notice failure and return"]
    N["Congested, failed, or returning network"]
    U --> W --> O
    U --> D --> O
    O --> K --> N
```

If a channel is free, a call is connected immediately. Otherwise Lifeline performs three tasks:

1. **Learn what is at stake.** The call is held and not refused, and the caller receives a text message that asks for the reason for the call. The answer can be the digit 1, 2, or 3, a few words in any language, or both. A language model reads the words, whereas a digit alone is never sent to a model.
2. **Set the order.** Fixed rules assign the call to one of five levels: a life is at risk, a registered line of a hospital or rescue service, an injury or a lack of essentials, an unclear or missing answer, and a call that can wait. Within the levels for dangers and injuries, the travel time of help counts as time already waited.
3. **Keep the order.** The same call is connected when its turn comes. The gateway notices by itself that a station has failed or returned, and places survive a telephone that hangs up, an outage, and a restart. Connected calls are not interrupted.

The language model states what words mean. It does not learn which digit was chosen, and it neither sees nor sets the order. If it fails or falls behind, the digit and the rules determine the place.

The project consists of two programs, which should not be confused:

| | Gateway | Simulator |
|---|---|---|
| What it orders | Voice calls | Calls, messages, data links, and rescue radio |
| Network | Real signalling (SIP, which 4G and 5G voice calls use) | Simulated, with invented disasters |
| Status | Works with software telephones and in a 5G network that runs in software | A research tool with a dashboard |
| Documentation | [The gateway](docs/gateway.md) | [The simulator](docs/simulator.md) |

[Architecture](docs/architecture.md) describes the design of both programs and the reasons for it.

## Implementation

The software is written in Python 3.12 with type annotations.

| Part | Code | Tests |
|---|---|---|
| Levels and key of the order | [`lifeline/line/priority.py`](lifeline/line/priority.py) | [`test_axioms.py`](tests/test_axioms.py), all 4,040 combinations of signals |
| Waiting line, places, answers | [`lifeline/line/core.py`](lifeline/line/core.py) | [`test_line.py`](tests/test_line.py) |
| Travel time of help | [`lifeline/line/help.py`](lifeline/line/help.py) | [`test_help.py`](tests/test_help.py) |
| Reading of answers, protection against manipulation | [`lifeline/line/reading.py`](lifeline/line/reading.py) | [`test_reading.py`](tests/test_reading.py) |
| Detection of failed and returning stations | [`lifeline/line/room.py`](lifeline/line/room.py) | [`test_room.py`](tests/test_room.py) |
| SIP server | [`lifeline/sip/`](lifeline/sip) | [`test_gateway_calls.py`](tests/test_gateway_calls.py), with real SIP calls |
| Admission over a damaged network (simulator) | [`lifeline/optimization/admission.py`](lifeline/optimization/admission.py) | [`test_admission.py`](tests/test_admission.py) |

## Results

All waits below are means from simulations that run the ordering code of the gateway. The demand is 1.5 times the capacity unless stated otherwise, 60% of the callers answer the question, and the language model is assumed to recognise 95% of the dangers. These shares are assumptions and not measurements. The random networks (E16) were calculated with the simulator and a recognition of 90%.

**When Lifeline helps people in danger**

| Situation | Lifeline | Compared with | Experiment |
|---|---|---|---|
| Congested station | 25 s | 278 s with FCFS | E3 |
| Only a digit gets through, all digits correct | 23 s | 278 s with FCFS | E28 |
| Only a digit gets through, 20% of them wrong | 73 s | 278 s with FCFS | E28 |
| After an outage of 20 minutes | 71 s | 292 s with FCFS | E13 |
| Few answers, wrong digits, lies, and a poor reading of the words together | 102 s | 277 s with FCFS | E35 |
| Full lines of an emergency centre, whose callers have all dialled the same number | 69 s | 278 s with FCFS | E34 |
| Half of the people in danger dial an emergency number | 15 s | 149 s with priority for emergency numbers and registered lines | E15 |
| Connected within two minutes, 200 random damaged networks | 75% | 60% with that priority, 36% with FCFS | E16 |

**When the benefit shrinks or disappears**

| Situation | Result | Experiment |
|---|---|---|
| Nobody answers the question | People in danger wait 284 s, which is not better than FCFS. | E3 |
| Demand is three times the capacity | People in danger wait 187 s, compared with 646 s with FCFS. | E3 |
| Almost all answers of callers whose request can wait invent a danger, at three times the capacity | People in danger wait 673 s, compared with 643 s with FCFS. | E9 |
| People in danger call mostly at the beginning of a surge | They wait 160 s instead of 205 s under the unfavourable assumptions of E35. If few of them are recognised, they can wait longer than with FCFS. | E35, E36 |
| A cell lets 10% of the calls but most text messages through | People in danger wait 140 s, or 126 s if everybody who answers sends the text message first, compared with 299 s with FCFS. | E33 |
| Survival, if it falls exponentially with time | The head start for distant callers lowers the share of survivors by up to 1.4 percentage points when few channels remain. | E37 |
| Only 5% of the signalling messages get through | People in danger wait 277 s, compared with 320 s with FCFS. | E31 |
| Everybody in danger dials an emergency number | Lifeline and priority for emergency numbers lead to equal waits. | E15 |
| Callers whose request can wait | They wait 331 s instead of 277 s. Those who say so honestly wait 529 s, and those who stay silent wait 35 s. | E3 |
| Choice of the area that is reconnected first | Knowing the content of requests changed the choice in only 3 to 6 of 200 networks. | E16 |

**Real messages are harder than invented ones.** Of 21 messages from the earthquake of 2010 in Haiti that mention rubble or trapped people, the language model placed 10 at the highest level, 8 at other levels above requests that can wait, and 3 last. Not every one of these messages describes a person in danger, but the result shows that the assumed recognition of 95% is too favourable. With a recognition of 50%, people in danger wait 156 seconds.

**Tests of the gateway with real signalling.** In a [5G network that runs in software](experiments/net5g), ten calls waited for one channel, and the language model read the answers in six languages. The two callers in danger had called last and were connected first in 16 of 20 trials. In the other four, the model misjudged one answer, and one call was connected too early or too late. When the radio station failed for one minute, all waiting calls kept their places in ten of ten trials, and the caller in danger was connected first after its return in nine of them. [The gateway page](docs/gateway.md#what-has-been-tested) describes these tests and those with the software telephones baresip and PJSIP.

The numbers E3 to E37 denote the experiments. [The list of experiments](experiments/README.md) links each of them to its script, and [`experiments/results`](experiments/results) contains the numbers.

## Limitations

- **There was no test in a real network or with people.** How many people would answer, and how honestly, is unknown, although the benefit depends on it more than on anything else.
- **Radio channels were not tested.** If an operator reserves the radio resources before the request reaches the gateway, the order does not have any benefit.
- **Lifeline does not create capacity.** Every second that a person in danger gains is lost by other callers.
- **Silence is rewarded, and lies can remove the benefit,** as the table above shows.
- **A danger that the language model confidently reads as harmless is placed last,** and the rules do not detect this error.
- **One author designed, built, and evaluated the system with the help of an AI tool.** The scenarios, the invented answers, and the labels were prepared with this tool and were not checked by a second person. Nobody outside the project has repeated the experiments yet.

The [complete list](docs/limitations.md) contains 28 points and names the experiment that measured each limit, if there is one.

## Getting started

The software was tested on macOS and Linux. It requires Python 3.12 or later, `git`, and `make`.

```bash
git clone https://github.com/yigitcemakbas/lifeline.git
cd lifeline
python3 -m venv .venv
make install
```

**Without any key or account**, the following commands check the software:

```bash
make check              # style, types, and all tests, including real SIP calls on this computer
make evaluate           # compare the three admission policies in the simulator
make reproduce-quick    # repeat the quick experiments and compare every number, about 11 minutes
```

**With a free key from [Groq](https://console.groq.com)**, the language and speech models run as well:

```bash
cp .env.example .env    # enter the key as GROQ_API_KEY
make run                # dashboard of the simulator, in the browser
make gateway ARGS="--next-hop 127.0.0.1:5080"
```

The last command starts the gateway for SIP telephones that use `127.0.0.1:5060` as their outbound proxy, and `--next-hop` is the address of any SIP server. [The gateway page](docs/gateway.md#running-the-gateway) explains the options, the operator interface, and how to replace Groq by a model on your own server.

## Reproducing the experiments

One command repeats every simulation and compares each value with the published one:

```bash
make reproduce          # about one hour on a laptop
```

[REPRODUCING.md](REPRODUCING.md) explains the way from a claim to its evidence and states which results cannot be repeated exactly, for example because they depend on an external language service. [Data](docs/data.md) lists the origin of every data set.

## Repository guide

| Folder | Content |
|---|---|
| [`paper/`](paper) | The [short paper](paper/Lifeline_short_paper.pdf) and the [extended paper](paper/Lifeline_paper.pdf) as PDF files |
| [`experiments/`](experiments) | Scripts, settings, and results of all experiments ([guide](experiments/README.md)) |
| [`docs/`](docs) | [Gateway](docs/gateway.md), [simulator](docs/simulator.md), [architecture](docs/architecture.md), [axioms and proofs](docs/derivations.md), [data](docs/data.md), [limitations](docs/limitations.md) |
| [`lifeline/line/`](lifeline/line), [`lifeline/sip/`](lifeline/sip) | The gateway: order, reading of answers, saved places, operator interface, SIP |
| [`lifeline/optimization/`](lifeline/optimization), [`lifeline/simulation/`](lifeline/simulation), [`lifeline/ai/`](lifeline/ai), [`lifeline/ingestion/`](lifeline/ingestion), [`lifeline/dashboard/`](lifeline/dashboard) | The simulator: damaged networks, admission, clock, language and speech models, channels, user interface. The gateway shares the travel times and the list of danger words. |
| [`scenarios/`](scenarios) | The four invented scenarios, their synthetic voices, and recorded model outputs ([format](scenarios/README.md)) |
| [`evaluation/`](evaluation) | 48 labelled answers with which `make check-ai` measures the language model |
| [`tests/`](tests) | Test suite, including independent SIP telephones that place real calls |
| [`scripts/`](scripts) | Checks with real telephones and the live model, and the recording of scenarios |

## Citing, licence, and contributing

Please cite the short paper as follows:

> Akbas, Y. C. (2026). *Lifeline: Content-Based Admission Ordering for Congested Emergency Communications*. Preprint, Research Square. https://doi.org/10.21203/rs.3.rs-12242603/v1

The file [CITATION.cff](CITATION.cff) contains the citation, which GitHub also offers under *Cite this repository*.

Both papers in [`paper/`](paper) are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), so they may be shared and adapted if the author is credited. The source code is licensed under the [Apache License 2.0](LICENSE), so it may be used, changed, and distributed if the copyright and licence notices are kept and changed files are marked as changed.

The licence of the code does not cover the papers or the recordings in [`scenarios/audio`](scenarios/audio), whose synthetic voices may be used only for personal, non-commercial projects. [Data](docs/data.md#rights) states the terms of the recordings and of the other data.

Results that cannot be reproduced, errors in the proofs, and objections to an axiom are welcome as an [issue](https://github.com/yigitcemakbas/lifeline/issues). [CONTRIBUTING.md](CONTRIBUTING.md) describes how to report them and how to change the code.
