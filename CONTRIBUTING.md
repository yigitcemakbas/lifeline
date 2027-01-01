# Contributing

Lifeline is a research project, so a justified objection is as useful as a change of the code.

## Reporting a problem

Please open an [issue](https://github.com/yigitcemakbas/lifeline/issues) in one of these cases:

- **An experiment gives other numbers.** Attach `experiments/reproduced/report.json`, which names your system and every difference. [REPRODUCING.md](REPRODUCING.md) explains which experiments have to give the same numbers.
- **A proof contains an error, or an assumption is missing.** Name the proposition with its number in [Axioms, model, propositions and proofs](docs/derivations.md).
- **A claim goes beyond its evidence.** Name the paper and the section.
- **You disagree with an axiom.** State which one, and which order would result without it.
- **The gateway behaves differently from its [description](docs/gateway.md).**

Please do not include recordings, messages, telephone numbers, or other data of real people in an issue.

## Changing the code

```bash
python3 -m venv .venv
make install
make check
```

`make check` runs the style check, the type check, and all tests, and it has to pass before a change is proposed. A new behaviour needs a test. The title of a pull request follows [Conventional Commits](https://www.conventionalcommits.org), for example `fix(line): keep the place of a caller who hangs up`.

[AGENTS.md](AGENTS.md) contains the conventions in detail. The most important ones are the following:

- The language model provides evidence, and fixed rules determine the order.
- The program does not contain any rule for a particular type of disaster.
- Published results are written by the scripts and are not edited by hand. A change that alters them has to update the results and the papers as well.

The code is licensed under the [Apache License 2.0](LICENSE), and contributions to it are accepted under the same licence. Please open an issue before you prepare a larger contribution.
