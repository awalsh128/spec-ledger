# spec-ledger's own spec (pilot)

> A small pilot: spec-ledger reads, binds and checks this file like any other spec. Each list item states one
> rule about a function in `src/spec_ledger`, in the words of the [Phase 1 design](design.md). The block quotes
> name the source of each rule; the reader skips block quotes, so they are not clauses. Rules about a function
> that takes or returns a type outside the closed set (a dataclass, a tuple) stay unbound until it has a plain
> wrapper, so they show as unchecked.

## Reading a spec into clauses

> Sources: design.md, [Reading a spec into clauses](design.md#reading-a-spec-into-clauses) (Q-340 to Q-343,
> D-53, Q-143); `tests/oracle/test_framework_reading.py`.

- A Spec Kit paragraph that starts with `**Why this priority**:` or `**Independent Test**:` is skipped as a story
  note, not proposed as a clause.
- A Spec Kit header block, made of `**Feature Branch**:`, `**Created**:`, `**Status**:` and `**Input**:` lines, is
  skipped as metadata.
- The `**Acceptance Scenarios**:` label is skipped as a label, and stays the context of the scenarios under it.
- A paragraph that carries none of the Spec Kit markers is proposed as a clause, so a Kiro or plain-Markdown file
  reads as it did before the framework rules.
- A clause whose prose contains `[NEEDS CLARIFICATION: …]` carries the marker text, and the marker changes no status.
  A marker quoted in a code span or a code block flags nothing.
- In an OpenSpec file, a list under a `Scenario:` heading whose every item starts with GIVEN, WHEN, THEN, AND or
  BUT is one clause, its steps joined, with the statement under the nearest `Requirement:` heading as context.
- A clause's anchor hash covers its context (its parent items and a lead-in paragraph ending in a colon) as well
  as its text, after whitespace normalization.

## Values

> Sources: design.md, [Comparing outcomes](design.md#comparing-outcomes) (Q-35) and
> [Values](design.md#values); `tests/oracle/test_places.py` (Q-191).

- A decimal's places are the digits after the point that carry a value: trailing zeros are not places, so
  `1.2300` has two.
- Decimals are compared exactly and never rounded, so a question shows two decimals the same way exactly when they
  are equal: `144.0` reads as `144.00` does, and `144.004` does not.

## Candidate sampling

> Sources: design.md, [Candidate sampling](design.md#candidate-sampling) (validity: a candidate that fails to
> parse is discarded). That the reply must hold exactly one fenced block is our reading of the code, pinned in
> `tests/ambiguity/test_sampler.py`, not a design rule.

- The code of a candidate is taken from its reply only when the reply holds exactly one fenced block; a reply with
  none, or with more than one, gives no code.

## Trust status

> Sources: design.md, [Trust status](design.md#trust-status) (Q-147, Q-19).

- The headline is the first row that applies, in this order: source changed, failing, ambiguous,
  property-checked, example-verified, human-confirmed. When none applies, the clause is unchecked.
- An orphaned clause sits outside that order: it is never verified, and a recorded failure shows under it.
- A failure stays until a later check clears it: evidence going out of date does not remove it.
