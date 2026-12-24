# Walkthrough: one spec, one ambiguity, one answer

When a spec can be read two ways, whoever writes the code has to guess, and a coding agent guesses without telling you. Spec Ledger finds the exact input where two readings differ, asks you which is right, and keeps your answer as a check on the code.

Here the spec is one sentence: "Orders of 100 or more ship free." The code is one function, `fee(total)`. In 13 steps you check the code against the spec, find an input that two readings treat differently, and record your answer.

You need no agent and no sign-in: the search in step 9 is scripted. To use Spec Ledger on your own project instead, see the [user guide](../docs/user-guide.md).

## 🧰 Needs

Python 3.12 or later, [uv](https://docs.astral.sh/uv/) and git, with **Docker running**. Clone this repository and run `uv sync` in it once. The code runs in the image `python:3.12-slim`. If you don't have it, step 2 says so and prints the `docker pull` command to run, which needs the network.

Run every command from the top folder of this repository.

## 🧪 Steps

To see all of it at once, run `uv run python demo/run.py shipping`. CI runs the same command and compares what each step prints. In the output below, `...` stands for text left out.

1. Make a copy of the project. The steps write into it, so it goes in a new temporary folder with its own git repository, and your clone stays as it is. Nothing is printed: `D` now holds the folder's path, which `echo "$D"` shows. To start again, make a new copy.
   ```sh
   D=$(uv run python demo/run.py shipping --new)
   ```
2. Check that this machine has what the steps need. If something is missing, `doctor` marks it `FAILED` and prints the fix; run that, then `doctor` again:
   ```sh
   uv run spec-ledger doctor "$D"
   ```
   ```
   ok      python: Python 3...
   ok      docker: Docker is reachable
   ok      image: python:3.12-slim is present
   ...
   ```
3. Read the spec. Each rule it finds is a proposed **clause**. This project has already accepted its one clause, as `c1`. The anchor is how Spec Ledger later notices that the sentence changed:
   ```sh
   uv run spec-ledger read "$D/shipping.md"
   ```
   ```
   .../shipping.md: 1 proposed clauses, 0 skipped blocks

   line 1  ...
       Orders of 100 or more ship free.
       anchor: {file: shipping.md, headings: [], hash: 2feac2d8...}
   ```
4. Draft a **binding**, which says which function a clause is about and what goes in and out. `shipping:fee` is the function `fee` in the module `shipping`. This prints a draft and writes nothing:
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
   You don't edit anything here. The finished binding is already in the **ledger**, `shipping.ledger.yaml`, the file beside the spec that holds the records a person makes. It fills in what the comments ask for: `total` goes from 0 to 1000, and the output is named `fee`.
5. Open the review page, if you want to press the buttons yourself. On your own project, this page is where you accept, confirm and answer. In this walkthrough it is optional: the commands in steps 6 and 11 start the page, press the button and stop it again. To use it, open a second terminal in the same folder, set `D` there to the path that `echo "$D"` printed (`D=/tmp/spec-ledger-demo-shipping-...`), run `uv run spec-ledger review "$D"` and open the address it prints. **Clauses** shows `c1` and its binding.
6. Confirm the binding. Until you do, `check` runs nothing for this clause. Press **Confirm binding** on **Clauses**, or run:
   ```sh
   uv run python demo/press.py "$D" "Confirm binding"
   ```
   ```
   Confirm binding: Written. Review the change and commit it.
   ```
   No need to commit yet: step 12 commits everything.
7. Check the code. An **example** is one input and the output you expect. The ledger has one: an order of 50 pays a fee of 5. This runs the function on it, in Docker:
   ```sh
   uv run spec-ledger check "$D"
   ```
   ```
   Results of this run. For the trust status of each clause, run report.
   shipping.md c1: pass  1 of 1 examples
   ```
8. See the status. `example-verified` means every example passes:
   ```sh
   uv run spec-ledger report "$D"
   ```
   ```
   shipping.md c1: example-verified: 1 of 1 examples at a09226ce735f; sources: 1 human, 0 from an answer; ...; search: not searched [records not committed]
   ```
   - `a09226ce735f` identifies the code that was checked. When the code changes, this result stops counting.
   - `sources` says who wrote the examples: a person wrote this one, and none came from an answer yet.
   - `[records not committed]` is there because step 6 changed the ledger. It goes away in step 12.

   One passing example does not show that everyone reads the spec the same way. The next step looks for an input where they would not.
9. Search for an ambiguity. A search has an agent write several **candidates**, versions of the function made from the spec and its ledger without seeing your code. It runs them all on the same inputs, called **probes**, and keeps the inputs where they disagree. Here four scripted candidates follow two readings:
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
   They agree on every probe but one. For an order of exactly 100, two candidates ship it free and two charge 5, the fee from the ledger's example.

   The real `spec-ledger search` starts Claude Code sessions in a container and may count against your usage. This script replaces them, so it shows the steps and says nothing about what a model would write.
10. See the status again. The code still passes its example, but `c1` is now `ambiguous`, with one open question:
    ```sh
    uv run spec-ledger report "$D"
    ```
    ```
    shipping.md c1: ambiguous: 1 open question(s); beneath it, example-verified: 1 of 1 examples at a09226ce735f; ... [records not committed]
    ```
11. Answer the question. You decide what the sentence means. Here, take "100 or more" to include an order of exactly 100, so it ships free: that is reading 1, `fee=0`. Press **Pick reading1** on **Questions**, or run the command below. Your answer goes into the ledger as a decision and a new example.
    ```sh
    uv run python demo/press.py "$D" "Pick reading1"
    ```
    ```
    Pick reading1: Written. Review the change and commit it.
    ```
12. Commit the confirmed binding and your answer, so they are kept with the spec:
    ```sh
    git -C "$D" add --all && git -C "$D" commit --quiet --message "Answer the question"
    ```
13. Check and report once more. The new example is checked too, and `c1` is no longer `ambiguous`:
    ```sh
    uv run spec-ledger check "$D" && uv run spec-ledger report "$D"
    ```
    ```
    Results of this run. For the trust status of each clause, run report.
    shipping.md c1: pass  2 of 2 examples
    shipping.md c1: example-verified: 2 of 2 examples at a09226ce735f; sources: 1 human, 1 from an answer; ...; search: searched before records changed ...
    ```
    `searched before records changed` is not a problem. It says the search ran before your answer was added. On your own project, search again when you want to look for more.

The question is settled: your answer is now a checked example, committed beside the spec. If someone changes the code so that an order of exactly 100 pays, `check` fails. [Why Spec Ledger](../README.md#why-spec-ledger) says where this helps.

## 🧭 Where next

| To see | Go to |
| --- | --- |
| Spec Ledger on your own project | `spec-ledger start`, in the [user guide](../docs/user-guide.md#-the-quick-way-spec-ledger-start) |
| What happens when the code, the spec or an answer changes later | [The life of a clause](life/README.md) |
| The same steps on a Kiro spec: is a day inside the grace period charged once that period is over? | [Kiro](kiro/README.md) |
| The same steps on a Spec Kit spec: which way does a half cent round? | [Spec Kit](spec-kit/README.md) |
| The same steps on an OpenSpec spec: is a member idle for exactly 15 minutes signed out? | [OpenSpec](openspec/README.md) |
| Python, TypeScript, Go, Java, Kotlin and C++, and values beyond whole numbers | [The tour of the languages](tour/README.md) |

## 🗺️ Where to see each feature

An index for later. The linked pages explain the terms this walkthrough did not use.

| Feature | See it in |
| --- | --- |
| `doctor`, `read`, `bind`, `review`, `check`, `report`, a scripted `search` | This page |
| `sign-in` and a live `search` | No demo; see the [user guide](../docs/user-guide.md#the-live-sampler) |
| `init --detect`, `binding-hash` | [Kiro](kiro/README.md), [Spec Kit](spec-kit/README.md), [OpenSpec](openspec/README.md) |
| `start --yes --json`, `check --strict`, `report --fresh --json` | [Life of a clause](life/README.md) |
| Choosing another agent for `search` | [Life of a clause](life/README.md), declined before a session starts |
| Python, TypeScript, Go, Java, Kotlin and C++ | [Tour](tour/README.md) |
| Decimals, text, choices, optional values, lists, records, declared errors | [Tour](tour/README.md) |
| Invariants | [Kiro](kiro/README.md), [Spec Kit](spec-kit/README.md), [Tour](tour/README.md) |
| Page: confirm a binding, pick a reading | This page |
| Page: save a binding | [Tour](tour/README.md) |
| Page: add an example | [Life of a clause](life/README.md), [Tour](tour/README.md) |
| Page: accept or discard a clause, every other answer, take an answer back, "was meant to go" | [Life of a clause](life/README.md) |
| Statuses `ambiguous`, `example-verified` | This page |
| Status `property-checked` | [Kiro](kiro/README.md), [Spec Kit](spec-kit/README.md), [Tour](tour/README.md) |
| Statuses `unchecked`, `human-confirmed`, `failing`, `source changed`, `orphaned` | [Life of a clause](life/README.md) |
| The failures file, a stale answer | [Life of a clause](life/README.md) |

These have no demo here. CI checks some of them on their own test projects:

| Feature | Where it is | What CI does |
| --- | --- | --- |
| VS Code | [`editors/vscode`](../editors/vscode/README.md) | Runs its integration suite (`vscode` job) |
| Neovim, Emacs | [`editors/neovim`](../editors/neovim/README.md), [`editors/emacs`](../editors/emacs/README.md) | Runs each against the server (`editors` job) |
| JetBrains IDEs, Zed | [`editors/jetbrains`](../editors/jetbrains/README.md), [`editors/zed`](../editors/zed/README.md) | Builds and unit tests them (`jetbrains` and `zed` jobs) |
| Helix, Sublime Text | [`editors/helix`](../editors/helix/README.md), [`editors/sublime`](../editors/sublime/README.md) | Nothing |
| GitHub Action | [User guide](../docs/user-guide.md#-using-it-in-ci) | Runs it on [failing projects](../action/test/fixtures) (`action-on-a-failing-project` job) |
| Standalone binary | [`tests/test_binary.py`](../tests/test_binary.py) | Builds and tests it on four platforms (`binary` job) |

## 🚧 Not covered

- A live search: it needs an agent's image built and a one-time sign-in inside it, so no demo runs one.
- Projects with third-party dependencies: no demo has any.
- Float, date and date-time values.
- Moving a spec and resolving a merge conflict: see the [user guide](../docs/user-guide.md#renaming-or-moving-a-spec).

## 📁 Files here

- `project/shipping.md`: the spec.
- `project/src/shipping.py`: the code.
- `project/shipping.ledger.yaml`: the ledger, with one clause, its binding and one example.
- `project/spec-ledger.yaml`: the configuration, as `spec-ledger init` writes it.
- `run.py`: runs a demo from its README. `uv run python demo/run.py` lists them, and `all` runs every one.
- `press.py`: presses a button on the review page of a demo copy.
- `fake_search.py`: runs `search` with four scripted candidates that follow two readings.
