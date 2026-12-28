# Architecture

This page describes the design of both programs. [The gateway](gateway.md) and [the simulator](simulator.md) have pages of their own that explain how to use them.

**The idea:** when a network can't connect everyone, what is at stake decides who connects first, not who called first, and that order holds however little of the network is left. Every part below does one of three jobs: it learns what is at stake, sets the order, or keeps the order until there is room. If words get through, an AI reads them. If only a digit gets through, the fixed rules work alone. If the station is down, the order waits for its return.

The project has two parts. **The gateway** (`lifeline/gateway.py`, `line/`, `sip/`) holds and orders real calls. **The simulator** (everything from "Pipeline" down) applies the same idea to other kinds of traffic, on synthetic disasters.

## The gateway

| Part | Module | Job | What it owns |
|---|---|---|---|
| The line | `line/core.py` | keep | Who waits, who connects, who is asked. Pure logic: no network, no clock |
| Order | `line/priority.py` | set | Five levels, first match wins |
| Distance to help | `line/help.py` | set | The operator's map, travel times, and where the caller is |
| Reading | `line/reading.py`, `line/reader.py` | learn | Words to meaning, on the live model; retries |
| Calls | `sip/message.py`, `sip/server.py` | keep | A stateful SIP proxy (RFC 3261) that carries out the line's decisions |
| Danger words | `ingestion/danger.py` | learn | Eight languages, accents and spelling folded; lost supplies such as insulin |
| Places | `line/store.py` | keep | Places and calls in progress survive a restart (SQLite, owner-readable, places expire after 30 minutes) |
| Operator | `line/api.py` | keep | Channels in, state of the line out |

**A call's life.** `INVITE` → `100 Trying` → a free channel: forwarded at once. Otherwise `182 Queued`, repeated every minute, counted from each call's own start so that a crowd is not told all at once, so the phone and any proxy keep the call open. When the line decides, the same `INVITE` goes to the next hop with a `Record-Route`, so the `BYE` comes back through Lifeline and frees the channel. Failures, busy, cancel, ring timeout (3 minutes) and a longest-call limit (4 hours) free it too.

**Phones that vanish.** A flat battery sends no message. When a waiting call's turn comes, Lifeline sends the phone a SIP `OPTIONS` first; if nothing comes back in 5 seconds the next caller goes, and the silent phone is tried every 7 seconds and returns to its place. A sleeping phone may listen to the network only every 2.56 seconds, so a shorter wait could pass over a phone that works. The channel stays unused during the wait, so recovery is slower when many messages are lost: with 30% lost, the last of 3,000 calls went through after 14 to 19 seconds instead of 8 to 10 with a wait of 2 seconds ([four runs each](../experiments/wait_for_a_phone.json)). During a call the phone is checked every 20 seconds, and three missed checks in a row free the channel. Any response counts as alive, and only a phone that has responded before is judged by its silence, so a phone that ignores checks never loses a live call's channel.

**The question** is a SIP `MESSAGE`, which is how texts travel on 4G and 5G. It is only sent to people who have to wait, and never twice to someone who answered. It and the reminder each fit in one text of 160 characters. A text from someone without a place starts one (`Line.answer`), which their call takes when it arrives; it is read by the AI before then if there is time. Such places are capped like calls, expire 30 minutes after the latest text, and are not given out in standby. Anything but plain text is refused with `415`, so the phone shows that it did not arrive.

**Order.** Each station keeps a heap of waiting calls keyed by level, whether danger was described in words, the start of the caller's place minus their head start, and the start of the place itself. An answer or a reading pushes a new entry; stale ones are skipped, so thousands can wait.

**Distance to help.** In levels 1 and 3, the minutes that help needs to reach the caller count as minutes already waited (at most 60). Among calls of one level this makes the longest time from a call to the arrival of help as short as any order can, as long as nobody gives up; it cannot shorten the average. Always taking the farthest caller first would let people near a hospital wait without limit. Level 4 is left out because most of its callers have an everyday call and have not said so yet: a head start for the far ones delayed people in danger who cannot answer.

