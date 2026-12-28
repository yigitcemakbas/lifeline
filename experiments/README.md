# The experiments

This folder contains the scripts, settings, and results of all experiments in the [short paper](../paper/Lifeline_short_paper.pdf) and the [extended paper](../paper/Lifeline_paper.pdf).

| File or folder | Content |
|---|---|
| [`results/`](results) | Published numbers as JSON |
| [`experiments.json`](experiments.json) | Command, settings, and requirements of every experiment |
| [`reproduce.py`](reproduce.py) | Repeats experiments and compares the values with the published ones |
| [`gateway_des.py`](gateway_des.py), [`variants.py`](variants.py), [`common.py`](common.py) | Simulation of one station with the ordering code of the gateway, its variants, and shared functions |
| [`instructions/`](instructions) | The three versions of the instruction to the language model |
| [`net5g/`](net5g) | The 5G network of experiment E25 |
| [`reference_labels.json`](reference_labels.json), [`heldout.py`](heldout.py) | Labels of the scenarios, and the 96 held-out answers |

From the main folder of the repository, `make reproduce-quick` repeats the quick simulations and `make reproduce` all of them. A single experiment is started from this folder:

```bash
../.venv/bin/python reproduce.py E3
```

[REPRODUCING.md](../REPRODUCING.md) describes the requirements and what cannot be repeated exactly.

## List of experiments

Experiments marked *exact* start from fixed random numbers and have to give the published values again. E21 and E22 are missing in the list because their scripts belong to E19-phones and E9.

