# spec-ledger

Guidance for agents working in this repository. How the code works today is in
[docs/dev-guide.md](docs/dev-guide.md), the proposal in [docs/history/proposal.md](docs/history/proposal.md)
and the Phase 1 design in [docs/design.md](docs/design.md).

## Project

A CLI and local review page that reads Markdown specs, samples candidate implementations, surfaces inputs
where they disagree, and records answers as examples and decisions.

## Data model

Four record types are human-written: clauses, examples, invariants, and decisions. Everything else is derived
and disposable, except two kept files: the configuration file, and the failures file, which is
machine-written, committed beside the ledger and holds each recorded failure until it is cleared.

## Rules

- Only the deterministic oracle may mark a clause verified. Agents and critics propose, they never decide.
- Agents must not edit the spec files or the oracle while generating code from a spec. Treat both as
  read-only. When building spec-ledger itself, agents may write the oracle's code but must not edit its tests
  while coding. The owner approves those tests first and reviews every change to the judge and status rules.
  Those rules live in `src/spec_ledger/judging/` and in `src/spec_ledger/spec/invariants.py`,
  `src/spec_ledger/spec/records.py`, `src/spec_ledger/spec/reader.py`, `src/spec_ledger/spec/ledger.py`,
  `src/spec_ledger/spec/ledger_writer.py`, `src/spec_ledger/ambiguity/questions.py`,
  `src/spec_ledger/review/confirm.py`, `src/spec_ledger/review/answers.py`,
  `src/spec_ledger/review/bindings.py`, `src/spec_ledger/review/examples.py`,
  `src/spec_ledger/review/pages.py`, `src/spec_ledger/review/proposals.py`, `src/spec_ledger/review/server.py`
  and `src/spec_ledger/store.py`.
- Every trust status names its evidence tier and the code hash it was checked against. Never show a bare
  checkmark.
- Claims in docs must cite a source or be labeled as our judgment.

## Setup and checks

```sh
uv sync --all-extras    # the environment
npm ci                  # the formatters and linters, and the pre-commit check
```

Before reporting a change, run what CI's lint and test jobs run:

```sh
npm run check    # formatting, doc links, and the lint of the Python code and the kits; npm run format fixes
uvx pyright==1.1.414    # the version in .github/workflows/ci.yml
uv run pytest --ignore=tests/oracle
uv run pytest -c tests/oracle/pytest.ini tests/oracle   # the strict oracle
```

Every formatter and linter skips `tests/oracle/` and `tests/fixtures/`: they are hash-checked, so no tool may
rewrite them. Prettier also skips the specs, the ledgers and the demos (see `.prettierignore`).

## Scope

The tool is written in Python and checks Python, TypeScript, Java, Kotlin, C++ and Go code through language
kits. Do not build a new spec language or a C back end yet.

## Project decisions

The owner makes product, scope and architecture decisions for the project. (These are not the `decisions`
records in the data model, which belong to a spec.) When a change needs one, stop and ask before writing it
into any document or code: state the choice, the options and a recommendation. This covers the target user,
scope and phases, gate thresholds, the file format, licensing, and any new component. Choices inside an
accepted decision (wording, structure, naming) proceed without asking.

If the owner defers a decision, open a GitHub issue titled `Decision: <question>` with the options, a
recommendation, a default and a deadline, and add it to the open questions in `docs/decisions.md`. A default
is what happens if nothing is decided by the deadline; until the owner accepts it, documents describe it as
proposed.

## Research

Delegate web research to the `researcher` agent in `.claude/agents/researcher.md`. Name the track in the
brief: business, product or technical.

## Critique

When the owner asks for feedback or a review, use the critics in `.claude/agents/`:

- `adopter-critic` for the proposal's product, adoption and roadmap claims.
- `technical-critic` for the design, and later the code.
- `critic` for a single draft or implementation checked against the rules above.

Relay each critic's objections in full and separately; where two disagree, show the disagreement and leave the
choice to the owner.
