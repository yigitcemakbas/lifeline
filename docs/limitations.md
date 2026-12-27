# Limitations

This list states what the project has not shown. It summarises Section 11 of the [extended paper](../paper/Lifeline_paper.pdf), which gives the reasons. Where a limit was measured, the experiment is named, and Sections 8 and 9 of the extended paper describe it.

**In short:** Lifeline orders calls correctly in software. Whether people would answer its question, whether handsets and operators would work with it, and how well a language model recognises danger in real calls are open questions. It must not be used for real emergencies.

## What was never tested

1. **No operator network.** The gateway ran with software telephones on one computer and in a 5G network that runs in software (E25). There was no commercial IMS, no radio cell and no mobile telephone.
2. **No radio channels.** The admission control of a radio cell was not part of any test. The results do not show that Lifeline can order access to radio channels. If an operator reserves the radio resources before the request reaches the gateway, a held call occupies what it waits for, and the order has no benefit.
3. **No users.** How many people answer, how quickly, how honestly and how clearly are assumptions. The benefit depends on them more than on anything else: users in danger wait 284 seconds if nobody answers, 25 if 60% answer, and 13 if everybody does (E3).
4. **No real calls.** The scenarios, the voices and most answers were invented.
5. **No emergency service, authority or member of the public** has commented on the axioms.

## What the results depend on

6. **The request has to reach the gateway.** If no station or satellite hears the telephone, Lifeline cannot help. If only one of 20 attempts to send a message succeeds, most of the benefit is lost: 277 instead of 320 seconds (E31).
7. **The order does not create capacity.** Users whose requests can wait pay for the benefit: 331 instead of 277 seconds on average, and 529 seconds if they say honestly that they can wait (E3).
8. **Silence is rewarded.** Users who can wait and do not answer wait 35 seconds. No order that protects people who cannot answer can avoid this without another sign of distress (Proposition 3 of the extended paper).
9. **Lies can remove the benefit.** If users learn to claim a danger, the mean wait of users in danger rises to 263 seconds, and at three times the capacity to 673 seconds, which is no better than the order of arrival (E9).
10. **Dialling an emergency number is as good, if everybody in danger does it.** The advantage over present networks exists only for people in danger who call another number (E15).
11. **Areas without any network** gain little: 37% of their life-threatening requests were ever connected in the random networks, almost the same under every method. Knowing the content of the requests did not improve the choice of the area that is reconnected first (E16).
12. **The simulator assumes too much.** It knows every request in an isolated area and assumes that every repair is approved at once and succeeds.

## The language models

13. **They miss dangers in real messages.** Of 21 messages from Haiti that mention rubble or trapped people, the larger model placed 10 at the highest level, 8 at other levels above requests that can wait, and 3 last (E14). Not every one of these messages describes a person in danger, but the simulations assume 95%, which is too favourable. Of eight further messages about people who may be trapped, the larger model placed five and the smaller model one at the highest level (E24). With a recognition of 50%, users in danger wait 156 seconds, and a person whose danger is missed waits as long as someone whose request can wait (E9).
14. **They read the same answer differently at different times**, even with temperature 0.
15. **A confident error is not caught.** The rules protect against silence, doubt and a failure of the model, but not against a danger that the model confidently reads as harmless.
16. **The word lists are weak.** They recognised none of the 24 immediate dangers in the held-out answers.
17. **Attempts to manipulate the model** were tested with about a dozen examples and not systematically.
18. **The free service is too slow for a disaster.** Twenty congested stations need about five readings per second (E18). Operation on an operator's own server is supported and was not measured.

## The data and the checks

19. **One author and one AI tool** made the design, the program, the invented data, the labels and the checks. Nobody labelled the data a second time, so the agreement between annotators is unknown.
20. **The eight messages about people who may be trapped (E24) were selected by the AI tool**, and nobody checked the selection.
21. **The 48 answers were used during development**, so results with them are too favourable. The 96 held-out answers are not independent of the project either.
22. **Nobody outside the project has reproduced the results yet**, and the papers have not been peer reviewed.
23. **The proofs were checked with programs** and not by an expert in queueing theory. Proposition 6 of the extended paper requires that patience is exponentially distributed; with constant patience, its formula is wrong (E29).

## The program

24. The gateway supports SIP over UDP and IPv4 without encryption. It runs as one process, and there is no takeover by a second computer.
25. A station whose stated number of channels is too low is not noticed.
26. How long a mobile telephone keeps a held call is not known. If telephones end it after 15 seconds and half of the users give up each time, users in danger wait 229 seconds (E19).
27. Travel times are estimated from positions and not from real roads, and the location is that of the telephone. With severe shortage, the head start for distant callers helps those far from a hospital at the expense of those near it (E12).
28. Calls that enter an area from outside are not ordered.
