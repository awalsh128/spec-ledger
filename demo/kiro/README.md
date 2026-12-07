# Demo: a Kiro spec with a grace period that reads two ways

A small project laid out as Kiro lays out a feature spec, and the steps to see spec-ledger find where the spec can be read two ways and record your answer.

- `project/.kiro/specs/late-fees/requirements.md`: the spec, a Kiro requirements document with one user story and four EARS acceptance criteria for a library's late fee.
- `project/.kiro/specs/late-fees/requirements.ledger.yaml`: the records you would write by hand: three clauses sharing one binding, two examples and an invariant.
- `project/src/fees.py`: the code it describes, `late_fee(days_late)`.
- `project/spec-ledger.yaml`: the configuration `spec-ledger init --detect --yes` wrote.
- `../fake_search.py`: runs `search` with two scripted candidates instead of real Claude Code sessions.

The ambiguity: criterion 2 gives a 2-day grace period, and criterion 3 charges "25 cents for each day late" after it. Is a book 3 days late charged for 3 days (75 cents) or for the 1 day past the grace period (25 cents)? The spec does not say, the examples do not touch it, and the code picks one reading without saying so.

This folder is outside the package. `tests/test_demos.py` runs these steps in CI. Run everything from the repository root. The [Kiro section of the user guide](../../docs/user-guide.md#-add-it-to-an-existing-project) explains each step on a larger, real spec.

## 🧰 Needs

Python 3.12+ and uv (`uv sync` once). **Docker running** for `check`, `search`, `report` (to call a pass current) and the review page's Ledger and Questions views. `init`, `read`, `bind` and `binding-hash` do not need it.

## 🧪 Walkthrough

> [!WARNING]
> Work in a copy, because the steps write into the project folder.

```sh
D=$(mktemp -d)
cp -r demo/kiro/project/. "$D"
```

1. The configuration. It is already in the copy; this is how it was made, from an empty folder holding the spec and `src/`:
   ```sh
   uv run spec-ledger init --detect --yes
   ```
   ```
   specs: .kiro/specs/*/requirements.md (Kiro)
   source roots: src (the folder exists)

   Proposed spec-ledger.yaml:
   source_roots: [src]
   specs: [.kiro/specs/*/requirements.md]

   These match 1 spec file(s): .kiro/specs/late-fees/requirements.md

   Wrote spec-ledger.yaml.
   ```
2. Read the spec. Each acceptance criterion is one proposed clause, with its heading path and the anchor that the ledger holds. The ledger accepts criteria 2, 3 and 4 as `c2`, `c1` and `c3`:
   ```sh
   uv run spec-ledger read "$D/.kiro/specs/late-fees/requirements.md"
   ```
   ```
   .../requirements.md: 6 proposed clauses, 5 skipped blocks
   ...
   line 17  Requirements Document > Requirements > Requirement 1 > Acceptance Criteria
       WHEN a book is returned after the grace period THEN the system SHALL charge 25 cents for each day late.
       anchor: {file: requirements.md, headings: [Requirements Document, Requirements, Requirement 1, Acceptance Criteria], hash: cf6cc487...}
   ```
   The other three proposals (the introduction, the user story and criterion 1) stay on the Clauses view; accept or discard them there.
3. Draft a binding from the function's signature. It writes nothing; the ledger's binding adds the domain (`min: 0, max: 60`) and names the output `fee`:
   ```sh
   uv run spec-ledger bind fees:late_fee "$D"
   ```
   ```yaml
   binding:
     call: fees:late_fee
     inputs:   # add the domain: min, max, values
       days_late: { type: int }
     outputs:
       result: { type: int }   # name each output field
     errors: []
   ```
4. Confirm the binding. Until then `check` runs nothing and says `the binding is not confirmed as written`. Start the page, open the printed URL, go to **Clauses**, press **Confirm binding** under `c1`, then stop it with Ctrl-C:
   ```sh
   uv run spec-ledger review "$D"
   ```
   (Or print the hash with `uv run spec-ledger binding-hash "$D/.kiro/specs/late-fees/requirements.ledger.yaml"`, which gives `c1: confirmed: 0793942d...`, and paste the `confirmed:` line into the binding.)
5. Check the examples and the invariant (Docker). `c1` has no example of its own yet:
   ```sh
   uv run spec-ledger check "$D"
   ```
   ```
   .kiro/specs/late-fees/requirements.md c1: not checked  no checks: the clause has no accepted example
   .kiro/specs/late-fees/requirements.md c2: pass  1 of 1 examples
   .kiro/specs/late-fees/requirements.md c3: pass  1 of 1 examples
       invariants: pass  i1: 61 cases, the whole domain, 0 refused
   ```
6. Search for disagreement (Docker). The fake candidates follow the two readings, and disagree first at 3 days:
   ```sh
   uv run python demo/fake_search.py "$D" kiro
   ```
   ```
   .kiro/specs/late-fees/requirements.md c1: 4 candidates, 61 probes
       ...
       1 open question(s), showing 1:
         days_late=3: fee=25 (2); fee=75 (2)  [19 of 61 probes]
   ```
   The real `spec-ledger search` starts Claude Code sessions in a container and may count against your usage. This script replaces them, so it shows the flow and says nothing about what a model would write.
7. See the status. All three clauses share the function, so all three read `ambiguous`:
   ```sh
   uv run spec-ledger report "$D"
   ```
   ```
   .kiro/specs/late-fees/requirements.md c1: ambiguous: 1 open question(s); beneath it, unchecked: not checked: no accepted example or invariant; search: searched (fake, 4 candidates, 61 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   ```
8. Answer it. Start the page again, open **Questions**, and press **Pick reading2** (`fee=75`: every day late is charged once the grace period is over). That writes an example `e3` (`days_late: 3`, `fee: 75`, `source: decision:d1`) and a decision `d1` into the ledger.
9. Check again, then report. No clause is ambiguous now, and `c1` is checked by the example your answer wrote:
   ```sh
   uv run spec-ledger check "$D" && uv run spec-ledger report "$D"
   ```
   ```
   .kiro/specs/late-fees/requirements.md c1: example-verified: 1 of 1 examples at bfa6007f598a; sources: 0 human, 1 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; search: searched before records changed (fake, 4 candidates, 61 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   .kiro/specs/late-fees/requirements.md c2: example-verified: 1 of 1 examples at bfa6007f598a; sources: 1 human, 0 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; search: searched before records changed (fake, 4 candidates, 61 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   .kiro/specs/late-fees/requirements.md c3: property-checked: i1: 61 cases, the whole domain, 0 refused at bfa6007f598a; 1 examples; sources: 1 human, 0 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; search: searched before records changed (fake, 4 candidates, 61 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   ```
   `[record changes cannot be checked]` is there because the copy is not a git repository; in your own repository, `report` flags records that differ from the last commit instead.
