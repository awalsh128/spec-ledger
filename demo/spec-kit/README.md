# Demo: a Spec Kit spec that rounds a half cent

A small project laid out as Spec Kit lays out a feature, and the steps to see spec-ledger find where the spec can be read two ways and record your answer.

- `project/specs/001-child-fares/spec.md`: the spec, a Spec Kit feature specification with one user story and its Given/When/Then acceptance scenarios, an edge case, three functional requirements (`FR-001` to `FR-003`) and a success criterion (`SC-001`), for child fares on a bus.
- `project/specs/001-child-fares/spec.ledger.yaml`: the records you would write by hand: five clauses sharing one binding, three examples and an invariant.
- `project/src/fares.py`: the code it describes, `fare(adult_fare, age)`.
- `project/spec-ledger.yaml`: the configuration `spec-ledger init --detect --yes` wrote.
- `../fake_search.py`: runs `search` with two scripted candidates instead of real Claude Code sessions.

The ambiguity: `FR-003` says *round a half fare to the nearest cent*, and the spec's own edge case asks what happens when half the fare is not a whole number of cents. Half of an odd fare is exactly halfway between two cents, and "nearest" does not say which way a tie goes. Python's `round` sends ties to the even cent; rounding half up sends them up.

This folder is outside the package. `tests/test_demos.py` runs these steps in CI. Run everything from the repository root. The [Spec Kit section of the user guide](../../docs/user-guide.md#a-spec-kit-project) runs the same loop on a larger, real spec.

## 🧰 Needs

Python 3.12+ and uv (`uv sync` once). **Docker running** for `check`, `search`, `report` (to call a pass current) and the review page's Ledger and Questions views. `init`, `read`, `bind` and `binding-hash` do not need it.

## 🧪 Walkthrough

> [!WARNING]
> Work in a copy, because the steps write into the project folder.

```sh
D=$(mktemp -d)
cp -r demo/spec-kit/project/. "$D"
```

1. The configuration. It is already in the copy; this is how it was made, from an empty folder holding `specs/` and `src/`:
   ```sh
   uv run spec-ledger init --detect --yes
   ```
   ```
   specs: specs/*/spec.md (Spec Kit)
   source roots: src (the folder exists)

   Proposed spec-ledger.yaml:
   source_roots: [src]
   specs: [specs/*/spec.md]

   These match 1 spec file(s): specs/001-child-fares/spec.md

   Wrote spec-ledger.yaml.
   ```
2. Read the spec. Each requirement, success criterion, edge case and acceptance scenario is one proposed clause; the header block, the story notes and the **Acceptance Scenarios** label are skipped:
   ```sh
   uv run spec-ledger read "$D/specs/001-child-fares/spec.md"
   ```
   ```
   .../spec.md: 8 proposed clauses, 12 skipped blocks
   ...
   line 33  Feature Specification: Child fares > Requirements *(mandatory)* > Functional Requirements
       **FR-003**: System MUST round a half fare to the nearest cent.
       anchor: {file: spec.md, headings: ['Feature Specification: Child fares', Requirements *(mandatory)*, Functional Requirements], hash: aa2fa3f8...}
   skipped line 1: heading
   skipped line 3: metadata
   ...
   skipped line 14: story note
   skipped line 16: story note
   skipped line 18: label
   ```
   The ledger accepts `FR-001` as `c1`, `FR-003` as `c2`, the two acceptance scenarios as `c3` and `c4`, and `SC-001` as `c5`. Each scenario's Given and When are an example's `given`, its Then the `expect`. `SC-001` becomes an invariant, `fare <= adult_fare`.
3. Draft a binding from the function's signature. It writes nothing; the ledger's binding adds each input's domain and names the output `fare`:
   ```sh
   uv run spec-ledger bind fares:fare "$D"
   ```
   ```yaml
   binding:
     call: fares:fare
     inputs:   # add the domain: min, max, values
       adult_fare: { type: int }
       age: { type: int }
     outputs:
       result: { type: int }   # name each output field
     errors: []
   ```
4. Confirm the binding. Until then `check` runs nothing and says `the binding is not confirmed as written`. This time from the terminal:
   ```sh
   uv run spec-ledger binding-hash "$D/specs/001-child-fares/spec.ledger.yaml"
   ```
   ```
   c1: confirmed: c9e1901d35185fbe83ab442c2ecff34e1da3d8be53b9cadffb55ad452bcfd110
   ```
   Paste `confirmed: c9e1901d...` as the last line of `c1`'s binding, under `outputs:`. (**Confirm binding** on the page's Clauses view writes the same line.)
