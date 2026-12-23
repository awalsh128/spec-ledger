# Demo: a Spec Kit spec that rounds a half cent

A small project laid out as Spec Kit lays out a feature, and the steps to see spec-ledger find where the spec can be read two ways and record your answer.

- `project/specs/001-child-fares/spec.md`: the spec, a Spec Kit feature specification with one user story and its Given/When/Then acceptance scenarios, an edge case, three functional requirements (`FR-001` to `FR-003`) and a success criterion (`SC-001`), for child fares on a bus.
- `project/specs/001-child-fares/spec.ledger.yaml`: the records you would write by hand: five clauses sharing one binding, three examples and an invariant.
- `project/src/fares.py`: the code it describes, `fare(adult_fare, age)`.
- `project/spec-ledger.yaml`: the configuration that step 2 writes. The copy is made without it.
- `../fake_search.py`: runs `search` with two scripted candidates instead of real Claude Code sessions.

The ambiguity: `FR-003` says *round a half fare to the nearest cent*, and the spec's own edge case asks what happens when half the fare is not a whole number of cents. Half of an odd fare is exactly halfway between two cents, and "nearest" does not say which way a tie goes. Python's `round` sends ties to the even cent; rounding half up sends them up.

This folder is outside the package. CI runs every command below and compares what it prints. Run everything from the repository root. The [Spec Kit section of the user guide](../../docs/user-guide.md#a-spec-kit-project) runs the same loop on a larger, real spec.

## 🧰 Needs

Python 3.12+, uv (`uv sync` once) and git. **Docker running** for `check`, `search`, `report` (to call a pass current) and the review page's Ledger and Questions views. `init`, `read`, `bind` and `binding-hash` do not need it. The first `check` also needs the network, to build an image.

## 🧪 Walkthrough

Run all of it with `uv run python demo/run.py spec-kit`, or step by step as below. The first step copies the project to a new temporary folder and commits it there, because the steps write into it. To start again, take a new copy.

```sh
D=$(uv run python demo/run.py spec-kit --new)
```

In the printed output, `...` stands for text left out.

1. Check this machine has what the steps need. If something is missing, `doctor` prints the fix and exits 1:
   ```sh
   uv run spec-ledger doctor "$D"
   ```
   ```
   ok      python: Python 3...
   ok      docker: Docker is reachable
   ok      image: python:3.12-slim is present
   ...
   ```
2. Write the configuration. `init --detect` finds the layout and the source folder:
   ```sh
   uv run spec-ledger init --detect --yes "$D"
   ```
   ```
   specs: specs/*/spec.md (Spec Kit)
   source roots: src (the folder exists)

   Proposed spec-ledger.yaml:
   source_roots: [src]
   specs: [specs/*/spec.md]

   These match 1 spec file(s): specs/001-child-fares/spec.md

   Wrote .../spec-ledger.yaml.
   ...
   ```
3. Read the spec. Each requirement, success criterion, edge case and acceptance scenario is one proposed clause; the header block, the story notes and the **Acceptance Scenarios** label are skipped:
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
   ...
   ```
   The ledger accepts `FR-001` as `c1`, `FR-003` as `c2`, the two acceptance scenarios as `c3` and `c4`, and `SC-001` as `c5`. Each scenario's Given and When are an example's `given`, its Then the `expect`. `SC-001` becomes an invariant, `fare <= adult_fare`.
4. Draft a binding from the function's signature. It writes nothing; the ledger's binding adds each input's domain and names the output `fare`:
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
5. Confirm the binding. Until then `check` runs nothing and says `the binding is not confirmed as written`. Start the page with `uv run spec-ledger review "$D"`, open the printed URL, go to **Clauses**, press **Confirm binding** under `c1`, then stop it with Ctrl-C. This command presses the same button. (Or print the hash with `uv run spec-ledger binding-hash "$D/specs/001-child-fares/spec.ledger.yaml"` and paste it as `confirmed:` in the binding, under `outputs:`.)
   ```sh
   uv run python demo/press.py "$D" "Confirm binding"
   ```
   ```
   Confirm binding: Written. Review the change and commit it.
   ```
6. Check the examples and the invariant (Docker). `c2`, the rounding rule, has nothing to check it:
   ```sh
   uv run spec-ledger check "$D"
   ```
   ```
   ...
   specs/001-child-fares/spec.md c1: pass  1 of 1 examples
   specs/001-child-fares/spec.md c2: not checked  no checks: the clause has no accepted example
   specs/001-child-fares/spec.md c3: pass  1 of 1 examples
   specs/001-child-fares/spec.md c4: pass  1 of 1 examples
   specs/001-child-fares/spec.md c5: not checked  no checks: the clause has no accepted example
       invariants: pass  i1: 200 cases, 0 refused
   ```
7. Search for disagreement (Docker). The fake candidates round ties up and to even, and part at an odd fare:
   ```sh
   uv run python demo/fake_search.py "$D"
   ```
   ```
   Scripted candidates stand in for the agent below: no session starts and nothing is sent.
   ...
   specs/001-child-fares/spec.md c1: 4 candidates, 200 probes
       ...
       1 open question(s), showing 1:
         adult_fare=1, age=5: fare=0 (2); fare=1 (2)  [10 of 200 probes]
   ```
   The real `spec-ledger search` starts Claude Code sessions in a container and may count against your usage. This script replaces them, so it shows the flow and says nothing about what a model would write. The lines about sessions and tools are the ones a real search prints.
8. See the status. Every clause on the function reads `ambiguous`, `c2` among them:
   ```sh
   uv run spec-ledger report "$D"
   ```
   ```
   specs/001-child-fares/spec.md c1: ambiguous: ...
   specs/001-child-fares/spec.md c2: ambiguous: 1 open question(s); beneath it, unchecked: not checked: no accepted example or invariant; ...
   ...
   ```
9. Answer it. Start the page again (`uv run spec-ledger review "$D"`) and open **Questions**. The question belongs to the rounding rule, so set **for clause** to `c2`, then press **Pick reading1** (`fare=0`: ties go to the even cent, as `src/fares.py` does). That writes an example (`adult_fare: 1, age: 5`, `fare: 0`, `source: decision:d1`) for `c2` and a decision `d1` into the ledger. Or do both from here:
   ```sh
   uv run python demo/press.py "$D" "Pick reading1" for=c2
   ```
   ```
   Pick reading1: Written. Review the change and commit it.
   ```
10. Commit the answer, then check and report again. No clause is ambiguous now, and `c2` is checked by the example your answer wrote:
    ```sh
    git -C "$D" add --all && git -C "$D" commit --quiet --message "Answer the question"
    ```
    ```sh
    uv run spec-ledger check "$D" && uv run spec-ledger report "$D"
    ```
    ```
    ...
    specs/001-child-fares/spec.md c1: example-verified: 1 of 1 examples at ...; sources: 1 human, 0 from an answer; ...
    specs/001-child-fares/spec.md c2: example-verified: 1 of 1 examples at ...; sources: 0 human, 1 from an answer; ...
    specs/001-child-fares/spec.md c3: example-verified: 1 of 1 examples at ...
    specs/001-child-fares/spec.md c4: example-verified: 1 of 1 examples at ...
    specs/001-child-fares/spec.md c5: property-checked: i1: 200 cases, 0 refused at ...; 0 examples; ...
    ```
    `c5` is `property-checked` by the invariant alone, with no example.
