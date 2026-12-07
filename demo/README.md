# Demo: find an ambiguity in a one-line spec

A small project where the spec leaves a boundary open, and the steps to see spec-ledger find it and record your answer.

- `project/shipping.md`: the spec, one sentence: "Orders of 100 or more ship free."
- `project/src/shipping.py`: the code it describes, `fee(total)`.
- `project/shipping.ledger.yaml`: the records you would write by hand: one clause, its binding, one example.
- `project/spec-ledger.yaml`: the configuration `spec-ledger init` writes.
- `fake_search.py`: runs `search` with two scripted candidates instead of real Claude Code sessions, for this demo and the three below.

The same loop, on a spec written in each framework's own layout and format:

| Demo | Spec | Ambiguity the search finds |
| --- | --- | --- |
| [Kiro](kiro/README.md) | `.kiro/specs/late-fees/requirements.md`, EARS acceptance criteria | Is a day inside the grace period charged once the grace period is over? |
| [Spec Kit](spec-kit/README.md) | `specs/001-child-fares/spec.md`, `FR-nnn` requirements and Given/When/Then scenarios | Which way does a half cent round? |
| [OpenSpec](openspec/README.md) | `openspec/specs/sessions/spec.md`, a SHALL requirement and its scenarios | Is a member idle for exactly 15 minutes signed out? |

This folder is outside the package. `tests/test_demos.py` runs each demo's steps in CI. Run everything from the repository root.

> [!NOTE]
> To use spec-ledger on your own project instead, see the [user guide](../docs/user-guide.md).

## 🧰 Needs

Python 3.12+ and uv (`uv sync` once). `uv run spec-ledger doctor` checks the rest. **Docker running** for `check`, `search`, `report` (to call a pass current) and the review page's Ledger and Questions views. `read` and `bind` do not need it.

## 🧪 Walkthrough

> [!TIP]
> `uv run spec-ledger start "$D"` (after the copy below) opens a Set up page that walks steps 1 to 4 and 7 with the same clicks. The scripted search in step 5 stays here: `start` offers the real sign-in and search, and does not use `fake_search.py`, which only fits this project.

> [!WARNING]
> Work in a copy, because the steps write into the project folder.

```sh
D=$(mktemp -d)
cp -r demo/project/. "$D"
```

1. Read the spec. It prints the clause and its anchor, which matches the one in the ledger:
   ```sh
   uv run spec-ledger read "$D/shipping.md"
   ```
2. Draft a binding from the function's signature. It prints a draft to compare with the ledger's binding and writes nothing:
   ```sh
   uv run spec-ledger bind shipping:fee "$D"
   ```
3. Confirm the binding (a clause with no binding can also be bound from a form on the Clauses view, then confirmed there). A binding runs only after you confirm it as written. Start the page, open the printed URL, go to Clauses, press **Confirm binding**, then stop it with Ctrl-C:
   ```sh
   uv run spec-ledger review "$D"
   ```
4. Check the example against the code (Docker). (You can also add an example from the Clauses view: type the expected output first, then it runs.) `c1` passes, with the one example:
   ```sh
   uv run spec-ledger check "$D"
   ```
5. Search for disagreement (Docker). The fake candidates disagree at `total=100`, where the spec's "or more" and the example's silence leave two readings:
   ```sh
   uv run python demo/fake_search.py "$D"
   ```
   The real `spec-ledger search` starts Claude Code sessions in a container and may count against your usage. This script replaces them, so it shows the flow and says nothing about what a model would write.
6. See the status. `c1` now reads `ambiguous`, with one open question:
   ```sh
   uv run spec-ledger report "$D"
   ```
7. Answer it. Start the page again, open Questions, and pick the reading that gives `fee=0` at `total=100`. That writes an example and a decision into `shipping.ledger.yaml`:
   ```sh
   uv run spec-ledger review "$D"
   ```
8. Check again, then report. The new example is checked too: `c1` reads `example-verified: 2 of 2 examples`, no longer `ambiguous`, and the search line says it was run before the records changed:
   ```sh
   uv run spec-ledger check "$D" && uv run spec-ledger report "$D"
   ```

## 🚧 Not covered

- The real sampler: it needs the sampling image built and a one-time sign-in inside it, and this demo does not use it.
- Projects with third-party dependencies: this one has none.
