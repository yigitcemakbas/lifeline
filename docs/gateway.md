# The gateway

The gateway orders voice calls with real signalling. It is a server for the Session Initiation Protocol (SIP), with which voice calls over 4G, 5G, and the internet are set up, and it stands between the telephones and the operator's own SIP server. The call path contains only the signalling, so the voice does not pass through Lifeline.

```
telephone ──INVITE──► Lifeline ──INVITE──► network of the operator ──► called person
          ◄── 182 Queued
          ◄── text message: what is wrong?
          ──► answer ──► reading ──► place in the line
```

This page describes the behaviour and the operation. [Architecture](architecture.md#the-gateway) gives the reasons for the design, and [the extended paper](../paper/Lifeline_paper.pdf) evaluates it.

## What happens to a call

1. If a channel is free, the call is connected immediately, and the caller is not asked anything.
2. If all channels are occupied, the call is held. The telephone continues to call, and the call is not refused.
3. The caller receives a text message, which asks for the reason for the call: *1: life in danger, 2: injured or ill, 3: other.* If the caller does not answer within 30 seconds, a reminder follows that can be answered at any time.
4. The caller answers with a digit, with words in any language, or with both. A language model reads the words, and fixed rules determine the place in the line. A digit alone does not need a model.
5. When a channel becomes free, the call at the head of the line is connected. Connected calls are not interrupted.

### Learning what is at stake

- **The language model states only what the words mean.** It does not learn which digit was chosen, and it does not set the order. If it fails or falls behind, the digit and a list of danger words determine the place until the words have been read.
- **A text message counts without a call.** In a damaged network, a short message can get through when a call cannot. If a person without a waiting call sends a message to Lifeline, for example only `1`, a place is reserved from this moment for 30 minutes, and the next call of this person takes it. Lifeline does not call back and does not confirm the place. The person has to know the number, which the operator must direct to `sip:lifeline@…`. This helps in particular if a cell restricts calls more strictly than text messages, as LTE and 5G allow, but the call itself still has to pass the restriction.
- **Some signals do not need an answer.** These are calls to 112, 911, 999, or a number that the operator has added, and calls from the registered lines of hospitals and rescue services.
- **The location comes from the call.** It is the position that was sent with the call or the cell that serves the telephone. The words of the caller are not used to locate anybody.

### Setting the order

| Level | Calls |
|---|---|
| 1 | A life is at risk, or an emergency number was called. The digit 1 is sufficient, and unclear words do not take it back. |
| 2 | The line of a hospital, a care home, or a rescue service that the operator has registered |
| 3 | Somebody is injured or ill, or lacks water, food, shelter, or medicine. The digit 2 is sufficient, and unclear words do not take it back. |
| 4 | Unclear: no answer yet, words without a digit that the model does not fully understand, or words that clearly contradict the chosen digit |
| 5 | Not urgent |

A call to an emergency number remains at level 1 whatever its caller answers. If the caller answers that nobody is in danger, the call is placed behind the dangers that others have described.

**The lines of an emergency centre.** In a mobile network, calls to an emergency number usually take a separate route to the emergency centre (3GPP TS 23.167) and do not pass a gateway in the ordinary call path. If the lines of the centre are full, a gateway can be placed in front of the centre. With `--station emergency=30`, or `PUT /stations/emergency`, these calls form a line of their own for the 30 lines of the centre. Everybody in this line has dialled the same number, so the number does not count there, and the answers determine the order. If the centre answers with `486` (busy) or `503`, the call returns to its place. Without this setting, calls to an emergency number are placed at level 1 in the line of their station.

At levels 1 and 3, the travel time of help counts as time already waited, up to 60 minutes. If two people in the same danger call together, the one who is farther from help is therefore connected first, and nobody is overtaken because of the distance by a person who called more than an hour later. At the other levels, and without a map, the call that has waited longest is connected first.

Silence, doubt, and a failure of the model do not place anybody behind calls that are not urgent. However, a danger that the model confidently reads as harmless can be placed last. [What has been tested](#what-has-been-tested) states how often this happened.

### Keeping the order

- **Places are kept.** If a telephone does not respond when its turn comes, the next call is connected, and the silent telephone returns to its place as soon as it responds. If a call ends while it waits, the place and the answer are kept for 30 minutes and apply again when the person dials again.
- **A failed station has zero channels.** Calls for this station that still reach Lifeline, for example through another station, wait and are connected in order when the station returns.
- **Failures are noticed without a report.** If the network refuses three different calls in succession with the response `503`, the station is regarded as full or failed. The gateway then tests it with single calls and fills it again in the order of the line. A call that is refused while others are accepted is regarded as the cause itself.
- **Places survive a restart** if the gateway is started with `--state`.

## Running the gateway

The gateway needs either a free key from [Groq](https://console.groq.com) or a model on a server of your own:

```bash
cp .env.example .env    # enter GROQ_API_KEY, or set LIFELINE_AI_URL
make gateway ARGS="--listen 192.0.2.10:5060 --next-hop 192.0.2.20:5060 --station cell-17=60"
```

`--next-hop` is the address of the operator's SIP server. For a first test, any SIP server is sufficient, and any SIP telephone can use Lifeline as its outbound proxy. The command `lifeline-gateway`, which the installation creates in `.venv/bin`, starts the same program.

`LIFELINE_AI_URL` directs the gateway to any server that offers `/v1/chat/completions`, such as vLLM or llama.cpp, and that serves gpt-oss. The words of the callers then do not leave the network of the operator.

| Option | Default | Meaning |
|---|---|---|
| `--listen` | `127.0.0.1:5060` | Address for telephones, SIP over UDP |
| `--next-hop` | required | Address to which calls are forwarded |
| `--station` | – | Station and number of channels, for example `cell-17=60`; can be repeated |
| `--station emergency=30` | – | Gives calls to emergency numbers a line of their own for the lines of the emergency centre |
| `--channels` | 60 | Channels of the stations that are not listed, which share this number unless `--trust-identity` is set |
| `--fixed-channels` | off | Uses the stated numbers and passes refusals on instead of learning from them |
| `--known-line` | – | Registered line with its role, `<sip uri>=facility` or `<sip uri>=responder`; can be repeated |
| `--emergency-number` | 112, 911, 999 | A further emergency number; can be repeated |
| `--help-map` | – | Map with cells, roads, and hospitals ([format](architecture.md#the-map)) |
| `--standby` | off | Starts as a plain proxy that forwards every call until it is switched on |
| `--state` | – | File that keeps places, answers, and calls across a restart |
| `--trust-identity` | off | Believes the identity that the network asserts; only behind the operator's own proxy |
| `--place` | 1800 | Seconds for which a place is kept |
| `--popup-wait` | 30 | Seconds until the reminder |
| `--parallel-reads` | 4 on your own server, 1 at Groq | Requests to the model at the same time |
| `--max-calls` | 50000 | Calls that are held at once; beyond this number, only calls to emergency numbers are held |
| `--domain` | – | Domain in Lifeline's own SIP address |
| `--api` | `127.0.0.1:8060` | Address of the operator interface |

### Operator interface

The interface uses HTTP and JSON. It is reachable only from the same computer unless `LIFELINE_API_TOKEN` is set, in which case every request needs this token.

| Request | Effect |
|---|---|
| `GET /health` | States whether the process responds |
| `GET /line` | Lists for every station who is waiting, in which order, and why. Callers appear under a reference and not with their telephone number. |
| `PUT /active` with `{"active": true}` | Switches the waiting line on, for example when a disaster strikes, or off with `false`. When it is switched off, all waiting calls are forwarded, the most urgent first. |
| `PUT /stations/cell-17` with `{"channels": 0}` | Sets the number of channels while calls are waiting; 0 marks the station as failed |
| `PUT /map` | Replaces the map, for example when a road is closed or a hospital is full, and reorders the line |

The SIP proxy in front of Lifeline can check with a SIP `OPTIONS` request to `sip:lifeline@…` whether Lifeline responds, and send calls directly to the network if it does not. [Architecture](architecture.md#the-gateway) explains which settings of the surrounding proxies matter.

## What has been tested

**Software telephones of other developers.** `make check-phones` starts the gateway with the live language model and places calls with [baresip](https://github.com/baresip/baresip) and [PJSIP](https://www.pjsip.org). With one channel, the person who describes chest pain calls third and is connected first. A person who could only send a text message at first calls last and is connected next. A telephone that fails while it waits costs the next caller 2 seconds, and one that fails during a call releases its channel within a minute. In a separate run, both kinds of telephone waited for 10 minutes and were then connected.

**A 5G network that runs in software.** The folder [`experiments/net5g`](../experiments/net5g) starts a 5G core (Open5GS), a simulated radio cell with handsets (UERANSIM), and two SIP proxies (Kamailio) in Docker. The live language model reads the answers. Ten calls wait for one channel, eight callers answer in words in one of six languages, and the two callers in danger call last. In 16 of 20 trials, these two were connected first. In three trials, the model was not certain about one of the dangers and placed it among the injuries, and in one trial it took a remark about dying of the heat for a danger. Handsets that sleep while they wait are woken when their turn comes. When the cell fails for one minute with five waiting calls, all five keep their places and are connected in order after its return, in all ten trials. The caller in danger was first in nine of them and second in one, in which the model was not certain about the danger. When Lifeline waited only 2 seconds for a phone instead of 5, a caller who had not answered was connected later than planned in one of 15 trials, probably because the phone responded too late. The test also showed that Kamailio ends an unanswered call after 180 seconds unless it is configured differently. The place is kept in this case, and [the setting](architecture.md#the-gateway) is documented. Radio waves, the servers of an operator, and real handsets are not part of this test.

**The test suite.** `make test` places real SIP calls with telephones that were written separately from the server. Among other things, the tests show the following:

- If 300 calls compete for 20 channels, all 30 people in danger are connected before the others, and there are at most 20 calls at once.
- All calls are completed in a network that loses a third of the round trips.
- Damaged, forged, and invented messages do not change the order, open channels, or stop the gateway.
- If the process is killed while 200 people wait and 20 talk, a new process takes over every place and answer.
- If the language model fails, callers keep the place that their digit gives them, and the words are read when it recovers.

**Many calls at the same moment (E20).** When 10,000 telephones call at once, every call receives a place, and 99% of the telephones receive a response within 1.6 seconds.

**Invented answers.** `make check-ai` measures the live model with [48 answers](../evaluation/answers.json) that contain spelling mistakes, panic, exaggeration, six languages, and attempts to manipulate the model. The main model, gpt-oss-120b, misses none of the 20 dangers, and the smaller gpt-oss-20b misses 2. These answers were used while the instruction to the model was written. Of the 24 immediate dangers in 96 further answers, the main model recognises all in one reading with the present instruction and recognised 21 and 23 in two readings with earlier ones.

**Real messages.** Of 21 messages from Haiti in 2010 that mention rubble or trapped people, 10 were placed at the highest level, 8 at levels 3 and 4, and 3 last. None of 60 unrelated messages reached the highest level. The instruction was then extended by a rule about rubble. Of eight further messages about people who may be trapped, the main model placed five at the highest level and the smaller model one, and neither placed any of them last. The rule also causes false alarms, because the main model placed 5 of 27 other messages about rubble at the highest level.

The [results of the simulations](../README.md#results) show what the order achieves under these conditions and when it does not help.

## What the gateway does not do yet

- **It has not been used with a mobile telephone or in the network of an operator.**
- **The questions are ordinary text messages.** A dialogue on the screen (USSD) would need the corresponding service of the operator.
- **The line of an emergency centre was tested only with software telephones and in a simulation (E34).** It is not known whether every telephone shows a text message during an emergency call.
- **A call or a text message has to reach some station.** The gateway does not influence which telephones a cell admits. If a cell restricts calls but accepts text messages, a text message reserves the place (E33). If neither gets through, the request cannot enter the line.
- **Telephones limit how long a call may keep trying.** The two that were tested wait for at least 10 minutes if the proxies allow it, and a mobile telephone may wait for a shorter time. For this reason, places are kept.
- **A stated number of channels that is too low leaves channels unused.** A number that is too high is corrected if the network answers `503` when it is full.
- **A silent telephone releases its channel early only if it has answered a check before.** For other telephones, the limit of 4 hours per call applies.
- **Without `--trust-identity`, a caller is a name together with a network address,** and the names of registered lines can be forged. This mode is suitable only for tests or behind a network that checks its callers.
- **The gateway supports only IPv4 over UDP without encryption.** It runs as one process, and calls that enter an area from outside are not ordered.
- **The free service of Groq reads about 40 answers per minute and 1,000 per day for each model,** which is sufficient for tests but not for a disaster.

The [limitations of the whole project](limitations.md) go beyond this list.