Travel times come from the road network the simulator uses (`optimization/routing.py`), worked out once per map with every hospital as a starting point. The location comes from the call, never from what the caller writes: the position sent with it (RFC 6442), if it is within twice the radius of its cell (or of any cell on the map, if its own is not listed), or else the cell. Otherwise the median of the cells counts. If no road leads there, 60 minutes count. The AI gets none of this.

### The map

```json
{"cells":  [{"id": "cell-17", "lat": 47.50, "lon": 19.04, "station": "link-1", "roads": "limited"}],
 "help":   [{"name": "General Hospital", "lat": 47.51, "lon": 19.08, "open": true}]}
```

`roads` is `open`, `limited` or `blocked`. `station` puts cells into one line; its channels are set like any other station's. `radius_m` (5000) is a cell's reach, and `minutes` replaces the estimated travel time of a cell. At most 2,000 points. A map with a mistake is refused as a whole and the old one stays. With `--state`, a map set while running survives a restart, unless the start file has changed since.

**What the AI may do.** It gets the words and a short reference: no number, no option chosen, no place. It first writes what the answer means in English and says whether it understood all of it. Then it returns whether a life is at risk, whether someone is hurt, whether people lack water, food, shelter or medicine, a quote and a summary. An answer it did not fully understand is never placed as not urgent. A judgement whose quote is not made of the caller's own words becomes "unclear". Every answer goes out under a name that callers cannot guess, and two results for one name are both thrown away, so no answer can speak for another. An answer the model cannot handle is tried alone, three times in all, and then left to the operator; it never delays the others. It never sees or sets the order. The option is kept from it because models tend to agree with "1: a life is in danger" whatever the words say.

**When things disagree.** Danger words found by rule but read as harmless, or an option that the words clearly contradict, are never dropped to the back: they go to level 3 or 4 with a note for the operator. Words that the model does not fully understand are not a contradiction. A caller who chose 1 stays at level 1 and one who chose 2 stays at level 3, again with a note.

**Radio resources.** Holding a call only helps if it isn't using the radio yet. If a call arrives with its side of the connection already reserved (`a=curr:qos local sendrecv`, RFC 3312), Lifeline logs a warning and counts it in `GET /line` as `radio_reserved_early`.

**The proxies around it.** Two settings of the operator's proxies matter:

- *How long a call may stay unanswered.* RFC 3261 makes a proxy restart its timer at every `182 Queued`, but some products also have an absolute limit. Kamailio ends an unanswered call after 180 seconds (`max_inv_lifetime` in its `tm` module). The caller keeps the place and the answer and has to dial again. To hold calls for longer, raise the limit in every proxy that the call passes, for example `modparam("tm", "max_inv_lifetime", 1800000)` for 30 minutes. Do not set it to 0: that ends every call at once.
- *The way back to the phone.* Lifeline sends the question, the reminder and its checks along the `Record-Route` of the call, so the proxy in front of the phones must add one (`record_route()`), as a P-CSCF does.

`experiments/net5g` holds a working pair of proxy configurations and a complete 5G network to try them in.

**If Lifeline itself fails.** With `--state`, a new process takes over the places, the answers and the calls in progress; phones that were waiting have to call again. Channel numbers set through the interface are kept, unless the start options have changed since. If saving fails, calls go on and the failure is logged; a damaged file is set aside and a new one started. After a stop longer than 32 seconds, calls in progress are not counted, because nobody can say which have ended. Until then the operator's proxy should send calls straight on: it can check on Lifeline with a SIP `OPTIONS` to `sip:lifeline@…`.

**If the next hop fails.** A call that gets no response in 32 seconds goes back to its own place, and the free channel goes to whoever is most urgent then, so nobody is thrown out and the attempts show when the next hop is back. If it wants the same call again with something added (401, 407, 420, 422, 494), the channel is kept 5 seconds for that. 

