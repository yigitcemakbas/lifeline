# Lifeline

**When a network can't connect everyone, what is at stake should decide who connects first, not who called first. Lifeline keeps that order however little of the network is left.**

Today a busy network refuses your call, and whoever redials at the right moment gets through. Someone with chest pain competes on equal terms with someone ordering a pizza. Lifeline is software in the operator's call path that changes this. There is no app and no hardware.

## One order, whatever is left of the network

A disaster can leave a network busy, barely working or dead. The less gets through, the less Lifeline knows about each caller, but the same rules order the calls every time:

| State of the network | What gets through | What sets your place | People in danger wait |
|---|---|---|---|
| Room for everyone | Your call | Nothing: it connects at once | – |
| Overloaded | Your call and your words | The AI reads your words, fixed rules set your place | 25 s instead of 278 s |
| Barely working | One digit: 1, 2 or 3 | The fixed rules alone, no AI | 23 s instead of 278 s (73 s if one digit in five is wrong) |
| Station down | What arrived earlier or gets in another way | The same rules; the order is kept for the station's return | 71 s instead of 292 s after it returns |
| Nothing hears your phone | Nothing | Lifeline can't help until something gets through | – |

"Instead of" compares with connecting calls in the order they came. The waits are averages from simulations that run the gateway's own ordering code, with 1.5 times as many calls as the station can carry and 60% of callers answering. The third row assumes the station is overloaded and only digits arrive; if it was down for 20 minutes as well, the wait after its return is 66 seconds instead of 292.

To keep that order, Lifeline does three jobs: it **learns what is at stake**, **sets the order**, and **keeps the order** until there is room.

