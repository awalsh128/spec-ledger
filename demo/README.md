# Demo: find an ambiguity in a one-line spec

A small project where the spec leaves a boundary open, and the steps to see spec-ledger find it and record your answer.

- `project/shipping.md`: the spec, one sentence: "Orders of 100 or more ship free."
- `project/src/shipping.py`: the code it describes, `fee(total)`.
- `project/shipping.ledger.yaml`: the records you would write by hand: one clause, its binding, one example.
- `project/spec-ledger.yaml`: the configuration `spec-ledger init` writes.
- `run.py`: runs a demo from its README, checking what each step prints. `uv run python demo/run.py` lists them, and `all` runs every one.
- `press.py`: presses a button on the review page of a demo copy, for a step that is a click.
- `fake_search.py`: runs `search` with two scripted candidates instead of real Claude Code sessions.

The same loop, on a spec written in each framework's own layout and format:

| Demo | Spec | Ambiguity the search finds |
| --- | --- | --- |
| [Kiro](kiro/README.md) | `.kiro/specs/late-fees/requirements.md`, EARS acceptance criteria | Is a day inside the grace period charged once the grace period is over? |
| [Spec Kit](spec-kit/README.md) | `specs/001-child-fares/spec.md`, `FR-nnn` requirements and Given/When/Then scenarios | Which way does a half cent round? |
| [OpenSpec](openspec/README.md) | `openspec/specs/sessions/spec.md`, a SHALL requirement and its scenarios | Is a member idle for exactly 15 minutes signed out? |

What happens after a clause passes, on this same project, is in [the life of a clause](life/README.md): the other ways to answer, a wrong example, a code change, a spec change and a sentence that comes and goes.

What a binding can hold beyond whole numbers, in Python, TypeScript and Go, is in [the tour of the languages](tour/README.md): a method, an async function, decimals, choices, optional values, lists, records and errors.

This folder is outside the package. CI runs every command below and compares what it prints. Run everything from the repository root.

> [!NOTE]
> To use spec-ledger on your own project instead, see the [user guide](../docs/user-guide.md).

## 🧰 Needs

Python 3.12+, uv (`uv sync` once) and git. **Docker running** for `check`, `search`, `report` (to call a pass current) and the review page's Ledger and Questions views. `init`, `read`, `bind` and `binding-hash` do not need it. The first `check` also needs the network, to build an image.

## 🧪 Walkthrough

> [!TIP]
> `uv run spec-ledger start "$D"` (after the copy below) opens a Set up page that walks steps 1 to 5 and 8 with the same clicks. The scripted search in step 6 stays here: `start` offers the real sign-in and search, and does not use `fake_search.py`.

Run all of it with `uv run python demo/run.py shipping`, or step by step as below. The first step copies the project to a new temporary folder and commits it there, because the steps write into it. To start again, take a new copy.

```sh
D=$(uv run python demo/run.py shipping --new)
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
2. Read the spec. It prints the clause and its anchor, which matches the one in the ledger:
   ```sh
   uv run spec-ledger read "$D/shipping.md"
   ```
   ```
   .../shipping.md: 1 proposed clauses, 0 skipped blocks

   line 1  ...
       Orders of 100 or more ship free.
       anchor: {file: shipping.md, headings: [], hash: 2feac2d8...}
   ```
3. Draft a binding from the function's signature. It prints a draft to compare with the ledger's binding and writes nothing:
   ```sh
   uv run spec-ledger bind shipping:fee "$D"
   ```
   ```yaml
   binding:
     call: shipping:fee
     inputs:   # add the domain: min, max, values
       total: { type: int }
     outputs:
       result: { type: int }   # name each output field
     errors: []
   ```
4. Confirm the binding. Until then `check` runs nothing and says `the binding is not confirmed as written`. Start the page with `uv run spec-ledger review "$D"`, open the printed URL, go to **Clauses**, press **Confirm binding**, then stop it with Ctrl-C. This command presses the same button:
   ```sh
   uv run python demo/press.py "$D" "Confirm binding"
   ```
   ```
   Confirm binding: Written. Review the change and commit it.
   ```
   (A clause with no binding can also be bound from a form on the Clauses view, then confirmed there.)
5. Check the example against the code (Docker). `c1` passes, with the one example. (You can also add an example from the Clauses view: type the expected output first, then it runs.)
   ```sh
   uv run spec-ledger check "$D"
   ```
   ```
   Results of this run. For the trust status of each clause, run report.
   shipping.md c1: pass  1 of 1 examples
   ```
6. Search for disagreement (Docker). The fake candidates disagree at `total=100`, where the spec's "or more" and the example's silence leave two readings:
   ```sh
   uv run python demo/fake_search.py "$D"
   ```
   ```
   Scripted candidates stand in for the agent below: no session starts and nothing is sent.
   ...
   shipping.md c1: 4 candidates, 200 probes
       ...
       1 open question(s), showing 1:
         total=100: fee=0 (2); fee=5 (2)  [1 of 200 probes]
   ```
   The real `spec-ledger search` starts Claude Code sessions in a container and may count against your usage. This script replaces them, so it shows the flow and says nothing about what a model would write. The lines about sessions and tools are the ones a real search prints.
7. See the status. `c1` now reads `ambiguous`, with one open question:
   ```sh
   uv run spec-ledger report "$D"
   ```
   ```
   shipping.md c1: ambiguous: 1 open question(s); beneath it, example-verified: 1 of 1 examples at ...
   ```
8. Answer it. Start the page again, open **Questions**, and press **Pick reading1** (`fee=0`: an order of exactly 100 ships free). That writes an example and a decision into `shipping.ledger.yaml`. Or press it from here:
   ```sh
   uv run python demo/press.py "$D" "Pick reading1"
   ```
   ```
   Pick reading1: Written. Review the change and commit it.
   ```
9. Commit the answer, then check and report again. The new example is checked too: `c1` is no longer `ambiguous`, and the search line says it was run before the records changed:
   ```sh
   git -C "$D" add --all && git -C "$D" commit --quiet --message "Answer the question"
   ```
   ```sh
   uv run spec-ledger check "$D" && uv run spec-ledger report "$D"
   ```
   ```
   Results of this run. For the trust status of each clause, run report.
   shipping.md c1: pass  2 of 2 examples
   shipping.md c1: example-verified: 2 of 2 examples at ...; sources: 1 human, 1 from an answer; ...; search: searched before records changed ...
   ```

## 🚧 Not covered

- The real sampler: it needs the sampling image built and a one-time sign-in inside it, and this demo does not use it.
- Projects with third-party dependencies: this one has none.