**If a station carries less than stated.** A `503` also returns the call to the line, where it steps aside for 2 seconds (longer after every further refusal, up to a minute) while the next call is tried. If the network takes that one, the refusal is held against the call and says nothing about the station. After three refusals of different calls in a row, the limit is set to the calls in progress. It is then tested with one call every 30 seconds, or every 5 if the station carries less than half of what it did. After a successful test the limit grows by two with every accepted call, up to the operator's number, and calls that were refused because of the station take their places again. `GET /line` shows the limit as `limit_learned`. `--fixed-channels` passes a `503` on to the phone instead. The rules are in `lifeline/line/room.py`.

**The switch.** `PUT /active {"active": false}`, or `--standby` at the start, turns Lifeline into a plain proxy: every call goes straight on, and refusals from the network reach the phone unchanged. Calls are still counted, so when the line is switched on it already knows how many channels are taken. Everyone who is waiting when it is switched off is sent on at once, the most urgent first. With `--state`, the setting survives a restart.

**No channel stays lost.** Once a second, every channel in use is compared with the calls that exist, and one without a call is freed and logged. A fault while handling one message or one decision is logged and counted (`errors` in `GET /line`) and does not reach the others. Time is counted from a steady clock, so setting the system clock changes nothing.

**Trust.** Callers are identified by `P-Asserted-Identity` only with `--trust-identity` (behind the operator's proxy). Otherwise a caller is the name together with the network address, and cells that the operator has not listed share one number of channels. An international number is one caller however it is written (`sip:`, `tel:`, with or without separators). After 10 answers, a caller's further answers are taken one every 5 seconds; the start and the end of the words are kept. Only the two ends of a call can end it. One caller can hold at most three calls. A made-up cell or position can gain at most an hour of waiting, inside one level. The HTTP interface binds to localhost unless a token is set.

## The simulator

When a base station is congested, the network admits whichever attempt reaches a free channel first. Lifeline sits in the path between callers and the radio network. It intercepts every new session, works out what it is about, and lets the network carry sessions in order of urgency. It gets ahead of the congestion instead of leaving the order to chance.

The engine knows nothing about specific hazards. A disaster, a power failure and a fibre cut are all just scenario data.

## Pipeline

```
scenario events ─► channel adapters ─► intercepted session (held at the gateway)
   ─► speech-to-text (Whisper)          voice calls and TETRA transmissions
   ─► rule-based pre-triage             instant safety floor; never waits on a model
   ─► AI interpretation (batched)       ┐ AI layer: meaning, evidence, uncertainty.
   ─► AI synthesis → operational picture┘ No ranking, capacity maths or feasibility.
   ─► network analysis (NetworkX)       what is usable, where, and why
   ─► priority policy                   explicit tiers + lexicographic criteria → queue order
   ─► admission (every minute)          lexicographic max-flow over core, backhaul and radio
   ─► capacity planning                 search over interventions for sessions nothing can carry
   ─► approval (operator or automatic) ─► simulated effects ─► everything re-evaluated
```

| Layer | Module | Deterministic? |
|---|---|---|
| Channel adapters, pre-triage | `lifeline/ingestion/` | yes |
| Transcription, interpretation, synthesis, guards, correlation hints | `lifeline/ai/` | no (models), with deterministic guards |
| Network analysis, policy, capacity network, admission, planning | `lifeline/optimization/` | yes |
| Clock, dynamics, approvals, timeline | `lifeline/simulation/` | yes |
| Operator UI | `lifeline/dashboard/` | n/a |

## Sessions and channels

Every source of traffic goes through an adapter (`ingestion/adapters.py`). Each adapter declares the network family the session uses and the kinds of session it carries:

| Channel | Network | Sessions | Arrives as |
|---|---|---|---|
| Cellular | cellular | voice calls, SMS | audio (calls), text (SMS) |
| Citizen app | cellular | data | text |
| Facility | cellular | data link | text |
| TETRA | TETRA | radio transmissions | audio |
| Mesh | mesh | messages | text |
| Satellite | satellite messaging | messages | text |
| Telemetry | (network management) | status changes | structured |

The gateway knows where every session attaches from (serving cell, GPS position, or mesh node), so it can route the session before the AI has read it. The scenario loader enforces this, and the tests enforce that every channel has an adapter and is exercised end to end.

## AI layer

All AI runs live on Groq's free tier; the dashboard has no offline or rules-only mode.

- **Transcription**: Whisper (`whisper-large-v3-turbo`) transcribes intercepted audio. Low-confidence transcripts (mean segment log-probability below −0.7) mark the session for verification.
- **Interpretation**: one request per update covers every session ready for it, up to six (`openai/gpt-oss-20b`). For each session the model returns what it is about (life safety, critical facility, emergency operation, routine population traffic, non-urgent), who and why, where the situation is (which can differ from where the caller's phone is), people affected, life threat, facts with verbatim evidence, missing information and confidence.
- **Synthesis**: a delta against the previous operational picture (`openai/gpt-oss-120b`). It merges sessions about the same event into incidents and links related incidents. It also traces dependency chains (backhaul cut → towers isolated → hospital cannot reach dispatch) and records contradictions, information gaps and a change log naming its evidence.
- **Guards** (deterministic, after every model call): quotes must be verbatim substrings of the transcript or message, otherwise they are removed and the fact downgraded to `inferred`. A single citizen cannot make a fact `verified`. Zones must exist, and every session stays in the picture.
- **Correlation hints**: union-find over sessions that are close in space and time or name the same place. Place names match through a consonant skeleton plus edit distance, because speech recognition misspells unfamiliar names: "Lail Apartments" still matches "Lale Apartments".
- **Rate limits**: each model has its own client-side token bucket, synchronised from Groq's `x-ratelimit-*` headers, so requests wait for budget rather than failing. Output budgets are sized per request to stay within the per-minute limit. In live mode, a request that cannot be sent yet is deferred and batched with the next.
- **Failure is never silent**: a failed or deferred request leaves the session held on its pre-triage floor and retries on the next update. Pending work and errors are shown in the dashboard.
- **Recordings**: `make record` runs the same pipeline live and stores every output with a hash of its inputs (`scenarios/cache/`). The offline evaluation and CI replay them strictly: a missing or stale recording is an error, never a substitute.

## Priority policy

No weighted scores. Explicit tiers, first match wins:

- **T1 life safety**: the AI's category or life threat, or a life-safety pre-triage flag on the session or any report of the same incident. AI uncertainty cannot lower this.
- **T2 critical facility or emergency operation**. Before analysis, a responder or facility source also lands here.
- **T3 isolated population**, and sessions still awaiting analysis, which are held above routine traffic until the AI has read them.
- **T4 routine population traffic.**
- **T5 non-urgent.**

Within a tier, sessions are ordered lexicographically by:

1. access to help, as road travel time from the nearest hospital or rescue base, in bands (farther first);
2. the fused probability that the life threat is real;
3. connectivity state;
4. the conservative upper bound of people affected;
5. arrival time.

- **Road routing** (`optimization/routing.py`): the road network is derived from zone geometry:
  - **Structure**: a Euclidean minimum spanning tree (Kruskal with union-find) plus each zone's three nearest neighbours.
  - **Edges**: each edge takes the worse road condition of its two zones. Blocked roads are removed, limited ones run at 15 km/h, open ones at 40 km/h.
  - **Travel times**: one multi-source Dijkstra gives every zone its travel time to help.
- **Evidence fusion** (`optimization/fusion.py`):
  - **Life threat**: a Bayesian update in log-odds. Each independent source adds evidence weighted by its role's likelihood ratio (responder 9, facility 6, operator 4, citizen 3), and repeats from one source count once. Where the AI and pre-triage disagree, the source is neutral and the session is flagged.
  - **People affected**: Marzullo's algorithm finds the people count most reports agree on and flags outliers.

## Admission: the gateway

`optimization/admission.py` runs once per simulated minute over the capacity network in `optimization/flow.py`:

- **Capacity network**: one flow graph per network family, sharing a source.
  - Cellular: core → backhaul → access assets (towers, satellite access) → zone.
  - TETRA site → zone; bridged mesh node → zone; satellite messaging → zone.
  - Assets are node-split, so a backhaul link's capacity caps every tower behind it, and radio capacity is shared across the zones an asset covers.
- **Lexicographic maximum flow**: classes are routed one at a time in queue order, each by augmenting paths (Edmonds–Karp) in the residual network. A path may reroute traffic that is already admitted, for example from one covering tower to another, but can never reduce it. So the head of the queue gets capacity first and nothing admitted earlier is displaced. Sessions are all-or-nothing; background traffic is fluid. Integer units keep it exact.
- **Each tick**:
  1. Sessions past their holding time complete.
  2. Connected sessions are routed first and never pre-empted. If their site fails they drop and are held again.
  3. Connected background traffic keeps its capacity.
  4. Held sessions and waiting background attempts are admitted in policy order.
- **Background traffic**: the zone's ordinary demand (population × demand per person), modelled as a fluid. Calls end with a mean holding time of 3 minutes, new attempts arrive at the matching rate, and attempts waiting longer than 5 minutes give up.
- **Lifeline's policy**:
  - **Urgent first**: tiers 1–3 go first, in urgency order.
  - **Capacity held back**: when a T1 or T2 session doesn't fit yet, the capacity it could already use is held back for it. A large session, such as a hospital's 12-unit data link, is then not starved by small routine traffic. This applies only if the zone could ever carry the session.
  - **Routine traffic**: routine and non-urgent sessions keep arrival order with the background traffic. Lifeline never reorders ordinary traffic among itself.
- **Baselines**, on the same traffic and network:
  - `arrival`: a gateway without content analysis, first come first served, with backfilling.
  - `uncontrolled`: no gateway. Blocked callers retry, and every waiting attempt in a zone has the same chance at freed capacity. Seeded.

## Capacity planning

The gateway orders traffic; it cannot carry a session where there is no capacity at all, such as a cut-off village, a mesh island or a radio dead zone. For those sessions, `optimization/interventions.py` generates candidates from the scenario's assets:

- traffic rebalancing;
- satellite activation;
- mesh bridging.

Each candidate has explicit preconditions: power, coverage, bridge range. `optimization/allocator.py` searches combinations of scarce resources and simulates each plan end to end: effects, then network analysis, then routing every open session in queue order. The winning plan carries the most T1 sessions, then T2 and so on, preferring fewer scarce resources and then a shorter ETA. Rejected alternatives are reported as *infeasible* (naming the failed precondition) or *dominated* (naming the better use).

## Decisions and simulation

The engine (`simulation/engine.py`) advances in one-minute ticks:

1. Release the events due.
2. Run the AI stages on pending work.
3. Rank.
4. Admit.
5. Re-plan.

Interventions are approved by an operator (`approve` / `reject`) or, with `auto_approve`, by the engine in plan order. Each decision is logged with its actor and reason. An approved intervention takes effect after its ETA. With `compare`, the baseline gateways run alongside on the same traffic. The dashboard shows each session's wait under all three policies.

## Evaluation

`lifeline/evaluation.py` (`make evaluate`) runs two experiments:

1. **Scenario replays** with the recorded AI outputs and automatic approval. It reports each tier group's mean wait from interception to first connection, and the share connected within 2 minutes, under the three policies.
2. **A load sweep**: seeded Monte Carlo on one congested cell, background load 1.2× to 2× capacity. It reports life-safety mean and 90th-percentile waits.

## Safety principles

- The AI never invents facts, never computes capacity or feasibility, and never acts.
- A pre-triage floor holds possible life-safety sessions at the top until the AI has read them; a failed AI request never drops or delays a session below that floor.
- Connected sessions are never pre-empted; routine traffic is never reordered among itself; nothing is discarded.
- All network actions are simulated. Every decision, automatic or by an operator, is logged with its reason.