| Experiment | Subject | What it shows | Scripts | Repetition |
|---|---|---|---|---|
| example | Worked example with eight callers | How the rules place eight callers | [`example.py`](example.py) | exact |
| E1 | Four emergency scenarios | Waits in the replays under every compared order | [`e1c_setup_time.py`](e1c_setup_time.py), [`e1b_picture.py`](e1b_picture.py) | exact |
| E2 | One congested cell | Life-threatening requests at seven loads | [`e2_cell.py`](e2_cell.py) | exact |
| E3 | One station with the gateway | The main result: 25 s instead of 278 s for users in danger, and how it depends on every assumption | [`e3_gateway.py`](e3_gateway.py), [`e3b_detail.py`](e3b_detail.py) | exact |
| E4 | Ordering code against queueing theory | The formulas for marked callers, for backlogs and for several levels hold for the code that orders real calls | [`e4_theory.py`](e4_theory.py), [`e4c_backlog.py`](e4c_backlog.py), [`e4d_levels.py`](e4d_levels.py) | exact |
| E5 | Speech recognition on the recordings | Word error rate of the stored transcripts | [`e5_speech.py`](e5_speech.py) | exact |
| E5-noise | Speech recognition with other voices behind | Word error rate with noise | [`e5b_noise.py`](e5b_noise.py) | external service |
| E6 | Running time of the ordering | Microseconds for each operation | [`e6_scale.py`](e6_scale.py) | depends on the computer |
| E7 | Reading 48 answers | Dangers that the models recognise | [`e7_answers.py`](e7_answers.py) | external service |
| E7-heldout | Reading 96 held-out answers | Dangers that the models recognise in answers written after the instruction | [`e7b_heldout.py`](e7b_heldout.py) | external service |
| E7-report | Statistics of the held-out readings | Tables of the held-out answers, computed from the stored readings | [`e7b_report.py`](e7b_report.py) | exact |
| E8 | Signalling of one waiting call | Messages and bytes between the gateway and a waiting telephone | [`e8_signalling.py`](e8_signalling.py) | depends on the computer |
| E9 | Changed rules and unfavourable conditions | Surges, wrong channel numbers, false claims, fake calls and learning | [`e9_variants.py`](e9_variants.py), [`e22_lies.py`](e22_lies.py) | exact |
| E10 | The gateway is killed while calls wait | Places and answers survive | [`e10_failover.py`](e10_failover.py) | depends on the computer |
| E11 | Thousands of held calls | Processor load, memory and messages | [`e11_signalling_scale.py`](e11_signalling_scale.py) | depends on the computer |
| E12 | Distance to help | Longest time until help under four orders | [`e12_distance.py`](e12_distance.py) | exact |
| E13 | Complete outage and return | 71 s instead of 292 s after the station returns | [`e13_outage.py`](e13_outage.py) | exact |
| E14 | Messages from Haiti, 2010 | How the models read real messages | [`e14_haiti.py`](e14_haiti.py) | external service |
| E15 | Priority for emergency numbers | The strongest rule of present networks, with and without Lifeline | [`e15_number.py`](e15_number.py) | exact |
| E16 | Random damaged networks | Share of life-threatening requests connected in 400 generated networks | [`e16_random.py`](e16_random.py) | exact |
| E17 | Unknown capacity | The gateway finds out what a station can carry | [`e17_discovery.py`](e17_discovery.py) | exact |
| E18 | Speed of the language model | Waits when the model is slower than the answers | [`e18_reader.py`](e18_reader.py) | exact |
| E19 | Telephones that give up | Waits when telephones end a held call by themselves | [`e19_handset.py`](e19_handset.py) | exact |
| E19-phones | Two real SIP telephones hold for ten minutes | baresip and PJSIP keep the call | [`e21_hold.py`](e21_hold.py) | software telephones |
| E20 | Every telephone calls at once | Time until every call has a place | [`e20_storm.py`](e20_storm.py) | depends on the computer |
| E23 | Users who give up | Proposition on abandonment, by simulation | [`e23_theorem.py`](e23_theorem.py) | exact |
| E24 | Further messages, extended instruction | Messages about rubble or trapped people that nobody had read before | [`e24_unseen.py`](e24_unseen.py), [`e24b_repeat.py`](e24b_repeat.py) | external service |
| E25 | A 5G network in software | Order by the readings of the language model, timers, sleeping handsets and a failed cell in Open5GS, UERANSIM and Kamailio | [`e25_core.py`](e25_core.py) | Docker |
| E26 | Other distributions | Durations and patience that are not exponential | [`e26_shapes.py`](e26_shapes.py) | exact |
| E27 | Silence against false claims | Where the benefit disappears | [`e27_map.py`](e27_map.py) | exact |
| E28 | Only a digit gets through | 23 s with correct digits, 73 s if one in five is wrong | [`e28_digit.py`](e28_digit.py) | exact |
| E29 | Independent checks of the proofs | A Markov chain and full enumeration, without the code of the gateway | [`e29_proofs.py`](e29_proofs.py) | exact |
| E30 | A second simulation | E3 again with a program written separately | [`e30_second_simulation.py`](e30_second_simulation.py) | exact |
| E31 | Scarce signalling | How much of the benefit is lost when requests do not arrive | [`e31_signalling_loss.py`](e31_signalling_loss.py) | exact |
| E32 | A stricter rule for the last place | Three rules for calls that the model reads as harmless | [`e32_confirmed.py`](e32_confirmed.py) | exact |
| E33 | Restricted access to the cell | How much the order still helps if a cell lets fewer calls than text messages through | [`e33_access.py`](e33_access.py) | exact |
| E34 | Lines of an emergency centre | Unfavourable in part: the order by answers if every caller has dialled an emergency number | [`e34_centre.py`](e34_centre.py) | exact |
| E35 | Several unfavourable assumptions at once | How much of the benefit remains if fewer callers answer, digits are wrong, callers lie and the model reads badly | [`e35_unfavourable.py`](e35_unfavourable.py) | exact |
| E36 | Callers in danger who call early or late | Unfavourable: the proposition on callers who give up fails if callers in danger call at other times than others | [`e36_timing.py`](e36_timing.py) | exact |
| E37 | Travel time and survival | Unfavourable: the head start for distant callers can lower the number of survivors | [`e37_survival.py`](e37_survival.py) | exact |