**What is real and what is simulated:** the [gateway](#the-gateway) orders real phone calls. Ordering messages, data links and rescue radio, and combining reports into one picture of the disaster, exists only in the [simulator](#the-simulator-the-same-idea-beyond-phone-calls).

## What happens to a call

1. **You press call.** If there is a free channel, your call connects at once and nobody asks you anything.
2. **If there is not, you wait in line.** Your phone keeps calling. The call is not refused.
3. **You get a text:** "What is wrong? 1: a life is in danger, 2: someone is injured or ill, 3: something else." If you do not answer, a second one follows that you can answer whenever you can.
4. **You answer with a digit, with words, or both.** The AI reads words in any language. A digit alone needs no AI. Fixed rules set your place.
5. **When a channel frees up, the same call connects,** most urgent first. Calls already connected are never cut off.

## Job 1: learn what is at stake

- **A question by text,** sent only to people who have to wait. It can be answered with a digit, a few words, or both.
- **Words are read by an AI** that says only what they mean. It never sees the digit you chose and never sets the order. If it fails or falls behind, the digit and a list of danger words hold your place until your words are read.
- **A digit is enough.** `1`, `2` or `3` by itself goes straight to the rules. Nothing is sent to the AI.
- **A text on its own counts.** In a damaged network a short text can get out when a call cannot. If someone texts Lifeline without having a call in line, even just `1`, that saves their place from that moment. When their call gets through, it takes that place and they are not asked again. The place lasts 30 minutes from their latest text. Lifeline does not call back, keeps no channel free for them and does not confirm the place. People have to know the number, which the operator must point at `sip:lifeline@…`. `GET /line` shows how many people have a place but no call (`places_without_call`).
- **Local emergency numbers:** `--emergency-number 110`, on top of 112, 911 and 999. Hospitals and rescue lines can be registered in advance.
- **Your location comes from the call itself:** the position sent with it, or else the cell it is on. Nothing you write is used to locate you.
- **Your own AI server.** Set `LIFELINE_AI_URL` to any server with `/v1/chat/completions` (vLLM, llama.cpp) that serves gpt-oss, and nobody's words leave your network. It then sends 4 requests at a time (`--parallel-reads`).

## Job 2: set the order

| Order | Who |
|---|---|
| 1 | A life is at risk, or an emergency number was called |
| 2 | A hospital, care home or rescue line the operator registered |
| 3 | Someone is injured or ill, or without water, food, shelter or medicine |
| 4 | Unclear: no answer yet, words the AI does not fully understand, or words that do not match the option chosen |
| 5 | Not urgent |

A call to an emergency number stays at level 1 whatever its caller answers. If they answer that nobody is hurt, it goes behind the dangers that others have described.

Inside levels 1 and 3, **whoever is farthest from help goes first**. The AI may give two people the same answer, "a life is at risk", but one is beside the hospital and the other behind a damaged road. Fixed rules, not the AI, work out how long help would take to reach each of them and count those minutes as time already waited. So of two people who call together, the farther one connects first, and nobody is overtaken because of distance by someone who called more than an hour later. In the other levels, and without a map, whoever has waited longest goes first.

Silence, an answer the AI is unsure about and an AI failure never put anyone behind calls that are not urgent. A danger that the AI confidently misreads as harmless can still end up last; [how often that happened](#what-has-been-tested) is measured below.

- **Distance to help.** Give it a map with `--help-map <file>`: cells, hospitals and rescue bases, and the state of the roads. Replace it while calls wait with `PUT /map` when a road closes or a hospital fills up, and the line reorders at once. An unknown location counts as average, so hiding it gains nothing. The map can also join several cells into one line, for example behind one damaged link. [Format](docs/architecture.md#the-map).
- **See the line** at `GET /line`: who is waiting, in what order, and why, including how far help is. Callers appear under a reference, never a phone number.

## Job 3: keep the order until there is room

- **Calls are held, not refused.** The call you placed is the one that connects. Calls already connected are never cut off.
- **Your place is kept.** If your phone is silent when your turn comes, the next person goes and you are back in your place as soon as it is heard again. If you hang up or your phone gives up, your place and your answer are kept for 30 minutes. Call again and you are back in it.
- **A station that is down** has zero channels, whether the operator says so or Lifeline finds out. Calls that still reach Lifeline for it, through another station or by satellite, wait in line and connect in order when channels open.
- **It finds out by itself what a station can carry.** Nobody has to report an outage. When the network answers `503`, the caller goes back in line and the next call is tried. Three refused calls in a row mean that the station is full or down; it is then tested with one call at a time, and a station that comes back fills up again within seconds, in the order of the line. A call that is refused while others get through is taken to be at fault itself, so people who dial a dead line cannot close the station for everyone. `--fixed-channels` turns this off.
- **If the network behind it goes silent,** callers stay in line and are tried again in order of urgency. `GET /line` shows how long it has been silent.
- **Restarts lose nobody's place** with `--state <file>`. Calls in progress keep their channels, and channel numbers set while running are kept.

## The gateway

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

- **Stations.** The phone's station is read from the header 4G and 5G phones already send. The operator lists the stations and sets how many calls each can carry, live: `PUT /stations/cell-17 {"channels": 0}` when it goes down, and a higher number when it returns. Cells that are not listed share one number of channels (`--channels`), because a phone could make a cell name up; with `--trust-identity`, each cell the network names gets its own.
- **Switched on for a disaster.** Start it with `--standby` and it lets every call through and asks nobody anything. `PUT /active {"active": true}` switches the waiting line on when a disaster strikes, and `false` switches it off again. Calls in progress are counted either way, so it knows at once how many channels are taken. Switching it off sends everyone who is still waiting on, the most urgent first, and the network decides whom it can carry. The setting survives a restart. Without `--standby` it is on from the start, and it still holds a call only when no channel is free.
- **Your proxy can go around it.** Lifeline answers a SIP `OPTIONS` sent to `sip:lifeline@…`, so the proxy before it can check that it is alive and send calls straight on if it is not.
- **Everything else passes through:** registrations, texts to other people, and calls in progress. Voice never passes through Lifeline.

### What has been tested

**With phone software other people wrote.** `make check-phones` runs the real program with the live AI, and calls through it with [baresip](https://github.com/baresip/baresip) and [PJSIP](https://www.pjsip.org) phones. With one channel, the person who writes about chest pain calls third and connects first. Someone who could only text at first calls last and connects next. (This last step was run with a stand-in for the AI, because the day's free quota was used up.) A phone that dies in line costs the next person 2 seconds. A phone that dies during a call gives its channel back in under a minute. In a separate run, both kinds of phone waited in line for 10 minutes and then connected.

**In a 5G network that runs in software.** [`paper/experiments/net5g`](paper/experiments/net5g) starts a 5G core (Open5GS), a simulated radio cell with handsets (UERANSIM) and two SIP proxies (Kamailio) in Docker, with Lifeline between the proxies and baresip phones on the handsets. Ten people wait for one channel: the two in danger call last and connect first. Handsets that sleep while they wait are woken when their turn comes. The cell fails for a minute with five calls in line, and all five connect in order when it returns. It also showed that Kamailio ends an unanswered call after 180 seconds unless told otherwise; the place in line survives, and [the setting](docs/architecture.md) is documented. The radio waves, the operator's own servers and real handsets are not part of this.

**With many calls at once.** The test suite places real SIP calls over the network with its own phones, written separately from the server:

- 300 calls into 20 channels: all 30 people in danger connect before the other 270, and never more than 20 calls run at once.
- Every call completes on a network that loses a third of round trips.
- Hanging up, busy, no answer, cancelling while it rings, and either side ending the call all free the channel.
- Junk, forged hang-ups and header smuggling change nothing. Neither do 8,000 randomly damaged messages.
- A stranger who uses someone's name can neither answer for them nor use up their calls, and inventing cell names opens no channels.
- A caller who sends thousands of texts does not fill the line, and what they said first is kept.
- A full disk, a damaged state file, a changed system clock or a fault while handling one message does not stop calls or lose a channel.
- When the line is full (50,000 calls, or `--max-calls`), only emergency numbers are still taken.
- If the process is killed with 200 people waiting and 20 talking, a new one takes over with every answer and place, and still runs only 20 calls.
- Of two people in the same danger, the one farther from the hospital connects first. Blocking a road or closing the hospital while they wait changes the order. On random small cases, no other order got help to the worst-off person sooner.
- If the AI fails, callers keep the place their option gives them, and the words are read when it recovers.
- If the AI is slower than the answers come in, those that could still move someone up are read first. In simulation with an AI at about three quarters of the needed speed, people in danger wait 29 seconds instead of 193 with the oldest answer first.
- 10,000 phones calling in the same instant all get a place, 99% of them a response within 1.6 seconds. When 100 stations then come back together, 3,000 calls go out within 0.6 seconds.

The live AI is measured on 48 answers people might type (`make check-ai`): misspelled, panicked, exaggerated, in six languages, and some written to trick it. With the current prompt, the main model misses none of the 20 dangers and the smaller fallback model misses 2. That set was used while the prompt was written. On 96 further answers, the main model reads all 24 immediate dangers as danger and the fallback model 23. Readings vary: with an earlier prompt, the main model read 21 and then 23 of these 24. One of the fallback model's misses was a man with crushing chest pain, which it then read correctly five times out of five. After such a slip, even a caller who chose 1 is placed only level with those who have not answered. Both sets were written for this project, so treat them as checks, not proof.

**With messages from a real disaster.** 305 texts that people in Haiti sent after the 2010 earthquake, mostly in Haitian Creole ([published by Robert Munro](https://github.com/rmunro/disaster_response_messages), CC BY 4.0), none of them seen while the prompt was written. Of 21 that mention rubble or trapped people, 10 go to the highest level, 8 more stay ahead of calls that can wait, and 3 are placed last. None of 60 unrelated messages reaches the highest level. Real messages are harder than invented ones. After the rule about rubble was added, the prompt was tried on 37 more of these messages that all mention rubble or trapped people. Of the 8 about people who may be trapped, the main model puts 5 at the highest level and the fallback model 1; none goes behind calls that can wait. That is too few to claim an improvement, and the rule has a price: the main model also puts 5 of the other 27 at the top, such as one about a passport under the rubble. Ordinary texts are not affected that way: of 40 unrelated messages, neither model puts any at the top.

**Against what networks can do today.** Giving calls to an emergency number priority works only for those who dial it. In simulation, if half of the people in danger dial it, they wait 149 seconds on average under that rule and 15 under Lifeline, which includes the same rule. If everyone in danger dials it, both are equal.

**When only a digit gets through.** In simulation, with no AI at all, people in danger wait 23 seconds at an overloaded station if every digit is right, and 48, 73 or 101 seconds if 10%, 20% or 30% of people press a wrong one. In the order of arrival it is 278. Nobody knows how often people in distress press the wrong key.

**In networks nobody designed for it.** In 200 random networks with moderate damage, 75% of life-threatening requests connect within two minutes, against 60% with priority for registered lines and emergency numbers and 36% in order of arrival. The same runs show a limit: knowing what requests are about did not lead to better choices of which area to reconnect first.

### What it does not do yet

- **It has not been tried with a mobile phone's own dialler or on an operator's network.** Only with the phone software above, on one computer.
- **Both questions go out as ordinary texts,** each short enough for a single one (160 characters). A true on-screen pop-up (USSD) needs the operator's USSD service, which Lifeline does not connect to yet.
- **The phone's request has to reach some station or satellite.** If nothing can hear the phone, neither a call nor a text can put it in line.
- **Phones set their own limit on how long a call may keep trying.** The two tested wait at least 4 minutes; a mobile phone may not. That is why places are kept.
- A channel is only taken back from a silent phone that has answered a check before. For others, the 4-hour limit on a call applies.
- **It pays to stay silent.** Someone whose call is not urgent who doesn't answer is placed ahead of someone who honestly says so, because silence may mean they can't answer. In simulation that is 35 seconds against 529. No ordering rule fixes this without hurting people who really can't answer.
- **A stated number of channels that is too low leaves channels empty.** One that is too high corrects itself, provided that the network answers `503` when it is full. This is tested with simulated phones and in simulation only.
- **Distance to help moves waiting time around; it does not create any.** In simulation it makes no difference while few people in danger wait at once. With a sixth of the channels left and 40% of callers in danger, the longest time until help arrives falls from 52 to 41 minutes, but people near the hospital get through less often (47% have help within 45 minutes instead of 67%; for people far away it is 94% instead of 53%). Travel times are estimated from positions, not real road maps, and the location is that of the phone, so someone calling for a relative in another town is placed where they are calling from.
- **Without `--trust-identity`, a caller is a name plus a network address.** Someone whose address changes while they wait has to call again and starts a new place. Names of registered lines can be forged in this mode, so use it only for tests or behind a network that checks callers.
- **The danger-word list is a stopgap.** It covers eight languages, but recognised none of the 24 new immediate dangers. The option chosen and the AI do the work.
- IPv4 over UDP only, unencrypted; one process, with takeover by restart; calls coming *into* an area are not queued.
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

## The simulator: the same idea beyond phone calls

People don't only call. `make run` opens a dashboard that applies the same three jobs to a whole damaged network with texts, hospital data links, rescue radio, mesh and satellite messages:

- **Learn what is at stake:** it transcribes speech, reads every message, and joins reports of the same event, so someone who doesn't mention the danger benefits from what others reported.
- **Set the order:** the same idea of levels, distance to help and evidence from independent sources, over links that many places share.
- **Keep the order:** when an area is cut off, it works out which equipment that is still standing could reconnect it, and gives the new connection to the most urgent first. Which area to reconnect first is a separate question: knowing what the requests were about did not improve that choice.

It is a research tool and separate from the gateway. The network, the calls and their audio are synthetic; transcription and analysis run live.

> **Known flaw:** the simulator still assumes it can hear what every caller says, even seven sessions from places with no working network. The gateway makes no such assumption. Read the results below as "if the words are known", not as what a network would achieve.

![The policy simulator, city scenario](docs/dashboard.png)

<!-- evaluation:start -->
**Scenario replay.** Mean wait until connected (share connected within 2 minutes; number of people in each group in brackets):

| | Lifeline | First come, first served | No gateway (today) |
|---|---|---|---|
| Dense urban environment: life safety (10) | 0.4 min (90%) | 3.2 min (50%) | 7.8 min (50%) |
| Dense urban environment: facility and operations (3) | 1.0 min (100%) | 17.7 min (0%) | 15.9 min (0%) |
| Dense urban environment: routine (11) | 2.5 min (55%) | 2.6 min (45%) | 3.1 min (55%) |
| Mountainous and isolated communities: life safety (9) | 12.6 min (67%) | 15.1 min (22%) | 14.8 min (22%) |
| Mountainous and isolated communities: routine (6) | 7.2 min (0%) | 7.2 min (0%) | 6.8 min (0%) |
| Coastal infrastructure blackout: life safety (4) | 14.0 min (75%) | 40.8 min (0%) | 41.8 min (0%) |
| Coastal infrastructure blackout: facility and operations (3) | 3.3 min (67%) | 5.3 min (33%) | 8.3 min (33%) |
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

## Research papers

The idea, the rules, the proofs and every measurement are written up in two papers with the same claims:

- [Short paper](paper/Lifeline_short_paper.pdf): the proposition, the six axioms, the system and the main results.
- [Extended paper](paper/Lifeline_paper.pdf): the same work with the full literature review, all experiments, further settings and the commands that reproduce them.

Neither paper has been peer reviewed. Nothing has to be taken on trust:

| Question | Where |
|---|---|
| Which evidence supports which claim? | [Main claims](paper/experiments/CLAIMS.md), including the unfavourable ones |
| How do I run the experiments again? | [How to reproduce](REPRODUCING.md): one command repeats the simulations and compares every number with the published one |
| Do the proofs hold? | [Axioms, model, propositions and proofs](docs/derivations.md) |
| Where do the data come from? | [Data](docs/data.md) |
| What has not been shown? | [Limitations](docs/limitations.md) |

## Development

```bash
make check      # lint, format, types and tests, including real calls over the network
make check-phones # real calls with baresip and PJSIP phones (needs both, and GROQ_API_KEY)
make check-ai   # measure the live AI on real-looking answers (needs GROQ_API_KEY)
make check-claims    # papers: do they state what the result files say?
make reproduce-quick # papers: repeat the quick simulations and compare (make reproduce: all of them)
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
paper/            both papers, the experiments behind them and their results
```

Conventions for contributors are in [AGENTS.md](AGENTS.md); design details are in [docs/architecture.md](docs/architecture.md).
