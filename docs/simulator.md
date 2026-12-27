# The simulator

People do not only call. The simulator applies the idea of the gateway to a whole damaged network with calls, text messages, the data links of hospitals, rescue radio, and messages over mesh and satellite networks. It is a research tool and separate from the gateway. The network, the calls, and their voices are invented, whereas the transcription and the analysis are performed by real models.

> [!WARNING]
> The simulator assumes that it can hear what every caller says, even in seven sessions from places without a working network. The gateway does not make this assumption. The results below therefore show what an order achieves *if the words are known*, and not what a network would achieve.

![Dashboard of the simulator with the scenario of a city](dashboard.png)

## Running the simulator

```bash
make run         # dashboard in the browser, with live models (needs GROQ_API_KEY in .env)
make evaluate    # replays the scenarios with recorded outputs of the models (needs no key)
```

The four scenarios are files that contain neither code nor expected results. [The guide to the scenarios](../scenarios/README.md) describes them, their format, and how to add one.

## What it does

- **Learning what is at stake.** The simulator transcribes speech, reads every message, and combines reports about the same event. A person who does not mention a danger therefore benefits from what others have reported.
- **Setting the order.** Levels, the distance to help, and the evidence from independent sources determine the order. [Architecture](architecture.md#priority-policy) lists the rules.
- **Keeping the order.** If an area has been cut off, the simulator determines which of the remaining equipment could reconnect it, and it gives the restored capacity to the most urgent requests first. Which area is reconnected first is a separate question, and knowing the content of the requests did not improve this choice (E16).

## Algorithms

| Question | Method |
|---|---|
| Which request receives capacity? | Lexicographic maximum flow over a capacity graph (core, transport links, towers, zones). Requests are inserted in the order of the line, and each is routed by augmenting paths (Edmonds and Karp), which may move admitted traffic to another tower but cannot reduce it. Capacity is reserved for large urgent requests until they fit. |
| Is the threat to life real? | Bayesian update in log-odds. Every independent source adds evidence according to its reliability, and repeated messages from one telephone count once. |
| How many people are affected? | The interval intersection of Marzullo finds the number on which most reports agree and marks outliers. The order uses the conservative maximum. |
| How far away is help? | A road graph is derived from the geometry of the zones (minimum spanning tree of Kruskal and nearest neighbours). One run of Dijkstra's algorithm with all hospitals and rescue bases as sources gives the travel time of every zone. |
| Do two reports name the same place? | Union-find over requests that are close in space and time or name the same place. Names are compared by their consonants and by the edit distance, because speech recognition misspells unfamiliar names. |
| Which equipment reconnects an area? | Search over combinations of the available interventions, each of which is simulated completely. |

## Results in the scenarios

`make evaluate` produces both tables. The recorded outputs of the models and fixed random numbers make them repeatable. The scenarios were written for this project, which can favour the system, so the papers also use [randomly generated networks](../README.md#results).

<!-- evaluation:start -->
Scenario replay: mean wait from interception to connection (share connected within 2 min)

| | Lifeline | First come, first served | No gateway (today) |
|---|---|---|---|
| Dense urban environment: life safety (10) | 0.4 min (90%) | 3.2 min (50%) | 8.5 min (50%) |
| Dense urban environment: facility and operations (3) | 2.3 min (67%) | 19.0 min (0%) | 17.4 min (0%) |
| Dense urban environment: routine (11) | 2.5 min (55%) | 2.6 min (45%) | 3.5 min (55%) |
| Mountainous and isolated communities: life safety (9) | 12.6 min (67%) | 15.1 min (22%) | 14.8 min (22%) |
| Mountainous and isolated communities: routine (6) | 7.2 min (0%) | 7.2 min (0%) | 6.8 min (0%) |
| Coastal infrastructure blackout: life safety (4) | 15.0 min (50%) | 40.8 min (0%) | 41.5 min (0%) |
| Coastal infrastructure blackout: facility and operations (3) | 3.3 min (67%) | 5.3 min (33%) | 7.3 min (33%) |
| Coastal infrastructure blackout: routine (7) | 3.9 min (57%) | 3.9 min (57%) | 4.8 min (57%) |
| Metro fibre cut (non-disaster): life safety (3) | 14.3 min (67%) | 16.0 min (33%) | 16.3 min (0%) |
| Metro fibre cut (non-disaster): facility and operations (1) | 0.0 min (100%) | 0.0 min (100%) | 0.0 min (100%) |
| Metro fibre cut (non-disaster): routine (6) | 2.0 min (67%) | 2.0 min (67%) | 1.6 min (50%) |

Load sweep: life-safety mean wait / 90th percentile (100 trials per load)

| | Lifeline | First come, first served | No gateway (today) |
|---|---|---|---|
| background 1.2x capacity | 0.0 / 0 min | 4.9 / 6 min | 4.4 / 12 min |
| background 1.5x capacity | 0.0 / 0 min | 5.6 / 6 min | 6.7 / 18 min |
| background 2.0x capacity | 0.0 / 0 min | 5.9 / 6 min | 10.4 / 27 min |
<!-- evaluation:end -->

*First come, first served* is a gateway without an analysis of the content. *No gateway* means that refused callers dial again and that every attempt has the same chance. The levels in these tables were assigned by Lifeline itself. The papers use reference labels instead, so their numbers for the same scenarios differ.

Some waits for life safety remain long under every rule, because nothing can carry the request until service returns, and an order cannot change this.
