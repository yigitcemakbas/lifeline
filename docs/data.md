# Data

This page lists every data set behind the papers, where it comes from, who labelled it, and whether it is in the repository. No data come from a user study, and no recording of a real call was used.

## In the repository

| Data | Files | Origin | Labels |
|---|---|---|---|
| Four scenarios with 63 requests and 15 status reports | [`scenarios/*.json`](../scenarios) | Invented for the project | Listed in Appendix E of the [extended paper](../paper/Lifeline_paper.pdf), assigned once with an AI tool |
| 39 spoken requests | [`scenarios/audio`](../scenarios/audio) | Generated from the texts in the scenarios with the voices of macOS (`make audio`) | – |
| Recorded outputs of the models for the scenarios | [`scenarios/cache`](../scenarios/cache) | Whisper and gpt-oss at Groq (`make record`), stored with a hash of the exact input | – |
| 48 answers | [`evaluation/answers.json`](../evaluation/answers.json) | Invented; used while the instruction was written | In the file |

## Not in the repository

The scripts, settings, and result files of the experiments are not part of the repository. The papers describe the experiments and their results, and they use the following further data.

**96 held-out answers in six languages (E7).** An AI tool wrote them after the first instruction to the language model had been fixed, and native speakers did not check them. Appendix F of the extended paper lists them.

**Random demand and random networks.** They were generated from fixed random numbers. Appendix B of the extended paper lists the parameters.

**Messages from Haiti, Pakistan and the United States (E14 and E24).** Real people sent them during disasters. Robert Munro published them as [Disaster Response Messages](https://github.com/rmunro/disaster_response_messages) under the licence CC BY 4.0, after messages with sensitive information had been removed. The licence would allow copies, but the authors of the messages did not agree to appear in this repository. The one exception is a message of six words without a name or an address, which both papers quote in order to explain why it was placed last. Section 8 of the extended paper describes how the samples were drawn.

Please cite the source: Robert Munro, *Processing short message communications in low-resource languages*, PhD dissertation, Stanford University, 2012.

**Literature search.** The queries were sent to [OpenAlex](https://openalex.org) on 27 December 2026, and the decisions were made with an AI tool. Appendix G of the extended paper describes the search.

## Rights

- The scenarios, the invented answers, the labels and the results were made for this project.
- The voices of macOS may be used for personal, non-commercial projects under Apple's software licence. The recordings in `scenarios/audio` are therefore not free for other uses. Anyone who needs free recordings can generate them again from the texts with another program and record the transcripts with `make record`.
- The outputs of gpt-oss and Whisper come from models with open licences (Apache 2.0 and MIT).