5. Check the examples and the invariant (Docker). `c2`, the rounding rule, has nothing to check it:
   ```sh
   uv run spec-ledger check "$D"
   ```
   ```
   specs/001-child-fares/spec.md c1: pass  1 of 1 examples
   specs/001-child-fares/spec.md c2: not checked  no checks: the clause has no accepted example
   specs/001-child-fares/spec.md c3: pass  1 of 1 examples
   specs/001-child-fares/spec.md c4: pass  1 of 1 examples
   specs/001-child-fares/spec.md c5: not checked  no checks: the clause has no accepted example
       invariants: pass  i1: 200 cases, 0 refused
   ```
6. Search for disagreement (Docker). The fake candidates round ties up and to even, and part at an odd fare:
   ```sh
   uv run python demo/fake_search.py "$D" spec-kit
   ```
   ```
   specs/001-child-fares/spec.md c1: 4 candidates, 200 probes
       ...
       1 open question(s), showing 1:
         adult_fare=1, age=5: fare=0 (2); fare=1 (2)  [10 of 200 probes]
   ```
   The real `spec-ledger search` starts Claude Code sessions in a container and may count against your usage. This script replaces them, so it shows the flow and says nothing about what a model would write.
7. See the status. Every clause on the function reads `ambiguous`, `c2` among them:
   ```sh
   uv run spec-ledger report "$D"
   ```
   ```
   specs/001-child-fares/spec.md c2: ambiguous: 1 open question(s); beneath it, unchecked: not checked: no accepted example or invariant; search: searched (fake, 4 candidates, 200 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   ```
8. Answer it. Start the page again (`uv run spec-ledger review "$D"`) and open **Questions**. The question belongs to the rounding rule, so set **for clause** to `c2`, then press **Pick reading1** (`fare=0`: ties go to the even cent, as `src/fares.py` does). That writes an example (`adult_fare: 1, age: 5`, `fare: 0`, `source: decision:d1`) for `c2` and a decision `d1` into the ledger.
9. Check again, then report. No clause is ambiguous now, and `c2` is checked by the example your answer wrote:
   ```sh
   uv run spec-ledger check "$D" && uv run spec-ledger report "$D"
   ```
   ```
   specs/001-child-fares/spec.md c1: example-verified: 1 of 1 examples at 1de6fc9e2e4c; sources: 1 human, 0 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; search: searched before records changed (fake, 4 candidates, 200 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   specs/001-child-fares/spec.md c2: example-verified: 1 of 1 examples at 1de6fc9e2e4c; sources: 0 human, 1 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; search: searched before records changed (fake, 4 candidates, 200 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   specs/001-child-fares/spec.md c3: example-verified: 1 of 1 examples at 1de6fc9e2e4c; sources: 1 human, 0 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; search: searched before records changed (fake, 4 candidates, 200 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   specs/001-child-fares/spec.md c4: example-verified: 1 of 1 examples at 1de6fc9e2e4c; sources: 1 human, 0 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; search: searched before records changed (fake, 4 candidates, 200 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   specs/001-child-fares/spec.md c5: property-checked: i1: 200 cases, 0 refused at 1de6fc9e2e4c; 0 examples; sources: 0 human, 0 from an answer; invariants are as written in the ledger and authorship is not established; not detected: behavior outside these checks, or that depends on the clock; no example checks: fare; search: searched before records changed (fake, 4 candidates, 200 probes, 0 discarded, 0 settled or suppressed) [record changes cannot be checked]
   ```
   `[record changes cannot be checked]` is there because the copy is not a git repository; in your own repository, `report` flags records that differ from the last commit instead. `c5` is `property-checked` by the invariant alone, with no example.
