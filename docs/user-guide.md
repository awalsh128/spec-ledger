# User guide

How to start using spec-ledger, and how to add it to a project that already has code and Markdown specs.

> [!IMPORTANT] Status: early and pre-release, used by its owner. It is not published to any registry, and
> Phase 1 has not been passed ([README](../README.md)). Everything below was run against `main` on 2026-12-06,
> except where a section says otherwise.

> [!TIP] For one small project end to end, with no setup of your own, follow the [demo](../demo/README.md).

> [!TIP] To see when Spec Ledger is the right tool and when another one is, read the [FAQ](faq.md).

## Contents

1. 🧰 [What you need](#-what-you-need)
2. 📦 [Install](#-install)
3. 🚀 [The quick way: `spec-ledger start`](#-the-quick-way-spec-ledger-start)
4. 🧩 [Add it to an existing project](#-add-it-to-an-existing-project)
5. 📚 [Spec Kit and OpenSpec](#-spec-kit-and-openspec)
6. 🔁 [The daily loop](#-the-daily-loop)
7. 🚦 [Statuses and exit codes](#-statuses-and-exit-codes)
8. 🤖 [Using it in CI](#-using-it-in-ci)
9. 🚧 [Limits](#-limits)

### 🧭 Find it fast

| I want to                                   | Go to                                                                                                          |
| ------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Check my machine has what it needs          | [What you need](#-what-you-need) (`spec-ledger doctor`)                                                        |
| Set up a project with the fewest steps      | [The quick way](#-the-quick-way-spec-ledger-start)                                                             |
| Write `spec-ledger.yaml`                    | [1. Write the configuration](#1-write-the-configuration)                                                       |
| Turn spec text into clauses                 | [2. Read the spec](#2-read-the-spec), [3. Create the ledger](#3-create-the-ledger)                             |
| Point a clause at my function               | [4. Bind a clause](#4-bind-a-clause-to-an-existing-function), [5. Confirm the binding](#5-confirm-the-binding) |
| Know which files to commit                  | [6. Check, and commit](#6-check-and-commit)                                                                    |
| Use a Spec Kit or OpenSpec spec             | [Spec Kit and OpenSpec](#-spec-kit-and-openspec)                                                               |
| Find where my spec is ambiguous, and answer | [Search, questions and answers](#-search-questions-and-answers)                                                |
| Understand a status or a non-zero exit      | [Statuses and exit codes](#-statuses-and-exit-codes)                                                           |
| Gate a pull request on it                   | [Using it in CI](#-using-it-in-ci)                                                                             |
| Clear a recorded failure                    | [The failures file](#the-failures-file)                                                                        |
| Rename or move a spec                       | [Renaming or moving a spec](#renaming-or-moving-a-spec)                                                        |
| Resolve a merge conflict in a ledger        | [Resolving a ledger or failures-file conflict](#resolving-a-ledger-or-failures-file-conflict)                  |
| Sign in for the live search                 | [The live sampler](#the-live-sampler)                                                                          |
| See what it cannot do yet                   | [Limits](#-limits), [Gaps you may hit](#-gaps-you-may-hit)                                                     |

## 🧰 What you need

| Need                                                                              | For                                                                                                                                               |
| --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| Python 3.12 or later and [uv](https://docs.astral.sh/uv/)                         | The tool itself (`pyproject.toml`: `requires-python = ">=3.12"`)                                                                                  |
| Docker, running                                                                   | `check`, `search`, and a current `report`; the review page's Ledger and Questions views. `init`, `read`, `bind` and `binding-hash` do not need it |
| An agent CLI sign-in (Claude Code by default) inside a container                  | `search` only. See [the live sampler](#the-live-sampler)                                                                                          |
| Your code is in one of six languages: Python, TypeScript, Java, Kotlin, C++ or Go | Each has its own needs and limits. See [What can be bound](#what-can-be-bound)                                                                    |

> [!TIP] Run `spec-ledger doctor` to check all of this at once. It checks Python, git, Docker, the image, the
> image of each language your project uses, whether a C++ project has a build file it cannot use, and whether
> a Go project has its `go.mod`; it prints the exact command that fixes each failure, and exits non-zero when
> something blocks the tool (`--json` for scripts). A missing Docker or image blocks; a missing git repository
> only warns. The network is probed only when the image is missing, and only as advice.

> [!NOTE] Your own code runs in a container on a read-only copy of the source roots, with no network.
> spec-ledger never runs it on your host.

## 📦 Install

> [!NOTE] The package is not on PyPI. Install it from a clone of this repository:

```sh
git clone <this repository> spec-ledger
cd spec-ledger
uv sync
uv run spec-ledger --help          # run from the clone
```

To run it from inside another project, install it as a tool, which puts `spec-ledger` on your path (run
`uv tool update-shell` if uv says the folder is not on `PATH`):

```sh
uv tool install --from /path/to/spec-ledger spec-ledger
```

To use it [in your editor](#in-your-editor) too, install it with the language server:

```sh
uv tool install --from /path/to/spec-ledger 'spec-ledger[lsp]'
```

The rest of this guide writes `spec-ledger`. From a clone without installing, write
`uv run --project /path/to/spec-ledger spec-ledger` instead. Every command takes the project folder as its
last argument and defaults to the current folder.

> [!NOTE] The first `check` builds a container image from `python:3.12-slim` and your dependency files, so it
> needs the network once and takes a few seconds longer.

## 🚀 The quick way: `spec-ledger start`

```sh
cd path/to/your/project
spec-ledger start
```

`start` runs `doctor` (a blocking failure stops it and prints the fix), then serves the review page at **Set
up**. The page shows each `doctor` check with its status and fix, a blocking failure at the top, and **Check
again** to rerun it once you have fixed something. With no `spec-ledger.yaml` yet, the page shows the
configuration `init --detect` would propose and the spec files each pattern matches: edit the patterns and
source roots, press **Preview matches** to see the files again, then **Write spec-ledger.yaml**. It checks
your choices exactly as `init --detect` does and writes nothing if any is wrong; an existing file is shown
read-only and never replaced. The view lists the steps (configuration, accept clauses, bind, add examples,
first check, search), reads where you are from your files, and sends you to the Clauses view for each click.
Every step but the configuration can be skipped. **Run the first check** runs `check` as the command does.
Close the page with Ctrl-C and `start` offers the optional live search (the sign-in command, run
interactively, then the usual `search` question; the image is built first) and prints the CI line and the
files to commit. The page's finish section shows the same, plus the agent-instructions line; `.spec-ledger/`
ignores itself, so there is no `.gitignore` entry to add.

> [!IMPORTANT] `start` accepts nothing for you: clauses, bindings, examples and answers are each your click on
> the page. Progress is in `.spec-ledger/start.json`, which holds only skips and the doctor result; delete it
> and the page reads your files again.

> [!TIP] For agents and CI: `spec-ledger start --yes --json` runs `doctor`, writes the detected configuration,
> runs `check` and prints `{"ok": ..., "steps": [{"name", "status"}], "results": {...}}`, plus `doctor_checks`
> with each fix when `doctor` blocks. Like `check`, it exits 1 when a clause failed or a failure is
> outstanding; `ok` means the steps ran and nothing failed, not that every clause is verified (read `results`,
> or run `report`). It never accepts a clause, binds, confirms, adds an example or answers, and no flag makes
> it. Without `--yes`, `--json` refuses to write a configuration.

> [!TIP] 🤖 To have your coding agent do the setup, tell it: _Read
> https://github.com/awalsh128/spec-ledger/blob/main/docs/agent-setup.md and set up spec-ledger in this
> project._ The [agent setup guide](agent-setup.md) runs `start --yes --json` and prepares the rest, then
> hands you the Set up page: accepting, confirming and examples stay your clicks. [llms.txt](../llms.txt)
> indexes these docs for agents.

The sections below are the same steps done by hand.

## 🧩 Add it to an existing project

The example here is a project with a Kiro-style spec at `.kiro/specs/invoice-extractor/requirements.md` and
code under `src/invoices/`. The spec is one of the public fixtures in
[tests/fixtures/specs](../tests/fixtures/specs/README.md), under its MIT licence. The commands are the ones
that were run. For a small Kiro project to run yourself, with a scripted search and an answer, see the
[Kiro demo](../demo/kiro/README.md).

### 1. Write the configuration

Let it look first:

```sh
cd path/to/your/project
spec-ledger init --detect
```

`--detect` looks for spec layouts (Kiro `.kiro/specs/*/requirements.md`, Spec Kit `specs/*/spec.md`, OpenSpec
`openspec/specs/**/spec.md`, a root `SPEC.md`, and as a last resort `docs/**/*.md`) and for Python source
roots (`pyproject.toml` for setuptools, hatch and poetry, then a `src` folder; packages at the top of the
project are not guessed, because `.` would copy your specs and tests, so pass `--source .` if you mean it). It
prints what it found, validates the result, shows the file and the spec files it matches, and asks before
writing. `--yes` skips the question for scripts. `--spec` and `--source` given with `--detect` replace the
detected part. Nothing is written when you answer no, when a file already exists, or when the proposal does
not load. The root `SPEC.md` layout has not been run on a real project. OpenSpec change proposals under
`openspec/changes/` are not included ([Spec Kit and OpenSpec](#-spec-kit-and-openspec)).

Or write it yourself:

```sh
spec-ledger init --spec '.kiro/specs/*/requirements.md' --source src
```

This writes `spec-ledger.yaml` and prints a line to add to your coding agent's instructions: _Read the ledger
file (\*.ledger.yaml) beside each spec. Do not edit a spec, its ledger or its failures file._ `init` does not
edit those instructions; you do. `--spec` and `--source` can each be given more than once. `init` refuses to
replace an existing file.

The file is plain YAML. Edit it by hand for anything `init` does not take:

```yaml
specs: [.kiro/specs/*/requirements.md]
source_roots: [src]
limits: { case_seconds: 5, process_seconds: 60, memory_mb: 512 } # optional
sampler: { agent: claude } # optional
```

| Key                      | Meaning                                                                                                                                                                                                                                                   |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `specs`                  | Required, a non-empty list. Each entry is a Markdown file or a glob pattern relative to the project folder. Matches are sorted, and a file listed twice counts once                                                                                       |
| `source_roots`           | Required, a non-empty list of folders. Their contents are copied into the container, and a binding's `module:function` is looked up under them                                                                                                            |
| `limits.case_seconds`    | Optional, default 5. Time for one call of your function                                                                                                                                                                                                   |
| `limits.process_seconds` | Optional, default 60. Time for one container process                                                                                                                                                                                                      |
| `limits.memory_mb`       | Optional, default 512. Memory for one container process                                                                                                                                                                                                   |
| `cmake.target`           | Optional, as in `cmake: { target: shop }`. The library target a C++ project's calls link against, needed when its CMake build defines more than one. Changing it makes earlier evidence stale                                                             |
| `sampler.agent`          | The agent CLI that `search` samples with. `claude` (Claude Code, the default), `copilot` (GitHub Copilot CLI) or `codex` (OpenAI Codex CLI); the last two are not yet tried with a real account. Leave the whole `sampler` section out to use Claude Code |
| `sampler.model`          | The model that agent uses. Optional for `claude`, which picks one without it. `copilot` and `codex` need one, here or with `--model`                                                                                                                      |

Rules that the loader enforces, each with the error you would see:

- A pattern that matches nothing is an error (`nothing matches ...`), and so is a plain path that is not a
  file (`no such file`). A pattern must be relative.
- A pattern skips `.git`, `.venv`, `node_modules`, `.spec-ledger`, and any file ending `.ledger.yaml`,
  `.failures.yaml` or `spec-ledger.yaml`. A plain path is never skipped.
- Two specs that differ only in their extension, such as `a.md` and `a.txt`, would share one ledger and are an
  error.
- Any key other than `specs`, `source_roots`, `limits`, `cmake` and `sampler` is an error, and a limit must be
  a whole number of at least 1.
- `sampler` takes only `agent` and `model`, so a project cannot choose the image or command your sign-in goes
  to.

Spec Kit and OpenSpec layouts use the same config; [Spec Kit and OpenSpec](#-spec-kit-and-openspec) shows a
run of each. A pattern like `specs/*/*.md` would also pick up Spec Kit's `plan.md` and `tasks.md`, so name the
file.

`init` checks the `--spec` patterns before it writes anything (it does not check that the `--source` folders
exist), so a pattern that matches nothing prints the error, exits 1 and leaves no file; run it again with the
corrected pattern.

### 2. Read the spec

```sh
spec-ledger read .kiro/specs/invoice-extractor/requirements.md
```

`read` takes files, not patterns, and changes nothing. It prints one proposed clause for each list item and
each paragraph outside a list, with its line, heading path and an anchor to paste into a ledger, then lists
the blocks it skipped. On the invoice spec: 64 proposed clauses and 24 skipped blocks (headings; the design
also skips code blocks, tables, quotes and front matter).

Things to know about how it reads existing Markdown
([design: reading a spec](design.md#reading-a-spec-into-clauses)):

- **Nested headings** become the clause's heading path, for example
  `Requirements Document > Requirements > Requirement 2 > Acceptance Criteria`. The path is part of the
  anchor.
- **Nested list items** show their parent items, and a lead-in paragraph ending in a colon, as `under:`
  context. The anchor hash covers that context, so editing a lead-in line changes the anchors of the items
  under it.
- **The anchor names only the file's base name** (`file: requirements.md`). The ledger sits beside its spec,
  so specs in different folders can share a name, such as `spec.md`.
- **One block is one clause.** A sentence that holds two rules, a rule spread over several blocks and a rule
  inside a table are not split for you. Edit the proposal when you accept it.
- The tool never writes to the Markdown file.

### 3. Create the ledger

Each spec has a ledger beside it: `requirements.md` has `requirements.ledger.yaml`. It holds the four record
types you write: clauses, examples, invariants and decisions. Until it exists, `check` and `report` each print
a line saying `no ledger beside it yet` for that spec.

There are two ways to get clauses in. Use the page, or write the file.

**On the page.** `spec-ledger review` prints a URL with a one-time token; open it, go to **Clauses**, edit the
proposal if needed and press **Accept**. The page creates the ledger and appends the clause with the next id.
**Discard** drops a block you do not want (it is remembered in the state folder), and **Discard all N
proposed** drops every block listed under a spec at once; accept the clauses you want first. Stop the page
with Ctrl-C.

> [!WARNING] The page rewrites the ledger file, so commit or stash your own edits first.

**By hand.** Copy the anchor line from `read`. A ledger with two bound clauses, an example for each, and an
invariant:

```yaml
version: 1
clauses:
  - id: c1
    text:
      WHEN a file contains the text "invoice", "receipt", "tax invoice", or "bill" (case-insensitive), THE
      Invoice Detector SHALL flag it as an invoice
    anchor:
      {
        file: requirements.md,
        headings:
          [
            Requirements Document - Invoice Extraction System,
            Requirements,
            Requirement 1,
            Acceptance Criteria,
          ],
        hash: 33a470ae...,
      }
    binding:
      call: invoices.extract:is_invoice
      inputs: { text: { type: str } }
      outputs: { flagged: { type: bool } }
  - id: c2
    text:
      WHEN a vendor name is extracted, THE Invoice Extractor SHALL trim whitespace and normalize to title case
    anchor: { file: requirements.md, headings: [...], hash: 6814aaa2... }
    binding:
      call: invoices.extract:clean_vendor
      inputs: { name: { type: str } }
      outputs: { vendor: { type: str } }
examples:
  - { id: e1, clause: c1, given: { text: "Tax Invoice #42" }, expect: { flagged: true }, source: human }
  - { id: e3, clause: c2, given: { name: "  acme corp " }, expect: { vendor: "Acme Corp" }, source: human }
invariants:
  - { id: i1, clause: c2, text: "len(vendor) <= 2 * len(name)" }
```

Rules for the file, from the loader and [design: record formats](design.md#record-formats):

- The ledger starts with `version: 1`. A key the loader does not know is an error, so a misspelling cannot
  silently drop what you meant.
- Every value is read as text and converted by the declared type, so `200.00` stays a decimal. Write strings
  that look like other things in quotes.
- `source` on an example is `human`, `generated` or `decision:<id>`. A `generated` example counts for nothing
  until you change it to `human`.
- `expect` lists the output fields to match, or names an error: `expect: { raises: InvalidCoupon }`, where the
  binding lists `errors: [InvalidCoupon]`. Fields left out are not checked, and `check --strict` counts them.
- An invariant is a boolean expression over input and output names, with arithmetic, comparisons,
  `and`/`or`/`not`, and `abs`, `min`, `max`, `len`. It is parsed, never passed to `eval`. If an output shares
  an input's name, write the output as `out_<name>`.
- Ids are unique per ledger and are never reused. Two examples with the same `given` and different `expect`
  are a record error.
- Invariants have no editor: you write them in this file. Examples you can write here or
  [add on the page](#add-an-example-on-the-page), which cannot change one once it is written.

### 4. Bind a clause to an existing function

A binding says which function a clause is about, how `given` maps to its arguments, and how its result maps to
`expect`.

```sh
spec-ledger bind invoices.extract:is_invoice
```

```yaml
binding:
  call: invoices.extract:is_invoice
  inputs: # add the domain: min, max, values
    text: { type: str }
  outputs:
    result: { type: bool } # name each output field
  errors: []
```

`bind` reads the signature and type hints without running your code, and writes nothing: paste the draft under
the clause and complete it. It looks for `module.path` under each source root, as `module/path.py` or
`module/path/__init__.py`. `no module ... under the source roots` and `no function ...` exit 1. A parameter
with no hint, or a type outside the table below, is drafted as `{ type: TODO }`; replace it.

On the review page you can skip the pasting. A clause with no binding shows, in the Clauses view, up to five
functions whose names or docstrings share words with the clause (found by reading the source as text, nothing
is run). Each opens as a form drafted from the signature, with the type, range, values and places of every
input, the name and type of every output, and the errors raised, all editable. **Save binding (unconfirmed)**
writes it into the ledger, for a function in any of the six languages; it is replaceable until you press
**Confirm binding**, and a confirmed binding is never replaced from the page. Saving never confirms anything,
and a type left as `TODO` is refused.

You complete three things the hints do not give: the **input domain** (`min`, `max`, `values`), which stops
probes using inputs the spec never meant; a **name for each output field** (the draft says `result`); and the
**errors** your function may raise on purpose, matched by exception class name.

How a call works: the function is called with the inputs as keyword arguments. It returns a mapping or
dataclass holding the output fields, or a single value when the binding declares one output (a binding naming
one output `flagged`, for a function returning a plain `bool`, ran correctly).

| Type        | Written as                                | Python value                                      |
| ----------- | ----------------------------------------- | ------------------------------------------------- |
| Boolean     | `{ type: bool }`                          | `bool`                                            |
| Integer     | `{ type: int, min: 0, max: 1000 }`        | `int`                                             |
| Decimal     | `{ type: decimal, places: 2 }`            | `Decimal`                                         |
| Float       | `{ type: float }`                         | `float` (finite only)                             |
| String      | `{ type: str }`                           | `str`                                             |
| Enumeration | `{ type: enum, values: [a, b] }`          | `str`                                             |
| Date        | `{ type: date }`                          | `datetime.date`, written `YYYY-MM-DD`             |
| Date-time   | `{ type: datetime }`                      | timezone-aware `datetime`, with an offset         |
| List        | `{ type: list, items: <type> }`           | `list`                                            |
| Record      | `{ type: record, fields: { x: <type> } }` | `dict`                                            |
| Optional    | `{ type: optional, of: <type> }`          | the value, or `None` for `null` or an empty value |

Several clauses can share one binding: one holds it, the others write `binding: c1` (the id of the clause that
holds it).

### 5. Confirm the binding

A binding is not run until it is confirmed as written. Until then `check` says
`the binding is not confirmed as written` and the clause reads `unchecked`. Confirm it either way; both write
the same `confirmed:` line under the binding:

- **On the page:** `spec-ledger review`, then **Clauses**, then **Confirm binding** under the clause. The page
  shows the binding it is about to confirm.
- **From the terminal:** `spec-ledger binding-hash path/to/requirements.ledger.yaml` prints
  `c1: confirmed: <hash>`. Paste the hash as `confirmed: <hash>` inside the binding. Any later edit to the
  binding changes the hash and needs confirming again.

> [!CAUTION] [Design](design.md#cli-and-review-page) calls the page a speed bump rather than a guarantee: a
> `confirmed` hash is just text in a file, and nothing proves who wrote it. Review the ledger in your diff.

### Add an example on the page

A clause with a binding shows **Add an example** in the Clauses view. The boxes come from the binding: one per
input, one per output, and a box for an expected error when the binding lists some. Every box starts empty,
and the page never fills one from what your code returns. Type what goes in and what you expect to come out,
then **Write the example, then run it**. The example is written to the ledger exactly as typed
(`source: human`) before your code runs, and the page then says `pass` or `fail` for it. Each drawn form can
be submitted once, so a reload or a double click does not write the example twice. Values outside the
binding's types or ranges, blank or missing outputs, and an error the binding does not list are refused and
nothing is written. If the binding is not confirmed yet, or Docker is not running, the example is saved and
the page says it was not run.

> [!WARNING] A wrong expectation stays wrong in the ledger: you fix it by editing the file.

> [!NOTE] That `pass` is not a status: `report` and the Ledger view still give the clause's status, with its
> evidence and code hash.

### 6. Check, and commit

```sh
spec-ledger check     # needs Docker
spec-ledger report
```

On the invoice project, `c1` and `c2` were bound and confirmed, and `c3` was accepted on the page with no
binding:

```
.kiro/specs/invoice-extractor/requirements.md c1: pass  2 of 2 examples
.kiro/specs/invoice-extractor/requirements.md c2: pass  1 of 1 examples
    invariants: fail  i1: the invariant is false on {'name': 'c_ß'}
.kiro/specs/invoice-extractor/requirements.md c3: not checked  no binding
```

In this run the first invariant, `len(vendor) <= len(name)`, was wrong, not the code: `'ß'.title()` is `'Ss'`,
which is longer. That is the kind of thing to expect from a first run on existing code: either the code or
your reading of the spec is off. The failure was recorded (see [failures](#the-failures-file)); after the
invariant was changed to `len(vendor) <= 2 * len(name)`, the next `check` passed and the clause read
`property-checked`.

**What to commit.**

| File                                       | Written by                                                                      | Commit it?                                                                     |
| ------------------------------------------ | ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `spec-ledger.yaml`                         | `init`, `start`, the Set up page, you                                           | Yes                                                                            |
| `<spec>.ledger.yaml`, beside each spec     | You, and the page when you accept, confirm or answer                            | Yes                                                                            |
| `<spec>.failures.yaml`, beside each ledger | `check`, `report --fresh`, the page                                             | Yes. It is machine-written; do not edit it                                     |
| `.spec-ledger/`                            | The tool: evidence, open questions, search records, discarded blocks, event log | No. It writes its own `.gitignore` (`*`) inside, so you need no entry in yours |

> [!CAUTION] Deleting `.spec-ledger/` loses open questions and the event log, and a new search may not find
> the same ones ([design](design.md#record-formats)). Failures survive it, because they are in the committed
> file.

`report` marks each clause `[records not committed]` while a ledger, failures file or config differs from the
last commit. That is its git check, and it is why you commit these files.

### What can be bound

- 🌐 **Six languages, each with its own limits.** `init --detect` proposes each language's source folder, and
  `doctor` checks each language's image.
  - **Python:** the default. A binding can name a function (`pricing:discount`), a method
    (`pricing:Discount.apply`) or an async one, named the same way and awaited with `asyncio`.
    - A static or class method takes its own inputs. An instance method also takes its constructor's inputs,
      listed first under the constructor's own names, and each case gets a new object. An input with a default
      can be left out of the binding.
    - An error the constructor raises counts as the result, like one the method raises.
    - Only the returned value is judged. A method that changes its object and returns nothing needs a wrapper.
    - Not called, with the reason given: a property, a method of a nested class, a constructor that takes
      `*args` or `**kwargs`, an instance method or constructor with positional-only parameters, and a method
      that shares an input name with its constructor.
    - `bind` drafts a constructor only from the class's own `__init__` or its `@dataclass` fields. For a
      constructor that is inherited or made by another decorator, write the binding by hand.
    - Async code written for Trio, and async generators, need a wrapper.
  - **TypeScript:** runs on a Node 22 image, and the code must be erasable syntax only: no `enum`, `namespace`
    or parameter properties.
  - **Java and Kotlin:** the project needs its Gradle wrapper (`gradlew`). The build runs only through it, so
    without it the build step fails. A list is a `List` with an item type, such as `List<String>`. A record is
    a Java `record` or a Kotlin `data class` whose fields have the names the binding gives them. A `Map`
    parameter is not taken: a function with one is reported with a reason. The receiver of a Kotlin extension
    function is its first input, named `$this$<function>` (`$this$shout` for `fun String.shout()`); examples
    can use it, but invariants cannot refer to it yet.
  - **C++:** a project with a `CMakeLists.txt` in its top folder is built by CMake 3.31, at its own C++
    standard. The calls link against its library target; when it has several, name one in `spec-ledger.yaml`
    as `cmake: { target: shop }`. Libraries declared with FetchContent are downloaded once, when the image is
    built, and compiled on every check. vcpkg, Conan, system packages and downloads during the build
    (ExternalProject) are not supported yet. Only the source roots, `CMakeLists.txt`, `*.cmake` and `*.in`
    files reach the container, so list every folder the library compiles, and a CMake file that reads any
    other file while it configures fails. A project without CMake is compiled directly with g++, with no
    third-party libraries. A source root with its own Makefile, `meson.build` or `CMakeLists.txt` and no
    `CMakeLists.txt` in the top folder is refused, and `doctor` names the file. It takes int, bool, str and
    decimal, but not float, date or datetime yet, and no enum, optional, list or record: a function with one
    of those is reported with a reason. A function must be declared once: overloads are refused. A binding
    names it by its header path and its qualified name, such as `lib/price:shop::discount`.
  - **Go:** the project needs a `go.mod` at its top, for Go 1.27 or older. A binding names the package by its
    folder, such as `internal/rates:Doubled`, and `.` is the package at the top of the source root.
    - **Functions:** exported top-level functions. A method, a generic function, a function in `package main`
      or one under a nested `internal` folder is reported with a reason. A function returns one value, with or
      without an `error`; return several outputs as a struct.
    - **Errors:** list an error variable (`ErrExpired`) or an error type (`LimitError`) under `errors`, and a
      returned error that is or wraps it has that name. A panic is always an error for its example.
    - **Types:** a decimal is a `big.Rat`, or a type that reads and writes itself as text, such as
      `decimal.Decimal` from shopspring/decimal. A date and a datetime are both a `time.Time`. An optional is
      a pointer, a list is a slice, an enum is a string type, and a record is a struct whose `json` tags, or
      else field names, are the binding's. A map, a `float32`, a fixed-size array or a number enum is reported
      with a reason.
    - **Modules:** downloaded once when the image is built, or taken from `vendor/`. A private module has to
      be vendored. cgo and `go.work` are not supported.
    - **Source root:** `init --detect` proposes `.`, so every file in the project counts as code: editing any
      of them, the spec included, makes the results stale until the next `check`. List the folders with Go
      code instead to avoid that.
- 📥 **Importable code only** (Q-10), called with the value types above. Code that needs an object the binding
  cannot build, stored state, the clock, a file or a service needs a wrapper function in your repository that
  takes all of that as plain inputs, or its clauses stay `unchecked`. A rule about "now" needs the time as an
  input. The container has no network and no host files.
- 📁 **Only the source roots are copied** into the container. Code outside them is not there.
- 📦 **Dependencies** come from `uv.lock` if there is one (PyPI packages only; a git, URL or private-index
  package is refused), otherwise from `requirements*.txt` and `pyproject.toml` `dependencies`. `poetry.lock`
  and `Pipfile.lock` are not read, and `check` says so. This was confirmed with a function that imports
  `python-dateutil` declared in `pyproject.toml`: the image installed it and the example passed. The image is
  built with network access once; your code then runs without it.
- Python versions other than 3.12 are not covered ([design, open points](design.md#other-points)).

## 📚 Spec Kit and OpenSpec

Spec Kit and OpenSpec projects go through the same six steps. This section shows what differs. Each loop was
run once, on one real spec per framework, copied from the public fixtures in
[tests/fixtures/specs](../tests/fixtures/specs/README.md) (MIT) to the path its project keeps it at, with a
small function written for the run. The commands are the ones that were run. Two small projects of our own,
the [Spec Kit demo](../demo/spec-kit/README.md) and the [OpenSpec demo](../demo/openspec/README.md), run the
loop through a scripted search and an answer, and CI runs them.

### How their files are read

The reader keeps its generic rules and adds a few that fire only on markers these tools write, so a Kiro or
plain-Markdown file reads as before ([design: reading a spec](design.md#reading-a-spec-into-clauses)).

#### Spec Kit (`specs/<feature>/spec.md`)

- Each functional requirement (`**FR-001**: System MUST …`), success criterion (`**SC-001**`), edge case, key
  entity, assumption and Given/When/Then acceptance scenario is one clause. Edge cases written as questions
  are proposed too; discard or edit them when you accept.
- The header block (`**Feature Branch**`, `**Created**`, `**Status**`, `**Input**`) is skipped as `metadata`,
  `**Why this priority**` and `**Independent Test**` as `story note`, and the `**Acceptance Scenarios**:`
  label as `label`. The label still shows as `under:` context of each scenario.
- A line left unfilled from Spec Kit's template, such as
  `[Add more user stories as needed, each with an assigned priority]`, is skipped as `template line`. Template
  HTML comments were already skipped as HTML blocks.
- A clause holding `[NEEDS CLARIFICATION: …]` is shown with `needs clarification: …` by `read` and on the
  review page. It changes no status: accept the clause once the spec says what it means.
- Each `Q: … → A: …` line of the `## Clarifications` log is one clause, carrying its question. Spec Kit's
  `clarify` also writes the answer into the requirements, so expect some overlap; discard what you do not
  want.

#### OpenSpec (`openspec/specs/<capability>/spec.md`, nested capabilities included)

- Each `### Requirement:` statement is one clause, and so is the `## Purpose` paragraph.
- Each `#### Scenario:` is one clause: its GIVEN/WHEN/THEN/AND bullets together, with the requirement
  statement as `under:` context. Editing the statement changes the scenario's anchor; rewrapping it does not.
  A scenario list with a bullet that is not a step is read one clause per bullet.
- Change proposals under `openspec/changes/*/specs/` are not read. They describe behaviour not yet accepted,
  and archiving merges them into `openspec/specs/`; reading both would propose every modified requirement
  twice and every removed one as a rule. To read one anyway, add its path to `specs` yourself.

Clause counts on every fixture:

| Framework | Fixture                                                                       | Proposed clauses | Skipped blocks |
| --------- | ----------------------------------------------------------------------------- | ---------------- | -------------- |
| Spec Kit  | md-fetch `specs/006-thenewstack-provider/spec.md` (run end to end)            | 40               | 24             |
| Spec Kit  | mdify `specs/002-cleanup-containers/spec.md`                                  | 36               | 28             |
| Spec Kit  | LoopStructural `specs/006-loop-link/spec.md` (one clause needs clarification) | 123              | 39             |
| OpenSpec  | newsworker `openspec/specs/cli/spec.md` (run end to end)                      | 22               | 24             |
| OpenSpec  | undatum `openspec/specs/sdk/spec.md`                                          | 36               | 38             |
| Kiro      | smart-downloads-organizer, invoice extractor (the walk-through above)         | 64               | 24             |
| Kiro      | kiroween-skeleton-crew, parking permits                                       | 45               | 13             |
| Markdown  | Sanctioned `docs/SPEC.md`                                                     | 78               | 42             |
| Markdown  | board-games, Splendor actions                                                 | 60               | 11             |

### A Spec Kit project

The spec is md-fetch's `specs/006-thenewstack-provider/spec.md`, and the code a function for its FR-008, _The
system MUST collapse runs of three or more consecutive blank lines to a single blank line_, in
`src/mdfetch/markdown.py`:

```python
def collapse_blank_lines(text: str) -> str:
    return re.sub(r"\n(?:[ \t]*\n){3,}", "\n\n", text)
```

```sh
spec-ledger init --detect --yes
```

```
specs: specs/*/spec.md (Spec Kit)
source roots: src (the folder exists)
...
These match 1 spec file(s): specs/006-thenewstack-provider/spec.md
```

```sh
spec-ledger read specs/006-thenewstack-provider/spec.md
```

```
specs/006-thenewstack-provider/spec.md: 40 proposed clauses, 24 skipped blocks
...
skipped line 3: metadata
skipped line 17: story note
skipped line 21: label
```

On the review page, FR-008 was accepted as `c1` and SC-004 (_no consecutive blank-line runs of three or more
lines_) as `c2`. `c1` got a binding from `spec-ledger bind mdfetch.markdown:collapse_blank_lines`, with the
output named `markdown`, two examples and an invariant, and was confirmed on the page:

```yaml
examples:
  - {
      id: e1,
      clause: c1,
      given: { text: "# Title\n\n\n\n\nBody" },
      expect: { markdown: "# Title\n\nBody" },
      source: human,
    }
  - { id: e2, clause: c1, given: { text: "a\n\nb" }, expect: { markdown: "a\n\nb" }, source: human }
invariants:
  - { id: i1, clause: c1, text: "len(markdown) <= len(text)" }
```

```sh
spec-ledger check
spec-ledger report
```

```
specs/006-thenewstack-provider/spec.md c1: pass  2 of 2 examples
    invariants: pass  i1: 200 cases, 0 refused
specs/006-thenewstack-provider/spec.md c2: not checked  no binding
```

After the records were committed, `report` read `c1: property-checked` and
`c2: unchecked: not checked: no binding`. In our reading of the three Spec Kit fixtures, most success criteria
are like SC-004, or are timings and percentages: no single function call checks them, so expect them to stay
unchecked.

### An OpenSpec project

The spec is newsworker's `openspec/specs/cli/spec.md`, and the code a function for its _Item Count Limiting_
requirement in `src/newsworker/limits.py`:

```python
def limit_items(items: list[str], limit: int) -> list[str]:
    return items[:limit]
```

```sh
spec-ledger init --detect --yes
spec-ledger read openspec/specs/cli/spec.md
```

```
specs: openspec/specs/**/spec.md (OpenSpec)
...
openspec/specs/cli/spec.md: 22 proposed clauses, 24 skipped blocks
...
line 11  cli Specification > Requirements > Requirement: Item Count Limiting > Scenario: Limiting emitted items
    under: The `extract` command SHALL support a `--limit`/`-n` option that caps the number of emitted items after extraction and filtering.
    **WHEN** a user runs `extract <url> --limit 5` on a page yielding more than five items
    **THEN** exactly the first five items are rendered in the chosen output format
```

The requirement was accepted on the page as `c1` and its scenario as `c2`, which shares `c1`'s binding
(`binding: c1`). `bind` drafts a `list[str]` parameter as `{ type: TODO }`, so the types were written by hand:

```yaml
binding:
  call: newsworker.limits:limit_items
  inputs:
    items: { type: list, items: { type: str } }
    limit: { type: int, min: 1, max: 50 }
  outputs:
    emitted: { type: list, items: { type: str } }
...
examples:
  - {
      id: e1,
      clause: c2,
      given: { items: [a, b, c, d, e, f, g], limit: 5 },
      expect: { emitted: [a, b, c, d, e] },
      source: human,
    }
  - { id: e2, clause: c1, given: { items: [a, b], limit: 5 }, expect: { emitted: [a, b] }, source: human }
invariants:
  - { id: i1, clause: c1, text: "len(emitted) == min(len(items), limit)" }
```

After confirming the binding on the page:

```
openspec/specs/cli/spec.md c1: pass  1 of 1 examples
    invariants: pass  i1: 200 cases, 0 refused
openspec/specs/cli/spec.md c2: pass  1 of 1 examples
```

and, once committed, `report` read `c1: property-checked` and `c2: example-verified`. A scenario maps to an
example naturally: its WHEN is the `given` and its THEN the `expect`.

## 🔁 The daily loop

```sh
spec-ledger check        # run the examples and invariants, update the failures files
spec-ledger report       # the trust status of every clause
spec-ledger review       # answer questions, confirm changes
spec-ledger search       # find where candidate implementations disagree
```

| Command                                                          | Does                                                                                                                                                                                                                                                                                                                                    | Docker                                      |
| ---------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------- |
| `start [--yes] [--json] [--port N]`                              | Guided setup, as [above](#-the-quick-way-spec-ledger-start)                                                                                                                                                                                                                                                                             | For the first check                         |
| `doctor [--json]`                                                | Checks that this machine can run spec-ledger, and prints the fix for each failure                                                                                                                                                                                                                                                       | Checks that it runs                         |
| `check [--strict]`                                               | Runs accepted examples and invariants against your code, stores evidence, updates failures files. Prints this run's results, not statuses                                                                                                                                                                                               | Yes                                         |
| `report [--fresh] [--json]`                                      | Prints one status line per clause, plus removed clauses awaiting confirmation and errors. `--fresh` runs the checks first and counts only that run. `--json` prints one object instead: the code hash, the count of clauses by status, and for each clause its spec, id, line in the spec, status and reason; the exit code is the same | To show a pass as current                   |
| `search [--candidates N] [--yes] [--agent NAME] [--model MODEL]` | Samples candidate implementations and shows where they disagree. Asks before starting; `--yes` skips the question. Default 8 candidates for each bound function. `--agent` and `--model` win over `sampler` in the configuration                                                                                                        | Yes, plus an agent CLI in a container       |
| `sign-in [--agent NAME]`                                         | Builds the search agent's image and prints the sign-in command for you to run. It does not run it                                                                                                                                                                                                                                       | Yes                                         |
| `review [--port N]`                                              | Serves the page on this machine: Set up, Ledger, Clauses, Questions                                                                                                                                                                                                                                                                     | For a current Ledger and the Questions view |
| `lsp`                                                            | Serves the language server over stdin and stdout for an editor; see [In your editor](#in-your-editor)                                                                                                                                                                                                                                   | Asks it only, as `report` does              |
| `read`, `bind`, `init`, `binding-hash`                           | As above                                                                                                                                                                                                                                                                                                                                | No                                          |

`report` without `--fresh` trusts stored evidence. If code, records or dependencies changed since the last
`check`, it says so: `unchecked: out of date, changed: code; was pass at <hash>`. Run `check` or
`report --fresh`.

### In your editor

`spec-ledger lsp` shows what `report` knows inside an editor that speaks the Language Server Protocol. Install
it with the `lsp` extra: `uv tool install --from . 'spec-ledger[lsp]'`. For each open spec it gives:

- a status line above each clause, naming its status and the code hash, which opens the clause on the review
  page;
- failing, changed and orphaned clauses, and errors, as problems; open questions on hover;
- while you type, a warning on a clause whose text you changed: `this edit will need re-accepting`.

It only reads. It never runs a check, builds an image, or writes a spec, ledger, failures file or state file;
accepting and answering stay on the review page.

For VS Code and editors built on it (Cursor, Windsurf, Kiro), the client is in
[`editors/vscode`](../editors/vscode). It is not published yet: build it with
`npm ci && npm run bundle && npm run package` there and install the `.vsix` with **Extensions: Install from
VSIX...**.

Other editors use a plugin or a config file, kept in the repository so these docs cannot drift from what is
tested:

| Editor                                               | Files                                       | Tested in CI                                                 |
| ---------------------------------------------------- | ------------------------------------------- | ------------------------------------------------------------ |
| JetBrains IDEs 2024.2 or later (plugin, with LSP4IJ) | [`editors/jetbrains`](../editors/jetbrains) | Build, unit tests and the plugin verifier; behaviour by hand |
| Zed (extension)                                      | [`editors/zed`](../editors/zed)             | Build and unit tests; behaviour by hand                      |
| Neovim 0.11 or later                                 | [`editors/neovim`](../editors/neovim)       | Yes, headless, lowest supported and latest release           |
| Emacs 29 or later (eglot)                            | [`editors/emacs`](../editors/emacs)         | Yes, batch mode                                              |
| Helix                                                | [`editors/helix`](../editors/helix)         | No; check with `hx --health markdown`                        |
| Sublime Text (LSP package)                           | [`editors/sublime`](../editors/sublime)     | No; check with **LSP: Troubleshoot Server**                  |

Each folder's README says how to load the file and which features that editor shows.

CI also builds a self-contained binary of spec-ledger for Linux and macOS on every change, kept as a workflow
artifact; there is no release yet. [`packaging/`](../packaging) says how to build one and point an editor at
it.

### 🔍 Search, questions and answers

> [!IMPORTANT] `search` is the part that needs an agent CLI, Claude Code by default. It tells you how many
> sessions it will start (3 clauses with confirmed bindings × 8 candidates = up to 24 in the invoice project),
> which "may count against your usage", and asks `Start them? [y/N]`.

Only clauses whose binding is confirmed are searched; with none, it prints
`Nothing to search: no clause has a confirmed binding.` and exits 1. It compares the candidates on probe
inputs and reports where they differ, and the clause reads `ambiguous` until you answer.

Open the page's **Questions** view. Each question shows the input, each reading with how many candidates gave
it, and these buttons:

| Button                         | Writes                                                         | Counts toward `human-confirmed`                  |
| ------------------------------ | -------------------------------------------------------------- | ------------------------------------------------ |
| Pick readingN                  | A `picked` decision and an example with that reading's outputs | Yes                                              |
| The spec already says readingN | An `in_spec` decision and an example                           | Yes                                              |
| A third behavior               | A `picked` decision and an example with the outputs you type   | Yes                                              |
| Either is fine                 | An `either` decision; no example                               | No. It stops the same question being asked again |
| Not a real question            | A `not_real` decision; no example                              | No. Same                                         |
| Skip                           | Nothing                                                        |                                                  |

The page does not show which reading your repository code follows, so the code does not steer your answer. A
dismissed question can be asked again from the list of dismissed ones (**Ask again**). Answers are written to
the ledger: review them in your diff and commit them. The command line cannot answer a question.

The [demo](../demo/README.md) shows a full answer with a scripted sampler instead of Claude. After the answer,
`check` and `report` show the new example checked and the search as run before the records changed.

### When the spec or the code changes

On every read, the tool recomputes each clause's anchor against the spec
([design](design.md#reading-a-spec-into-clauses)):

| What happened                                                                   | Status                       |
| ------------------------------------------------------------------------------- | ---------------------------- |
| Same text under the same headings                                               | Evidence kept                |
| Same text under different headings                                              | `source changed`             |
| One clause's text edited, and it is the only unmatched block under its headings | `source changed`             |
| Its text is gone, or other unmatched blocks share its headings                  | `orphaned`                   |
| New block with no clause                                                        | Proposed on the Clauses page |

A `source changed` clause's evidence and decisions stop counting. Open **Clauses**: the page shows the old and
new text and a **Confirm new text** button. Decisions made against the old text each have a checkbox ("still
holds"); an unticked one stops counting and is marked `stale: true`. Confirming rewrites the clause's `text`
and anchor, and earlier passes become out of date, so run `check`.

When a sentence is edited in place, the clause reads `orphaned`, not `source changed`, if other unmatched
blocks share its headings. A block you discarded still counts as unmatched here (the matching reads the whole
spec, not the proposals list), so discarding does not help; accepting the sibling blocks does, so an edit then
reads as a change. The design lists "whether discarded blocks count as unmatched" as undecided
([open points](design.md#open-until-the-build-needs-them)). An `orphaned` clause has no way back to its new
text in Phase 1: confirm its removal, and the new block is proposed again.

A code change makes passes out of date (`changed: code`). The code hash covers the source roots and the
dependency files. It does not cover files outside them.

### The failures file

A failure stays until it is cleared, even after you change the code, because a quiet edit should not hide it.
`check` writes `<spec>.failures.yaml` with the clause, the checks that failed, the seeds and cases to replay,
and the hashes it was recorded under. A name leaves the list when that check later passes (a property failure
also needs every stored case to pass again); a flaky one needs twenty passes in a row
([design: trust status](design.md#trust-status)). The invoice example above shows the whole cycle: failed,
edited, passed, and the file back to `failures: []`.

> [!IMPORTANT] Deleting a failing check does not clear it. The clause stays `failing` until you confirm on the
> page's **Ledger** view that it was meant to go. The same applies to a removed or orphaned clause with a
> recorded failure, and to a binding changed while a failure is recorded. `report` lists these and exits 1
> until you confirm.

### Renaming or moving a spec

A spec's ledger and failures file are found by the spec's path: `docs/a.md` reads `docs/a.ledger.yaml` and
`docs/a.failures.yaml`. Move all three together, and change the spec's entry in `spec-ledger.yaml` if it names
the file rather than a pattern:

```sh
git mv docs/a.md docs/b.md
git mv docs/a.ledger.yaml docs/b.ledger.yaml
git mv docs/a.failures.yaml docs/b.failures.yaml   # when there is one
```

If you move only the spec, `report` and `check` say so and exit 1, and the review page and the editor show the
same error. Each ledger or failures file that belongs to no configured spec is an error. When its clauses are
found in a spec that has no ledger of its own, the error names that spec and the `git mv` to run. A
configuration entry naming the old file fails to load, and the error names the new file. A failures file left
behind is never cleared by the move: the page refuses to confirm its failures away and names where the file
goes. The `file` in each clause's anchor keeps the old name; nothing reads it.

> [!IMPORTANT] Removing a spec from the configuration now also needs its ledger and failures file deleted. A
> ledger or failures file that belongs to no configured spec is an error, and `report` and `check` exit 1
> until it is moved or deleted. Remove the entry first, confirm any failure still listed on the page's
> **Ledger** view, then delete both files.

### Resolving a ledger or failures-file conflict

Two branches that accept clauses, confirm bindings, add examples or answer questions in the same ledger
usually conflict, because each appends to the end of the same lists. Resolve it by hand:

1. Keep both sides' records. Delete the conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`). A ledger or
   failures file with a marker left in is refused with the line number.
2. Run `spec-ledger report`. Each branch picks the next free id, so both may have added `e2` or `d3`; the
   report shows `e2: id used 2 times`. Renumber one, and change every reference to it: an example's
   `source: decision:d3` names a decision.
3. If both sides changed one clause's binding, keep the one you mean and confirm it again on the page:
   `confirmed` matches only the binding it was made for. Until then the clause reads
   `unchecked: not checked: binding changed since it was confirmed`. A plain `report` still exits 0 for it;
   `check --strict` fails.
4. In a failures file, keep every entry from both sides. Never delete an entry to resolve a conflict: that
   clears a failure. Two entries for the same clause and kind are refused; merge them into one by taking the
   union of `failed`, `deleted` and `flaky`, every `replay` sequence, and the earlier `binding_hash`.
5. Run `spec-ledger check`, then `report`, before you commit the merge.

## 🚦 Statuses and exit codes

The headline is the first row that applies ([design: trust status](design.md#trust-status)). Every status
names its evidence tier and the code hash it was checked against, or says `not checked`.

| Status             | Means                                                                                                                                               | Evidence shown                           |
| ------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------- |
| `source changed`   | The spec no longer matches the clause's anchor                                                                                                      | none                                     |
| `failing`          | A check failed, was flaky or errored and is not cleared; or a record error                                                                          | the failing kind                         |
| `ambiguous`        | An open question the records have not settled. The line says what the checks found beneath it                                                       | current tiers                            |
| `property-checked` | Every invariant passed on at least 100 cases (or every input of a small domain) and every example passes                                            | `property`, with case and example counts |
| `example-verified` | At least one example, and all pass                                                                                                                  | `examples`, n of n                       |
| `human-confirmed`  | A `picked` or `in_spec` decision counts, its example exists, and no evidence is recorded                                                            | none                                     |
| `unchecked`        | None of the above, with the reason: no binding, binding not confirmed, function not found, unsupported type, no Docker, out of date, checks not run | none                                     |

A clause whose text is gone from the spec shows `orphaned` instead. It sits outside this order and is never
verified.

The two verified rows say where the records came from and that authorship is not established, and what the
checks cannot detect (behaviour outside them, or anything depending on the clock). Only the deterministic
oracle can produce them; the model never marks a clause verified.

**Exit codes**, from `cli.py` and checked by running:

| Command                                          | Exits 1 when                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `check`                                          | A check failed, was flaky or errored; a failure is recorded and not cleared; a record or config error; a ledger or failures file belongs to no configured spec; a clause has a confirmed binding and an example or invariant to run, and the Docker daemon cannot be reached, or for `check` the image cannot be built (`cannot run checks: ...`)                                             |
| `check --strict`                                 | Any of the above, or there is no clause to check, or any bound clause or output field was not checked and passed. A clause with no binding counts                                                                                                                                                                                                                                             |
| `report`                                         | A clause is `failing`; a removed or orphaned clause's failure awaits confirmation; a spec cannot be read; a record error; a config error; a ledger or failures file belongs to no configured spec; a clause has a confirmed binding and an example or invariant to run, and the Docker daemon cannot be reached, or for `report --fresh` the image cannot be built (`cannot run checks: ...`) |
| `search`                                         | Nothing is searchable; you answered no; it could not start; or any search did not complete                                                                                                                                                                                                                                                                                                    |
| `read`, `init`, `bind`, `binding-hash`, `review` | The input cannot be read or the command failed                                                                                                                                                                                                                                                                                                                                                |

> [!NOTE] `report` exited 0 for `unchecked` and for `orphaned` with no failure (both seen). By the design it
> also exits 0 for `ambiguous` and for `source changed` with no failure
> ([design](design.md#cli-and-review-page): treating other statuses as failures "belongs to later work").

## 🤖 Using it in CI

The repository ships a GitHub Action in [action/](../action/action.yml). It sets up uv, installs spec-ledger,
runs `spec-ledger check` and then `spec-ledger report --fresh --json` (so evidence committed to a branch
cannot count as a pass), and:

- puts each step in its own log group;
- adds an error annotation on the spec line of each `failing` clause, and a warning on each `source changed`
  clause;
- writes a job summary: the code hash the statuses were checked against, the count of clauses by status, and
  every clause that is not verified;
- reports the annotations as a check run as well when there are more than 10, the most a step shows (the token
  needs `checks: write`);
- fails when `check` fails. When `report` fails with no failing clause (a record that cannot be read, a
  removed clause awaiting confirmation), its error lines become error annotations and go in the summary.

| Input               | Default        | Does                                                                                                           |
| ------------------- | -------------- | -------------------------------------------------------------------------------------------------------------- |
| `working-directory` | `.`            | The project folder, holding `spec-ledger.yaml`, relative to the workspace                                      |
| `strict`            | `false`        | Passes `--strict` to `check`                                                                                   |
| `ref`               | empty          | A git ref of the action's repository to install spec-ledger from; empty installs the copy the action runs from |
| `github-token`      | `github.token` | Reports more than 10 annotations as a check run; empty skips the check run                                     |

| Output            | Is                                                                                                                                                           |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `failing-clauses` | The number of `failing` clauses in the fresh report. Set whether `check` passes or fails; unset only when spec-ledger cannot be installed or its report read |

This repository's own CI runs the action, as below, on its pilot spec [docs/spec.md](spec.md), and on
[fixture projects](../action/test/fixtures) for each input and failure mode, to keep the annotations, the
check run, the output and the summary tested:

```yaml
permissions:
  contents: read
  checks: write # only for more than 10 annotations

steps:
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
    with:
      persist-credentials: false
  - run: docker pull python:3.12-slim
  - uses: ./action
    with:
      working-directory: .
      strict: false
```

From another repository, the same step is `uses: awalsh128/spec-ledger/action@<commit>`, which has not been
run from another repository yet.

- 🐳 **Docker down fails the run.** With the Docker daemon unreachable (tested with `DOCKER_HOST` set to a
  missing socket), `check` and `report` print `cannot run checks: ...`, show each clause as `unchecked`, and
  exit 1, so a gate on either command's exit code does not pass without having checked anything. `check` and
  `report --fresh` also exit 1 when the daemon answers but the image cannot be built (tested with a `docker`
  whose build fails). A plain `report` only asks the daemon and never builds the image: it looks up the image
  `check` built for the current dependency files, and when there is none a clause with stored evidence reads
  `cannot confirm it is current: no check image is built for the current dependency files; run check`. So in
  that case it still exits 0 with the clauses `unchecked`; a recorded failure still reads `failing` and
  exits 1. Gate on `check` or `report --fresh`, not on a plain `report`. A project where no clause has a
  confirmed, runnable binding and something to run needs no Docker and is unaffected.
- 📭 **A project with no ledgers exits 0.** `report` prints an unchecked line for each spec with no ledger, or
  a ledger with no accepted clause, and exits 0, so a gate on `report` passes with nothing checked. Use
  `check --strict`, which exits 1 when there is no clause to check.
- 🔒 **`check --strict`** also fails for a clause with no binding or an unchecked output field, which you may
  have on purpose while adopting the tool. Use it as the gate once every clause you keep is bound; until then
  gate on `check` alone.
- The runner needs Docker. The action uses the `uv` on the PATH, or downloads a pinned uv release (failing
  after 2 minutes) and checks its SHA-256. The first run builds an image and needs the network; your code then
  runs with none. The repository's own workflow pulls `python:3.12-slim` first and treats a missing Docker as
  a failure; copy that idea.
- Commit the failures files. A fresh clone with no failures file reads as no failures
  ([design, open points](design.md#open-until-the-build-needs-them)), and a failure you never committed can be
  removed unnoticed.
- A fresh clone has no `.spec-ledger/`, so open questions and stored evidence are gone: `check` first, then
  `report`. Only the search line shows that a search is missing, and `report` does not fail on it.

## 🚧 Limits

- 🌱 **Early, pre-release.** It is used by its owner, is not on a registry, has had no external users and has
  not passed Phase 1. Command names and file formats are provisional
  ([design](design.md#cli-and-review-page)).
- 🐳 **Docker.** `check`, `search`, a current `report` and the page's Ledger and Questions views need it.
  Without it, a passing clause reads `unchecked: cannot confirm it is current`, and a failing clause stays
  failing. `check` and `report` exit 1 when Docker cannot be reached and a clause has something to run. Other
  container engines are not supported.
- 🌐 **Six languages, each with its limits**, and a closed set of value types ([above](#what-can-be-bound)).
- 📚 **Spec layouts.** Kiro, Spec Kit and OpenSpec files and generic Markdown are read, and the reader is
  tested on real public specs of each ([fixtures](../tests/fixtures/specs/README.md)). The whole loop was run
  on one spec per framework ([Spec Kit and OpenSpec](#-spec-kit-and-openspec)). OpenSpec change proposals are
  not read, and the root `SPEC.md` layout has not been run on a real project. A rule in a table, two rules in
  a sentence and a rule across blocks are not split for you.
- ✍️ **No editor for invariants.** You write them in the ledger file. The page can
  [add an example](#add-an-example-on-the-page), but changing or removing one means editing the file.
- 🔍 **A search finds only what the sampled candidates disagree on.** When they all agree, no question is
  raised, and the clause can still read verified. The [trial results](side-by-side-results.md) show such
  agreement.
- 👤 **Authorship is not established.** A decision, a `confirmed` hash and a ledger edit can be written by a
  person or an agent with a shell, and the tool cannot tell. Read the diff of every ledger change; the
  `[records not committed]` flag is the only mark.

### The live sampler

`search` runs an agent CLI inside a container built from `node:22-slim`. The container gets an empty working
directory: neither your repository nor your records are mounted.

| Agent                        | `--agent`             | State                             |
| ---------------------------- | --------------------- | --------------------------------- |
| Claude Code `2.1.337`        | `claude`, the default | See the warning below             |
| GitHub Copilot CLI `1.0.129` | `copilot`             | Not yet tried with a real account |
| OpenAI Codex CLI `0.179.0`   | `codex`               | Not yet tried with a real account |

Your sign-in is kept in a Docker volume, one for each agent (`spec-ledger-claude-login`), that you fill by
signing in once inside the container; the tool never sees the credential. To set it up:

```sh
spec-ledger sign-in
```

This builds the image (it needs the network) and prints a command like the one below, with the tag filled in.
It does not run it. Run it yourself, sign in, then run `search`:

```sh
docker run --rm -it --volume spec-ledger-claude-login:/home/node/.claude spec-ledger-sampling:<tag> claude
```

For Copilot, name the agent, and a model that your account offers:

```sh
spec-ledger sign-in --agent copilot
spec-ledger search --agent copilot --model MODEL
```

The sign-in shows a code to enter on GitHub, then asks whether to save the token as plain text, because the
container has no keychain. Say yes: the token stays in the Docker volume. A session mounts that volume
read-only and copies only the file with the token, so your chats are not kept in it.

For Codex, use an [OpenAI API key](https://platform.openai.com/api-keys), and a model that the key can use:

```sh
spec-ledger sign-in --agent codex
spec-ledger search --agent codex --model MODEL
```

The printed command asks for the key and does not show it as you type. It does not check the key: a wrong one
fails at the first search. The key stays in the Docker volume as plain text, in `auth.json`. API use is billed
([prices](https://openai.com/api/pricing/)).

Codex can also sign in with a ChatGPT plan. To do that, put `codex login --device-auth` in place of
`save-api-key` at the end of the printed command. Read [OpenAI's terms](https://openai.com/policies/) first:
the ones for personal accounts limit automated use.

Each result says what it knows about tools. Any candidate whose session used one was discarded.

| Agent              | The result says                                                     | Because                                                        |
| ------------------ | ------------------------------------------------------------------- | -------------------------------------------------------------- |
| Claude Code        | `tools: off as reported by the CLI`                                 | The session listed none                                        |
| GitHub Copilot CLI | `tools: off as counted by the CLI`                                  | It counted none offered in any of its model calls              |
| OpenAI Codex CLI   | `tools: some offered by the CLI; none used, as reported by the CLI` | It cannot turn all of them off, but its output shows each call |

Samples are kept apart by agent, version, model and options, so changing any of them starts new sessions.

With a `sampler` section in `spec-ledger.yaml`, `doctor` also reports whether the image and the login volume
exist. Neither blocks, and it cannot tell whether the sign-in still works.

> [!WARNING] No session with a real sign-in has been run with this sampler, for any agent. The
> [isolation checks](design.md#isolation-checks-for-each-agent) that need no sign-in pass; those that need one
> have not been run. An earlier throwaway test signed in and got answers once. Until someone runs it end to
> end, treat this part as unconfirmed.

If `search` stops at the sign-in message, run the command it prints. To see the rest of the loop without it,
use the [demo's](../demo/README.md) scripted sampler.

### 🛟 Gaps you may hit

These are in the code on `main`.

- Editing a sentence while other blocks under its headings are unaccepted reads `orphaned`, not
  `source changed`, and discarding those blocks does not change that
  ([above](#when-the-spec-or-the-code-changes)). This follows the design's rule, which leaves the discarded
  case open.

The design's own list of open points, which includes gaps that can let a clause read verified, is in
[Open until the build needs them](design.md#open-until-the-build-needs-them).
