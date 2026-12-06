# Spec Ledger

[![CI](https://github.com/awalsh128/spec-ledger/actions/workflows/ci.yml/badge.svg)](https://github.com/awalsh128/spec-ledger/actions/workflows/ci.yml)

A CLI and local review page that reads Markdown specs, finds where candidate implementations disagree, and records your answers as examples and decisions.

Status: early and pre-release, used by its owner. It is not published to any registry, and Phase 1 has not been passed or approved. The case and roadmap are in the [proposal](docs/proposal.md), the design in [docs/design.md](docs/design.md) and the milestones (M0 to M8, all built) in the [build plan](docs/build-plan.md).

## Quick start

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/). `check`, `search` and `report` also need Docker running.

```sh
uv sync
uv run spec-ledger --help
uv run spec-ledger doctor          # checks Python, git, Docker and the image; prints the fix for each failure
spec-ledger start                  # in your project: doctor, detected config, then a guided Set up page
```

To add it to a project that already has code and specs, see the [user guide](docs/user-guide.md).

[demo/README.md](demo/README.md) walks one small project through the whole loop: read a spec, confirm a binding, check an example, search for disagreement, answer the question.

## Commands

| Command | Does |
| --- | --- |
| `read` | Propose clauses from Markdown specs |
| `start` | Guided setup: doctor, detected configuration, then the Set up page; `--yes --json` for agents and CI |
| `doctor` | Check this machine can run spec-ledger, and print the fix for each failure |
| `init` | Write the configuration file; `--detect` proposes it from the folder's layout |
| `bind` | Draft a binding from a function's signature |
| `binding-hash` | Print the value that confirms each binding |
| `check` | Run the accepted examples against the code |
| `search` | Sample candidates and show where they disagree |
| `report` | Print the trust status of every clause |
| `review` | Serve the review page on this machine |

## Tests

```sh
uv run pytest
```

Container tests need Docker and are reported as not run without it.

## Contributing

Read [AGENTS.md](AGENTS.md) first. In short: only the deterministic oracle may mark a clause verified, and agents must not edit the approved tests in `tests/oracle/` while coding. The owner approves those tests and reviews every change to the judge and status rules.
