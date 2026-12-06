# spec-ledger

Guidance for agents working in this repository. The proposal is in [docs/proposal.md](docs/proposal.md) and the Phase 1 design in [docs/design.md](docs/design.md).

## Project

A CLI and local review page that reads Markdown specs, samples candidate implementations, surfaces inputs where they disagree, and records answers as examples and decisions.

## Data model

Four record types are human-written: clauses, examples, invariants, and decisions. Everything else is derived and disposable, except two kept files: the configuration file, and the failures file, which is machine-written, committed beside the ledger and holds each recorded failure until it is cleared.

## Rules

- Only the deterministic oracle may mark a clause verified. Agents and critics propose, they never decide.
- Agents must not edit the spec files or the oracle while generating code from a spec. Treat both as read-only. When building spec-ledger itself, agents may write the oracle's code but must not edit its tests while coding. The owner approves those tests first and reviews every change to the judge and status rules. Those rules live in `judging/` and in `spec/invariants.py`, `spec/records.py`, `spec/reader.py`, `spec/ledger.py`, `spec/ledger_writer.py`, `ambiguity/questions.py`, `review/confirm.py`, `review/answers.py`, `review/bindings.py`, `review/examples.py`, `review/pages.py`, `review/proposals.py`, `review/server.py` and `store.py`.
- Every trust status names its evidence tier and the code hash it was checked against. Never show a bare checkmark.
- Claims in docs must cite a source or be labeled as our judgment.

## Scope

Phase 1 targets Python only. Do not build a new spec language or a C back end yet.

## Project decisions

The owner makes product, scope and architecture decisions for the project. (These are not the `decisions` records in the data model, which belong to a spec.) When a change needs one, stop and ask before writing it into any document or code: state the choice, the options and a recommendation. This covers the target user, scope and phases, gate thresholds, the file format, licensing, and any new component. Choices inside an accepted decision (wording, structure, naming) proceed without asking.

If the owner defers a decision, open a GitHub issue titled `Decision: <question>` with the options, a recommendation, a default and a deadline, and add it to the open questions table in `docs/proposal.md`. A default is what happens if nothing is decided by the deadline; until the owner accepts it, documents describe it as proposed.

## Confidentiality

The repository is private until the owner publishes it. Until then, requests to anything outside it (web search, page fetches, any external service) name only the public tool, paper or technique being looked up, and nothing from the proposal or the design is posted elsewhere.

## Research

Delegate web research to the `researcher` agent in `.claude/agents/researcher.md`. Name the track in the brief: business, product or technical.

## Critique

When the owner asks for feedback or a review, use the critics in `.claude/agents/`:

- `adopter-critic` for the proposal's product, adoption and roadmap claims.
- `technical-critic` for the design, and later the code.
- `critic` for a single draft or implementation checked against the rules above.

Relay each critic's objections in full and separately; where two disagree, show the disagreement and leave the choice to the owner.
