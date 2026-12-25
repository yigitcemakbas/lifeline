# Lifeline

**When a phone network is overloaded or half dead, Lifeline changes the order in which calls connect.**

Today a busy network refuses your call, and whoever redials at the right moment gets through. Someone with chest pain competes on equal terms with someone ordering a pizza. Lifeline holds every call in line instead of refusing it, asks each caller what is wrong, and connects the most urgent first.

It is software in the operator's call path: no app, no hardware.

## What happens to a call

1. **You press call.** If there is a free channel, your call connects at once and nobody asks you anything.
2. **If there is not, you wait in line.** Your phone keeps calling. The call is not refused.
3. **You get a text:** "What is wrong? 1: a life is in danger, 2: someone is injured or ill, 3: something else." If you do not answer, a second one follows that you can answer whenever you can.
4. **The AI reads your words,** in any language, and fixed rules set your place.
5. **When a channel frees up, the same call connects,** most urgent first. Calls already connected are never cut off.

If your phone is silent when your turn comes, the next person goes and you are back in your place as soon as it is heard again. If you hang up or your phone gives up, your place and your answer are kept for 30 minutes. Call again and you are back in it.

| Order | Who |
|---|---|
| 1 | A life is at risk, or an emergency number was called |
| 2 | A hospital, care home or rescue line the operator registered |
| 3 | Someone is injured or ill |
| 4 | Unclear: no answer yet, or the words do not match the option chosen |
| 5 | Everyday calls |

Inside a level, whoever has waited longest goes first. Doubt, silence and AI failure never put anyone behind everyday calls.

## It handles real calls

4G, 5G and internet calls are set up with SIP. `lifeline-gateway` is a SIP server that sits between the phones and the operator's own SIP server:

```
phone ──INVITE──► Lifeline ──INVITE──► operator's network ──► the person being called
          ◄── 182 Queued
          ◄── text: what is wrong?
          ──► answer ──► AI ──► place in line
```

```bash
lifeline-gateway --listen 192.0.2.10:5060 --next-hop 192.0.2.20:5060 --station cell-17=60
```

- **Stations.** The phone's station is read from the header 4G and 5G phones already send. The operator sets how many calls each can carry, live: `PUT /stations/cell-17 {"channels": 0}` when it goes down, and a higher number when it returns.
- **A station that is down** has zero channels. Calls that still reach Lifeline for it, through another station or by satellite, wait in line and connect in order when channels open.
- **See the line** at `GET /line`: who is waiting, in what order, and why. Callers appear under a reference, never a phone number.
- **Restarts lose nobody's place** with `--state <file>`.
- **Everything else passes through:** registrations, texts to other people, and calls in progress. Voice never passes through Lifeline.

### What has been tested

