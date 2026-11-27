# spec-ledger

Guidance for agents working in this repository. The full design is in [docs/proposal.md](docs/proposal.md).

## Project

A CLI and local review page that reads Markdown specs, samples candidate implementations, surfaces inputs where they disagree, and records answers as examples and decisions.

## Data model

Four record types are human-written: clauses, examples, invariants, and decisions. Everything else is derived and disposable.

## Rules

- Only the deterministic oracle may mark a clause verified. Agents and critics propose, they never decide.
- Agents must not edit the spec files or the oracle while generating code. Treat both as read-only.
- Every trust status names its evidence tier and the code hash it was checked against. Never show a bare checkmark.
- Claims in docs must cite a source or be labeled as our judgment.

## Scope

Phase 1 targets Python or TypeScript. Do not build a new spec language or a C back end yet.
