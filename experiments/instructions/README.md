# The three versions of the instruction to the language model

The instruction that tells the language model how to read an answer was changed twice during the work. A result can only be repeated with the version that produced it, so all three are kept here.

| Version | Written on | Change | Published readings |
|---|---|---|---|
| [1](instruction_1.txt) | 25 December 2026 | First version | E7: `e7_*`, `e7b_*`, `e7b_report`; first look at the development messages from Haiti: `e14_dev_first_*` |
| [2](instruction_2.txt) | 26 December 2026 | Asks for a translation, for whether the words were understood, and for missing essentials; a rule about people who are reported alive under rubble. Revised with the development messages from Haiti only. | E14: `e14_held_*`, `e14_dev_original_*`; repetition of E7: `e7c_*` |
| [3](instruction_3.txt) | 26 December 2026 | The rule about rubble covers everybody who may still be there or cannot leave a place | E24: `e24_*`, `e24b_repeat` |

Version 3 is the one in [`lifeline/line/reading.py`](../../lifeline/line/reading.py), and `tests/test_reproduction.py` checks that the two are equal. An earlier version is selected with an environment variable:

```bash
LIFELINE_INSTRUCTION=1 python reproduce.py E7 E7-heldout
LIFELINE_INSTRUCTION=2 python reproduce.py E14 --haiti ../../haiti_messages
```

Two things cannot be repeated exactly. The models run at Groq with temperature 0 but do not always give the same reading of the same answer, which the papers report. The gateway also began to send random names instead of numbers for the answers in a request between versions 1 and 2, which changes the request slightly.

The `e7c_*` files are kept as evidence for the sentence in the extended paper that compares the versions. They were written by `e7_answers.py` and `e7b_heldout.py` (`e7c_dev_*`, `e7c_held_*`) and by `e7c_slow.py` (`e7c_gpt-oss-120b`, which stopped after 50 of 96 answers because the free quota was used up). `e14_dev_*` are readings of the messages with which version 2 was developed. They are not results, because the instruction had been adapted to them.