**With phone software other people wrote.** `make check-phones` runs the real program with the live AI, and calls through it with [baresip](https://github.com/baresip/baresip) and [PJSIP](https://www.pjsip.org) phones. With one channel, the person who writes about chest pain calls third and connects first. A phone that dies in line costs the next person 2 seconds. A phone that dies during a call gives its channel back in under a minute. In a separate run, both kinds of phone waited in line for 4 minutes and then connected.

**With many calls at once.** The test suite places real SIP calls over the network with its own phones, written separately from the server:

- 300 calls into 20 channels: all 30 people in danger connect before the other 270, and never more than 20 calls run at once.
- Every call completes on a network that loses a third of round trips.
- Hanging up, busy, no answer, cancelling while it rings, and either side ending the call all free the channel.
- Junk, forged hang-ups and header smuggling change nothing.
- If the AI fails, callers keep the place their option gives them, and the words are read when it recovers.

The live AI is measured on 48 answers people might type (`make check-ai`): misspelled, panicked, exaggerated, in six languages, and some written to trick it. The current model misses no danger and takes no ordinary call for danger. The set is small and was written for this project, so treat it as a check, not proof.

### What it does not do yet

- **It has not been tried with a mobile phone's own dialler or on an operator's network.** Only with the phone software above, on one computer.
- **Both questions go out as ordinary texts.** A true on-screen pop-up (USSD) needs the operator's USSD service, which Lifeline does not connect to yet.
- **The phone's request has to reach some station or satellite.** If nothing can hear the phone, no software can put it in line.
- **Phones set their own limit on how long a call may keep trying.** The two tested wait at least 4 minutes; a mobile phone may not. That is why places are kept.
- A channel is only taken back from a silent phone that has answered a check before. For others, the 4-hour limit on a call applies.
- IPv4 over UDP only; one process; calls coming *into* an area are not queued.
- The free AI plan reads about 40 answers a minute and 1,000 a day per model. Callers are placed by option and danger words until theirs is read.

## Getting started

Requires Python 3.12+ and a free [Groq](https://console.groq.com) API key.

```bash
python3 -m venv .venv
make install
cp .env.example .env   # add GROQ_API_KEY
make gateway ARGS="--next-hop 127.0.0.1:5080"
```

Point any SIP phone at Lifeline as its outbound proxy, and `--next-hop` at any SIP server.

## The policy simulator

`make run` opens a dashboard that simulates whole disaster scenarios, to study the ordering policy on more than one station at a time: shared backhaul, neighbouring stations, rescue radio, mesh and satellite networks. It is a research tool and separate from the gateway. The network, the calls and their audio are synthetic; transcription and analysis run live.

> **Known flaw:** the simulator still assumes it can hear what every caller says, even seven sessions from places with no working network. The gateway makes no such assumption. Read the results below as "if the words are known", not as what a network would achieve.

![The policy simulator, city scenario](docs/dashboard.png)

<!-- evaluation:start -->
**Scenario replay.** Mean wait until connected (share connected within 2 minutes; number of people in each group in brackets):

| | Lifeline | First come, first served | No gateway (today) |
|---|---|---|---|
| Dense urban environment: life safety (10) | 0.4 min (90%) | 3.2 min (50%) | 7.8 min (50%) |
| Dense urban environment: facility and operations (3) | 1.0 min (100%) | 17.7 min (0%) | 15.9 min (0%) |
| Dense urban environment: routine (11) | 2.5 min (55%) | 2.6 min (45%) | 3.1 min (55%) |
| Mountainous and isolated communities: life safety (8) | 14.1 min (62%) | 16.2 min (25%) | 16.1 min (25%) |
| Mountainous and isolated communities: routine (7) | 7.0 min (0%) | 7.0 min (0%) | 6.5 min (0%) |
| Coastal infrastructure blackout: life safety (2) | 0.0 min (100%) | 6.0 min (0%) | 17.6 min (0%) |
| Coastal infrastructure blackout: facility and operations (5) | 13.2 min (60%) | 33.4 min (20%) | 31.4 min (20%) |
| Coastal infrastructure blackout: routine (7) | 3.9 min (57%) | 3.9 min (57%) | 5.2 min (57%) |
| Metro fibre cut (non-disaster): life safety (3) | 14.3 min (67%) | 16.0 min (33%) | 16.3 min (0%) |
| Metro fibre cut (non-disaster): facility and operations (1) | 0.0 min (100%) | 0.0 min (100%) | 0.0 min (100%) |
| Metro fibre cut (non-disaster): routine (6) | 2.0 min (67%) | 2.0 min (67%) | 1.6 min (50%) |

**Load sweep.** 100 seeded trials per load on one congested cell. Life-safety mean wait / 90th percentile:

| | Lifeline | First come, first served | No gateway (today) |
|---|---|---|---|
| background 1.2x capacity | 0.0 / 0 min | 4.9 / 6 min | 4.4 / 12 min |
| background 1.5x capacity | 0.0 / 0 min | 5.6 / 6 min | 6.7 / 18 min |
| background 2.0x capacity | 0.0 / 0 min | 5.9 / 6 min | 10.4 / 27 min |

Some life-safety waits stay long under every policy because nothing can carry a call there until service returns; ordering cannot change that.
<!-- evaluation:end -->

### Algorithms

| Problem | Approach |
|---|---|
| Which held session gets the next free channel? | Lexicographic maximum flow over a node-split capacity graph (core → backhaul → towers → zones, plus TETRA, mesh and satellite networks). Sessions are inserted in queue order and each is routed by augmenting paths (Edmonds–Karp) in the residual network, which may reroute already-admitted traffic between towers but never reduces it. Large urgent sessions get freed capacity held back for them until they fit; connected calls are never pre-empted. |
| Is the life threat real? | Bayesian update in log-odds: each independent source adds evidence weighted by its reliability (rescuer > facility > citizen). Repeated messages from one phone count once; disagreements between the AI and the rules are neutralised and flagged. |
| How many people? | Marzullo's interval-intersection algorithm finds the count most reports agree on and flags outliers; ranking still uses the conservative maximum. |
| How far is help? | Road graph derived from zone geometry (Kruskal minimum spanning tree plus k-nearest neighbours), damaged roads slowed, blocked roads removed. One multi-source Dijkstra gives every zone its travel time from the nearest hospital or rescue base. |
| Is "Lail Apartments" the same place as "Lale Apartments"? | Correlation hints by union-find over sessions close in space and time or naming the same place, matched through a consonant skeleton plus edit distance, because speech recognition misspells unfamiliar names. |
| Free-tier rate limits | A client-side token bucket per model, synchronised from Groq's rate-limit headers; requests wait for budget instead of failing, and live mode batches whatever is pending once budget is available. |

## Development

```bash
make check      # lint, format, types and tests, including real calls over the network
make check-phones # real calls with baresip and PJSIP phones (needs both, and GROQ_API_KEY)
make check-ai   # measure the live AI on real-looking answers (needs GROQ_API_KEY)
make evaluate   # simulator: ordering policy against baselines
make record     # simulator: re-record Whisper and Groq outputs
make audio      # simulator: regenerate scenario audio (macOS + ffmpeg)
```

```
lifeline/
  gateway.py      run Lifeline in the path of real calls
  line/           the line: order, rules, AI reading, saved places, operator interface
  sip/            SIP messages and the server calls pass through
  ai/             Groq client, rate limits, model fallback; simulator transcription and analysis
  optimization/   simulator: capacity network, routing, evidence fusion, policy
  simulation/     simulator: scenarios and clock
  dashboard/      simulator: Streamlit interface
evaluation/       answers the live AI is measured on
scenarios/        simulator data
tests/            including phones that place real calls
```

Conventions for contributors are in [AGENTS.md](AGENTS.md); design details are in [docs/architecture.md](docs/architecture.md).
