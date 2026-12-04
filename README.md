# spec-ledger

spec-ledger is an open-source tool idea that finds ambiguity in agent specs, shows it as concrete examples, and keeps a per-clause trust ledger. See the [proposal](docs/proposal.md) for the case and roadmap, and the [Phase 1 design](docs/design.md), a draft, for how it would work.

Status: proposal, Phase 1 prototype not started.

## Prototype

A prototype is being built ([build plan](docs/build-plan.md)). It is not usable yet.

```sh
uv run pytest
```

`tests/oracle/` holds the owner-approved tests. Agents must not edit them.
