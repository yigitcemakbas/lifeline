# Data

This page lists every data set behind the papers, where it comes from, who labelled it, and whether it is in the repository. No data come from a user study, and no recording of a real call was used.

## In the repository

| Data | Files | Origin | Labels |
|---|---|---|---|
| Four scenarios with 63 requests and 15 status reports | [`scenarios/*.json`](../scenarios) | Invented for the project | `paper/experiments/reference_labels.json`, assigned once with an AI tool |
| 39 spoken requests | [`scenarios/audio`](../scenarios/audio) | Generated from the texts in the scenarios with the voices of macOS (`make audio`) | – |
| Recorded outputs of the models for the scenarios | [`scenarios/cache`](../scenarios/cache) | Whisper and gpt-oss at Groq (`make record`), stored with a hash of the exact input | – |
| 48 answers | [`evaluation/answers.json`](../evaluation/answers.json) | Invented; used while the instruction was written | In the file |
| 96 held-out answers in six languages | [`heldout.py`](../paper/experiments/heldout.py) | Written by an AI tool after the first instruction was fixed; not checked by native speakers | In the file |
| Readings of all answers and messages | [`results/e7*`, `e14*`, `e24*`](../paper/experiments/results) | gpt-oss-120b and gpt-oss-20b at Groq | – |
| Random demand and random networks | None: they are generated from fixed random numbers by the scripts | `gateway_des.py`, `variants.py`, `e16_random.py`, `e30_second_simulation.py` | Known by construction |
| Literature search | `literature_hits.json`, [`literature_screening.json`](../paper/experiments/literature_screening.json) | [OpenAlex](https://openalex.org), 27 December 2026 | Screening decisions made with an AI tool |
| Bibliographic records | `paper/build/refs_raw.json` | [Crossref](https://www.crossref.org) | – |

## Not in the repository

**Messages from Haiti, Pakistan and the United States (E14 and E24).** Real people sent them during disasters. Robert Munro published them as [Disaster Response Messages](https://github.com/rmunro/disaster_response_messages) under the licence CC BY 4.0, after messages with sensitive information had been removed. The licence would allow copies, but the authors of the messages did not agree to appear in this repository. It therefore contains only their identifiers, the levels, and those expressions of the project's own word lists that occur in them. The one exception is a message of six words without a name or an address, which both papers quote in order to explain why it was placed last. A test in `tests/test_reproduction.py` checks that no text, quotation or summary is added to the result files by accident.

This prepares them:

```bash
cd paper/experiments
../../.venv/bin/python fetch_messages.py ../../../haiti_messages
```

1. The script downloads two files from a fixed version of the publisher's repository and compares their SHA-256 sums.
2. It draws the samples again. For E14, these are all 165 messages with the label *search and rescue*, and 40 medical requests, 40 other requests and 60 unrelated messages, drawn with the fixed random number 14. For E24, these are all other messages from Haiti that mention rubble or trapped people (37), 26 messages from Pakistan and the United States, and 40 unrelated messages, drawn with the number 24.
3. It compares the identifiers with those behind the published tables.
4. It counts how many of the 21 messages about rubble or trapped people reached each level.

If the messages are read again, their texts are sent to the service that runs the language model.

Please cite the source: Robert Munro, *Processing short message communications in low-resource languages*, PhD dissertation, Stanford University, 2012.

**Abstracts of the literature search.** `literature_search.py` stores them locally. They were removed from the published file, because they belong to the publishers.

## Rights

- The scenarios, the invented answers, the labels and the results were made for this project.
- The voices of macOS may be used for personal, non-commercial projects under Apple's software licence. The recordings in `scenarios/audio` are therefore not free for other uses. Anyone who needs free recordings can generate them again from the texts with another program and record the transcripts with `make record`.
- The outputs of gpt-oss and Whisper come from models with open licences (Apache 2.0 and MIT).
