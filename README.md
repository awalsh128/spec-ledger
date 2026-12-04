# spec-ledger

spec-ledger is an open-source tool idea that finds ambiguity in agent specs, shows it as concrete examples, and keeps a per-clause trust ledger. See the [proposal](docs/proposal.md) for the case and roadmap, and the [Phase 1 design](docs/design.md), a draft, for how it would work.

Status: proposal. A prototype build started on 2026-12-03; Phase 1 has not been passed or approved.

## Prototype

A prototype is being built ([build plan](docs/build-plan.md)). It is not usable yet.

```sh
uv run pytest
```

`tests/oracle/` holds the tests the owner approves. Agents must not edit approved ones while coding.
