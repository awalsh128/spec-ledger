# Developer guide

For a developer about to change the code. It describes how the code works on `main`, read from the source.
Design history is in [docs/design.md](design.md) and the proposal in
[docs/history/proposal.md](history/proposal.md); where today's code differs from the design, this guide says
so. Rules for agents are in [AGENTS.md](../AGENTS.md). How a person uses the tool is in the
[user guide](user-guide.md).

## 1. Overview

Spec Ledger reads a Markdown spec into clauses. A ledger file beside the spec holds the human-written records:
the clauses, the binding of each clause to a function in your code, the examples and invariants, and the
decisions. `check` runs each confirmed binding's accepted examples and invariants in a container with no
network, through a language kit's adapter. It writes what it found as evidence under `.spec-ledger/` and as
failures in a failures file beside the ledger. `search` samples candidate functions for each confirmed binding
from an agent CLI in a container of its own: Claude Code by default, or Copilot CLI or Codex CLI, neither yet
tried with a real account. It runs the candidates on probe inputs and stores each input where they disagree as
a question. `report` computes a trust status for every clause from the stored evidence, failures and
questions. The review page and the language server show the statuses, and the review page asks the questions.
The review page is the only thing that writes records, and only on a person's click.

```mermaid
flowchart LR
    spec["spec.md"] -->|read_spec| clauses["proposed clauses"]
    clauses -->|accept on review page| ledger["spec.ledger.yaml"]
    ledger -->|bind, then confirm| bindings["bindings"]
    bindings -->|check: DockerRunner and kit| run["container run"]
    run --> evidence[".spec-ledger/evidence.yaml"]
    run --> failures["spec.failures.yaml"]
    evidence --> report["report: trust status"]
    failures --> report
    bindings -->|search: prompt| agent["sampling container: Claude Code (default), Copilot CLI or Codex CLI"]
    agent -->|sampled functions| candidates[".spec-ledger/candidates/"]
    candidates --> probes["container run on probe inputs"]
    probes -->|candidates disagree| questions["questions in .spec-ledger/searches.json"]
    questions --> report
    report -->|statuses, open questions| page["review page, with its Questions view"]
    report --> lsp["language server"]
    page -->|answers as decisions and examples, new examples, confirmations| ledger
```

## 2. The files on disk

| File                   | Written by                                            | Holds                                                                                                       | Code                                |
| ---------------------- | ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- | ----------------------------------- |
| `spec-ledger.yaml`     | `init`, `start`, the Set up page                      | `specs`, `source_roots`, optional `limits`, `cmake` and `sampler`                                           | `config.py`, `setup.py`             |
| `<name>.md`            | a person (or Spec Kit, OpenSpec, Kiro tools)          | the spec text; the tool never writes it                                                                     | `spec/reader.py`                    |
| `<name>.ledger.yaml`   | the review page, through `spec/ledger_writer.py`      | `clauses`, `examples`, `invariants`, `decisions` (`version: 1`)                                             | `spec/ledger.py`, `spec/records.py` |
| `<name>.failures.yaml` | every check run, and confirmations on the review page | each failure until it is cleared (`version: 1`)                                                             | `judging/failures.py`               |
| `.spec-ledger/`        | the tool; holds its own `.gitignore` with `*`         | disposable: `evidence.yaml`, `searches.json`, `candidates/`, `events.jsonl`, `start.json`, `discarded.json` | `store.py`, `judging/evidence.py`   |

Only the configuration file, the ledger and the failures file are committed. `check` never writes a ledger;
`bind` only prints a draft.

**Anchors and hashes.** Each clause's `anchor` holds the file, the heading path and a hash of the clause's
block text, whitespace normalized (`spec/reader.py`). On every read, `anchor_matches` decides each anchor's
state:

- `matched`: the same hash under the same headings.
- `source_changed`: the same text now sits under other headings, or the only block left under the same
  headings changed.
- `orphaned`: nothing in the spec matches.

A binding carries `confirmed`, which must equal `binding_hash`: a hash of its call, inputs, outputs and errors
(`judging/judge.py`). Nothing runs against a binding until a person confirms it (`review/confirm.py`).

Evidence is kept only while its keys still match what it was checked against (`judging/evidence.py`):

| Key              | Covers                                                                                                                                         |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `code_hash`      | the copied source roots and dependency files (`DockerRunner.code_hash`)                                                                        |
| `check_hash`     | clause text, anchor, binding, accepted examples and invariants                                                                                 |
| `env_hash`       | the check image's id and the limits                                                                                                            |
| `oracle_version` | `ORACLE_VERSION` in `judging/evidence.py`, currently `"2"`                                                                                     |
| `build_hash`     | the compiled output the run used; empty for a kit with no build step. A plain `report` does not build, so it takes the recorded one as current |

**Statuses.** `judging/status.py` holds the table of headlines. The first row that applies wins, and the
status is recomputed on every read rather than stored (`judging/report.py`). What each status means is in the
[user guide](user-guide.md#-statuses-and-exit-codes). An `orphaned` anchor is outside the table, since its
text is gone. Every status line names its evidence and the code it was checked against.

**What moves a clause.**

- `check` writes evidence and failures. A passing run with every key current gives `example-verified`, or
  `property-checked` when invariants also pass.
- A failure stays until a later run passes its named checks. A flaky check needs 20 passes in a row
  (`FLAKY_PASSES_TO_CLEAR`). A check that disappears is marked deleted, and only a person's confirmation
  clears it (`judging/failures.py`, `after_run`).
- Editing the spec text moves the anchor to `source_changed`. Editing a record changes `check_hash`, so its
  evidence is no longer current and the clause shows `unchecked` until `check` runs again.
- Accepting or confirming on the review page writes the ledger, and a new search question can make a clause
  `ambiguous`.

## 3. Module map

Everything is under `src/spec_ledger/`.

| Module          | Owns                                                                                                                                               | Entry points                                                                                                                                                                    |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cli.py`        | the `spec-ledger` command, argument parsing and exit codes                                                                                         | `main`                                                                                                                                                                          |
| `__main__.py`   | `python -m spec_ledger`, and the frozen binary's entry                                                                                             | `main`                                                                                                                                                                          |
| `config.py`     | `spec-ledger.yaml`, glob expansion of specs, run limits                                                                                            | `load_config`, `spec_files`                                                                                                                                                     |
| `detect.py`     | `init --detect`: a proposed config from file names and `pyproject.toml` only                                                                       | `detect`                                                                                                                                                                        |
| `setup.py`      | writing the config; `bind`'s draft, read through the kit's query, which runs no project code                                                       | `init_project`, `draft_binding`, `check_choices`                                                                                                                                |
| `doctor.py`     | machine checks, each with the fix printed                                                                                                          | `run_doctor`                                                                                                                                                                    |
| `start.py`      | progress through `start`, saved in `.spec-ledger/start.json`                                                                                       | `step_states`, `mark`                                                                                                                                                           |
| `store.py`      | the state directory and its JSON files, directory locks, atomic file replacement                                                                   | `state_dir`, `read_state`, `changing_state`, `locked`, `replace_file`                                                                                                           |
| `events.py`     | the local event log, `events.jsonl`; never sent anywhere                                                                                           | `log_event`, `command_origin`                                                                                                                                                   |
| `protocol.py`   | framing helpers for a kit's JSON lines (see section 4)                                                                                             | `request_line`                                                                                                                                                                  |
| `spec/`         | reading specs, loading and writing ledgers, record rules, the invariant language, value types, renames                                             | `reader.read_spec`, `ledger.load_ledger`, `ledger_writer.edit_ledger`, `records.record_errors`, `invariants.parse_invariant`, `values.parse_value`, `moves.stray_record_errors` |
| `judging/`      | checking clauses and deciding their status                                                                                                         | `checks.check_project`, `judge.check_clause`, `properties.check_properties`, `report.report_project`, `status.headline`                                                         |
| `ambiguity/`    | search: sampling candidates and finding inputs where they disagree                                                                                 | `search.search_project`, `agents.AgentSampler`, `questions.store_search`                                                                                                        |
| `runners/`      | running project code in a container                                                                                                                | `docker_runner.DockerRunner`, `kit_runner.kit_run_command`, `runner.Runner`                                                                                                     |
| `kits/`         | loading a language kit's `kit.toml`                                                                                                                | `load_kit`, `python_kit_directory`                                                                                                                                              |
| `signatures.py` | reading a source file's functions and Python methods with a kit's tree-sitter query, for drafts and suggestions; imports and runs nothing it reads | `functions_in`                                                                                                                                                                  |
| `methods.py`    | what calling a Python method takes: its inputs and its constructor's, or why it cannot be bound                                                    | used by `signatures.py`                                                                                                                                                         |
| `review/`       | the review page: its HTTP server, its HTML, and each write it can make                                                                             | `server.make_server`, `pages.Page`, `answers`, `bindings`, `examples`, `confirm`, `proposals`                                                                                   |
| `lsp/`          | the language server and the review page it opens                                                                                                   | `server.serve`, `view`, `review_page.ReviewPage`                                                                                                                                |

Which commands call which modules:

| Command        | Modules                                                                                                       |
| -------------- | ------------------------------------------------------------------------------------------------------------- |
| `read`         | `spec/reader`                                                                                                 |
| `init`, `bind` | `setup`, `signatures`, `detect`, `config`                                                                     |
| `doctor`       | `doctor`                                                                                                      |
| `start`        | `doctor`, `detect`, `setup`, `start`, then `review/server` or `judging/checks` for `--yes`                    |
| `check`        | `judging/checks` (judge, properties, evidence, failures), then `judging/report` with the failed image builds  |
| `report`       | `judging/report`, which reads evidence, failures and the spec; `--fresh` runs `checks` first                  |
| `search`       | `ambiguity/search` through `ambiguity/agents` and `sampling_container`, and `probes`, `grouping`, `questions` |
| `sign-in`      | `ambiguity/agents`, `ambiguity/sampling_container`                                                            |
| `review`       | `review/server`                                                                                               |
| `binding-hash` | `spec/ledger`, `judging/judge.binding_hash`                                                                   |
| `lsp`          | `lsp/server`, which calls `judging/report` without `--fresh` and renders with `lsp/view`                      |

## 4. Checking code

`check` runs `judging/checks.check_project`. It opens a `KitRunners` for the project
(`runners/kit_runners.py`): the Python kit's `DockerRunner` at once, and each other kit's when a binding first
needs it. Then for each spec and clause it takes the runner of the kit that clause's module is written in,
calls `judge.check_clause`, adds `properties.check_properties` for clauses with invariants, and writes the
results through `evidence` and `failures`. A module with no file in any kit's extension is checked by the
Python kit.

**The runner.** `runners/docker_runner.py` copies the configured source roots into a temporary run copy. It
skips ledgers, failures files, `.git`, `.venv` and symlinks, and it hashes the copy into `code_hash`. The
Python kit's base image is `python:3.12-slim`. Its dependencies come from `uv.lock` if there is one, otherwise
from `requirements*.txt` and `pyproject.toml`, and build an image tagged `spec-ledger-deps:<digest>`.
`poetry.lock` and `Pipfile.lock` are hashed but not read. A kit with `dependency_files` (the TypeScript kit:
`package.json` and `package-lock.json`) instead starts from its own `image` and runs its `build` command
(`npm ci`) in `/run/spec-ledger`, so its packages sit where the code's imports look. The project's own code is
never baked into an image.

**The compile step.** A kit with `compile` (the JVM kits: `sh /run/spec-ledger/kit/compile.sh`) runs it once
per check, before the first run, in a container with no network. That container has the project's build files
from the image, the source roots at their project paths (so Gradle's default source sets find them), and a
writable copy of the image's cache (`compile_cache`). Its output goes to `/run/spec-ledger/out`: the compiled
classes and the runtime jars, mounted read-only into every check container of the kit. The runners of one
check share that output (`KitRunners`), so a project with Java and Kotlin compiles once. A failed compile is a
check that did not start, and the message is the first error the build printed. A kit script that knows its
tool's errors better prints one `spec-ledger: <message>` line instead, and the core reports that line alone,
from the compile step and from the image build (the C++ kit's `cmake-error.sh` for a CMake error, the Go kit's
`build` for a failed download). Status reads never compile (`build=False`).

**The C++ kit.** `kits/cpp` builds a project in one of two ways. With a `CMakeLists.txt` in the project's top
folder (`build_file` in kit.toml), CMake builds it (next paragraph). Without one, the kit compiles the source
roots directly with g++ (C++20, the flags in `[environment] CXXFLAGS`), with no third-party libraries. In that
case a source root that has its own build file (`CMakeLists.txt`, `Makefile`, `meson.build`) cannot start, and
`doctor` says so. A binding names a header by its path without the extension, so `lib/price:doubled` is
`lib/price.h` (`module_separator = "/"`), and a function in a namespace is `pricing:shop::discount`. Overloads
are refused. Functions with internal linkage (`static`) are not drafted.

A CMake project gets its own image: the pinned gcc image, CMake 3.31.10 from Kitware checked by SHA-256
(`install-cmake.sh`, the kit's `tools` command), and the project's downloads. The image build sees only the
project's `CMakeLists.txt`, `*.cmake` and `*.in` files. `fetch.sh` configures them with the network, so
FetchContent downloads what the project declares. CMake then fails to generate, because the sources are
missing, so success is a marker file that `spec-ledger.cmake` writes once every `CMakeLists.txt` has run. The
compile step copies in the source roots, configures again in the same build folder with no network, and
builds. `spec-ledger.cmake` is added through `CMAKE_PROJECT_TOP_LEVEL_INCLUDES` and a deferred call, so the
project's files are unchanged: it adds the adapter as one more program linked to the project's library target,
which gives it the include paths, flags and libraries of that target. The target is the only library the
project defines, or `cmake.target` in `spec-ledger.yaml`, which is part of the code hash. The project keeps
its C++ standard; the glue and the adapter use C++20 or the target's, whichever is higher. Shared libraries
are copied beside the adapter. A failed compile is kept for the rest of the check, so each clause reports it
without compiling again.

The compile step writes one file the core generates from the ledger's bindings: `runners/cpp_glue.py`
(`glue = "cpp"` in kit.toml names the generator in `runners/glue.py`). For each binding it finds the header,
reads the function's parameters with the kit's query, and writes a call in which the compiler checks every
argument against the real declaration. A binding that cannot be called (no header, no such function, an
overload, parameters that do not match the inputs, a type the kit does not take) gets an entry that cannot
start, with its reason, and the other bindings still run. Each entry also holds the names and types of its
binding's inputs and outputs, and the adapter answers a request from the entry whose call, inputs and declared
outputs all match, so two bindings of one function do not answer for each other. A request without such an
entry is answered by the first entry with its call and inputs, or else the first with its call. Compile errors
are the first `error:` line of the compiler's output, so a missing header is the reason for every clause that
shares that compile. The compile step links the sources, the glue and `adapter.cpp` into
`/run/spec-ledger/out/adapter`.

The adapter runs each case in a child process. A segfault is a crash reply for that case, a case past its
limit is killed and answered as a timeout, and the cases after either one still run. This differs from the JVM
kit, which exits after a timeout. `codec.h` is the strict value codec: an int must fit 32 bits, a bool is
`true` or `false`, a str and a decimal are text, and the kit refuses any other input type. The compile step
has its own time limit (600 seconds), because a compile is not a run of project code.

Drafting maps `std::string` parameters to `str` in every spelling (`const std::string&` and the rest): the
signature query reads the bare type, so the `types` table needs one entry.

**The Go kit.** `kits/go` builds the project's module in the `golang` image. A Go module name is a folder, not
a file, which two kit fields say: `module_is_folder` (a binding names a package, and `.` is the source root
itself) and `not_modules` (patterns of files no binding can name: test files and `vendor/`).
`kits.files_of_module` and `kits.module_of` read them for every caller.

The image build downloads the modules `go.mod` names, unless `vendor/` has them, and the compile step runs
offline with `GOPROXY=off`. `runners/go_glue.py` writes `glue.go`: a table that names each bound function, so
the compiler checks that it exists, with its parameter names from the kit's query and the listed errors that
are variables of the package. A binding that cannot be called gets a row with its reason. The compile step
copies `glue.go` and `cases.go` into a folder of the project's module, because only code inside the module can
import its `internal` packages.

Two programs come out. `adapter.go` speaks the protocol and holds none of the project's code. It starts the
second, `cases.go` with the glue, once per case, and reads the reply from file descriptor 3. So a panic, an
`os.Exit` or a timeout ends one case, and output printed while a package loads cannot reach the protocol.
`cases.go` converts values by reflection, strictly: a number that does not fit, a decimal with no exact form
or a time finer than the core keeps is refused, never changed. It is compiled in the project's module, so it
keeps to the language of old `go.mod` files.

**The JVM kits.** `kits/java` and `kits/kotlin` share one adapter (`adapter.java`), one compile script and one
Gradle init script (`export.gradle`); the Kotlin directory links to the Java one. Both start from
`eclipse-temurin` pinned by digest. The build step (`build`) runs in the image build with network: the Gradle
wrapper's distribution (from `gradle/wrapper/`), the plugins and runtime dependencies, and the Kotlin compiler
when the build applies the Kotlin plugin. It then makes Gradle's home writable by the compile user. The call
form is `Class:method`: a public static method for Java, and for Kotlin a top-level function in the class of
its file (`com.example.DiscountKt:discount`, which `facade_suffix` maps to `Discount.kt`). A class with
overloads is refused: drafting says so, and the adapter answers `cannot_start`. Inputs are decoded to the
parameter types, strictly: an `int` must fit an `int` parameter, `decimal` is a `BigDecimal`, `date` a
`LocalDate` and `datetime` an `OffsetDateTime`. A list is a `java.util.List` with each item decoded to the
parameter's item type. A record is a Java `record`, or a Kotlin `data class` (recognised by its `component1`,
`component2`, ... methods), built through the constructor that takes every field; its names must match the
declared fields exactly. A `Map` or a raw `List` parameter is refused, because it does not say what its parts
are. A thrown exception is named by its class. A case past its limit gets a `timeout` reply and the adapter
exits. The rest of that batch gets no reply and is judged as an error, because a JVM thread cannot be stopped
safely. (The TypeScript adapter starts a fresh worker instead.)

**The build/check split.** Only a run that may build the image builds it. A status read only looks the image
up (decision D-183, `docker_runner.py` docstring).

| Caller                                                                          | Builds the image?                     | Why                                                                                      |
| ------------------------------------------------------------------------------- | ------------------------------------- | ---------------------------------------------------------------------------------------- |
| `check`, `search`, `report --fresh`                                             | yes (`DockerRunner(..., build=True)`) | these run code                                                                           |
| `report` without `--fresh`, the language server, the review page's status views | no (`build=False`)                    | a status must not start `docker build`; with no image, `CannotStart` says to run `check` |

**Isolation.** `runners/kit_runner.py` builds the `docker run` command for every kit: `--network none`,
`--read-only`, a `/tmp` tmpfs, a memory cap, 64 processes, `--cap-drop ALL`, `no-new-privileges`, user 65534,
proxy variables blanked. It mounts the run copy and the kit read-only at `/run/spec-ledger/source` and
`/run/spec-ledger/kit`. The limits come from `Limits` in `config.py`: 5 seconds per case, 60 per process, 512
MB. The compile step gets the same isolation with its own writable working directory and cache, 2048 MB, and a
600-second limit of its own, because a cold Gradle build is slower than a case. A kit build (the image with
its dependencies) is tried up to three times, because its downloads fail now and then. Each retry adds the
kit's `retry_files` to the image before `build`. The JVM kits add an init script (`central-mirror.gradle`)
that reads Maven Central's files from Google's copy, because Maven Central answers 429 to some shared
addresses, such as GitHub's runners. The script replaces a declared Maven Central where it stands and adds the
mirror to a plugin list only when the project declares none, so no repository answers for a module the project
kept from it. That mirror is not asked for plugin markers, so the portal alone says which code a plugin id
stands for. An image built on a retry carries a label with the hash of its recipe, and later checks keep it
while that hash matches: building it again would change the environment hash and make the evidence stale. The
reported reason is then the first try's, and the last retry's is logged when it differs; a kit without
`retry_files` reports the last try's.

**Language kits.** A kit is a directory holding a `kit.toml` and an adapter. `kits/__init__.py` requires four
fields and rejects unknown ones: `name`, `extensions`, `build` and `run`. The Python kit is
`kits/python/kit.toml`, whose `run` is `python -I /run/spec-ledger/kit/adapter.py`. Its `adapter.py` is a
symlink to `runners/container_runner.py`, so the adapter is the same file the core documents. It is standard
library only, so the project need not install the tool.

Two optional fields serve drafting: `signatures` (a tree-sitter query file in the kit,
`kits/python/signatures.scm`) and `grammar` (the grammar package it runs against, `tree_sitter_python`).
`signatures.py` reads them for `bind` drafts and function suggestions, and the packaged binary bundles both
(`packaging/spec-ledger.spec`). The check path adds three optional fields: `image` (the base image, pinned by
digest), `types` (how drafts write each annotation) and `dependency_files` (see Container tests and the runner
above). The core reads `name`, `extensions`, `run`, `image`, `build` (only for kits with `dependency_files`),
the kit's directory and these fields. Source roots come from the config. The Python kit's dependency install
still runs in `docker_runner._build_image`. The JVM kits add seven optional fields: `compile` (the compile
step's command), `compile_cache` (a directory the compile writes to, copied from the image), `environment`
(variables set in the image and in the compile container), `facade_suffix` (the suffix on a file's class name,
`Kt` for Kotlin), `refuse_overloads` (drafting refuses a name defined twice in a file), `retry_files` (kit
files a retried image build gets before `build`) and `retry_note` (what the person is told such an image was
built from). `async_functions` makes drafting read async functions, for a kit whose adapter awaits them
(Python). The C++ kit adds `build_file` (the file that must be in the project's top folder for
`dependency_files` and `build` to apply) and `tools` (a command run in the image build before any project file
is copied in). `module_separator` is what separates the parts of a module name in a binding (`.` unless the
kit says otherwise; `/` for C++ and Go), and `not_modules` lists patterns of source files that no binding can
name (Go). Every kit may set `label` (the language as `doctor` names it; the kit's `name` without one) and
`project_files` (files that mark the kit as used before the project has sources, such as `go.mod`). A
`dependency_files` pattern that starts with `**/` applies in every folder except installed packages and
generated build folders.

**The wire.** The core sends one JSON request per line on the container's stdin, `{"id", "call", "inputs"}`.
The adapter first writes `{"started": true}`, then one reply per request, `{"id", "outcome", ...}`, plus
`"modules"` for where each module was loaded from. The adapter never sees expected values. Outcomes are
`value`, `error`, `timeout`, `crash`, `unserializable`, and `cannot_start` when the module or function is
missing or the adapter does not make that kind of call. Values use a closed set of types (`bool`, `int`,
`decimal`, `float`, `str`, `date`, `datetime`, `list`, `dict`, `none`), in both directions.

`judge.read_reply` reads each reply. A reply whose `id` does not match, one that is not JSON, or a process
that sent other than one reply is an `error`, never a pass.

**`protocol.py`.** `request_line` writes every request. Replies are read by `judge.read_reply`.

**Drafting.** Drafting a binding and suggesting functions read signatures through the kit's query, not through
Python's `ast`. `signatures.functions_in` runs the kit's `signatures.scm` over a file and returns each
top-level function's parameters, return annotation and docstring. A file that does not parse raises
`DoesNotParse`, a `ValueError`. Positional-only parameters (before `/`) are inputs. For Python it also returns
methods as `Class.method`, an instance method's constructor inputs first; `Signature.refusal` says why one
cannot be bound. A search candidate is a plain Python function whatever the call's form or language, and
`ambiguity/search.py` binds the clauses to it for the search. `ast` is still used by `spec/invariants.py` and
`ambiguity/search.py`, for the invariant language and for search. The oracle tests are in
`tests/oracle/test_signature_drafting.py`.

The TypeScript kit (`kits/typescript`) drafts and suggests from `.ts` files, and `check` runs its bindings in
its own pinned Node image through a hand-written wire codec. The Java and Kotlin kits (`kits/java`,
`kits/kotlin`) do the same through a JDK image and a compile step, the C++ kit (`kits/cpp`) through a gcc
image, and the Go kit (`kits/go`) through a golang image.

**Where the code differs from the design.** These are our judgment from reading the source, not from a run.

- Drafting refuses a name defined more than once in a file only for kits with `refuse_overloads = true` (the
  Java and Kotlin kits, `setup._draft`). Python and TypeScript keep the first definition.
- **Tagged wire kept.** The design's wire carries untagged values, the binding giving each type. The code tags
  each value with its type (`{"type", "value"}`) and each kit's codec reads the tag. Accepted: the tag lets a
  kit refuse a value of the wrong type with a reason.
- **Outcome names.** On the wire a call that raises is `"outcome": "error"`, and a value the type excludes is
  `"unserializable"`. The design names them `raised` and `invalid`. `judge.py` maps `error` to `raised` and
  `unserializable` to `invalid` when it reads a reply, so the statuses and the evidence keep the design's
  names.
- **No per-kit Dockerfiles, `resolve.sh` or adapter template.** Each kit's image is pinned by digest in its
  `kit.toml` (`image`), and each adapter is a file in the kit directory. Accepted: a template would add files
  to copy without adding checks, and the digest is the pin the design asked for.
- **Compile uses an exec tmpfs.** In the compile container, `/work` (`COMPILE_DIR` in `kit_runner.py`) is an
  `exec` tmpfs, and both the C++ and JVM compile steps use that same mount. The plan listed the exec tmpfs as
  the weaker of its two options, with weaker isolation, and preferred a read-only mounted binary. Accepted for
  the compile step only: the network is off and the root is read-only. The compiled output reaches each run
  container through a read-only mount, which is the mounted-artefact part of the plan.
- The design's kit idea is "the core runs any kit the same way". `DockerRunner` takes a kit, and the Python
  dependency path is still hard-coded beside the kit-driven one (`dependency_files`). Moving the Python
  dependency install into kit data is open.

## 5. The review page, the language server and the editors

**The review page** (`review/server.py`) is a standard-library HTTP server bound to `127.0.0.1`. It draws a
token for each run, refuses requests whose `Host` or `Origin` is not itself, and sends a strict
Content-Security-Policy. GET requests render the pages in `review/pages.py` from the config, the ledger and
the report. Every POST goes through the `ACTIONS` table, which names what each route writes:

| Route                                                           | Writes                                                                        |
| --------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| `/answer`, `/decision/remove`                                   | an example and a decision, in the ledger (`review/answers.py`)                |
| `/binding/save`                                                 | the binding, unconfirmed (`review/bindings.py`)                               |
| `/confirm/binding`, `/confirm/text`, `/confirm/removed-*`       | the confirmed hash, clause text or cleared removals (`review/confirm.py`)     |
| `/example/add`                                                  | an example as typed, then runs the clause (`review/examples.py`)              |
| `/accept`, `/discard`, `/discard-all`                           | an accepted clause in the ledger, or `discarded.json` (`review/proposals.py`) |
| `/setup/config`, `/setup/check`, `/setup/doctor`, `/setup/skip` | the config, `start.json`, or a check run through `check_project`              |

Every write needs this run's token. The example form also carries a one-use nonce (`SubmitOnce`), so a reload
or a double click writes one example. The answer form and the forms that confirm a binding or a text send back
what the person saw (`seen`), and the write is refused if it has changed. Each action is logged to
`events.jsonl`.

**The language server** (`lsp/server.py`, built on pygls) calls `report_project` without `--fresh`. It
therefore runs no code and builds no image. It reads the spec as the editor holds it, through
`spec/reader.edit_changes`. It learns of disk changes from the client's watcher. `lsp/view.py` turns the
report into diagnostics, a status line above each clause and hovers. It writes nothing:
`tests/oracle/test_language_server_writes_nothing.py` checks this. Its one command, `open_review`, starts
`spec-ledger review` as a subprocess (`lsp/review_page.py`), and the writes are the review page's.

**The editors.** Each client under `editors/` starts `spec-ledger lsp` for Markdown files. VS Code
(`editors/vscode/src/`) also draws gutter icons, a status bar item and commands; the others only start it:
JetBrains, Neovim, Emacs, Helix, Zed (`editors/zed/src/lib.rs`, compiled to WebAssembly) and Sublime. Their
configs are smoke-tested in CI (section 6).

**The GitHub Action** (`action/src/action.ts`, TypeScript) installs `spec-ledger` with uv, runs `check .`
(with `--strict` if asked), then `report --fresh --json`, annotates the spec line of each failing clause and
uploads the report as an artifact of the run. The committed bundle in `action/dist/` must match its source,
which CI checks. Input and output names are kebab-case, like GitHub's own actions (`persist-credentials` in
[actions/checkout](https://github.com/actions/checkout/blob/main/action.yml)); keep new ones kebab-case.

## 6. Tests

- **Unit tests** are in folders named after the packages they test (`tests/spec/`, `tests/judging/`,
  `tests/ambiguity/`, `tests/review/`, `tests/runners/`), and in `tests/test_*.py` for the rest. Run them with
  `uv run pytest --ignore=tests/oracle`. Without the option the oracle tests run too, but not under their
  strict settings.
- **Oracle tests** are `tests/oracle/`. They check what can mark a clause verified, and the owner approves
  every change to them. `tests/oracle/APPROVED.sha256` lists the sha256 of each file, and
  `tests/oracle/test_manifest.py` fails on any difference. Agents must not edit them while coding (AGENTS.md).
  The strict oracle run is `uv run pytest -c tests/oracle/pytest.ini tests/oracle`.
- **Fixtures and editor tests**: `tests/fixtures/` holds spec and project fixtures. `tests/editors/` holds the
  Neovim and Emacs smoke scripts, which `tests/test_editor_configs.py` runs with `SPEC_LEDGER_NVIM` and
  `SPEC_LEDGER_EMACS` set.
- **Container tests** need Docker and skip without it. CI fails if they are skipped. One of them, in
  `tests/oracle/test_cpp_cmake.py`, downloads the fmt library from GitHub, to test a CMake project that
  fetches a dependency.
- **Demos**: `demo/run.py` runs the `sh` blocks of a demo's README and compares what each prints with the
  block after it, where `...` stands for any text. To change a step, edit the README and run
  `uv run python demo/run.py <name>`. `demo/press.py` stands in for a click on the review page, and refuses
  any folder that `run.py` did not make. `tests/test_demo_runner.py` tests both scripts.
- **Isolation checks** (`tests/ambiguity/test_isolation_checks.py`) build the sampling image, so the first run
  needs the network. They run the real agent CLI against `fake_model_server.py` with a made-up key, never a
  sign-in. Run them after changing an agent's version or options. A new agent needs an entry in their
  `SUBJECTS`. Its `caveat` stays "not yet tried with a real account" until someone has run checks 9 to 13;
  removing that one field removes the label everywhere it is shown.

**Setup and checks.** The commands are in [AGENTS.md](../AGENTS.md#setup-and-checks). `uv sync --all-extras`
installs the `lsp` extra that the language server tests use. `npm ci`, once per clone, also turns on the
pre-commit check, which is `npm run check`: Ruff, Prettier, the links in the docs, and the format and lint of
each kit's sources. A kit's lint needs that kit's toolchain (Go, g++ or a JDK). The hook skips a kit whose
toolchain is missing; CI does not.

**What CI runs** (`.github/workflows/ci.yml`, with the title lint in `pr.yml`):

| Job                           | Runs                                                                                                                                                                                                                                                                                      |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `audit`                       | `pip-audit` on the locked runtime and dev dependencies                                                                                                                                                                                                                                    |
| `lint`                        | `npm audit` on the development tools, `npm run check` with every kit's toolchain, and pyright                                                                                                                                                                                             |
| `test`                        | the unit tests, the strict oracle, and `./action` on spec-ledger's own spec (`docs/spec.md`); fails if a container test was skipped                                                                                                                                                       |
| `demo`                        | `uv run python demo/run.py all`: every command in the demos' READMEs, compared with the output they print                                                                                                                                                                                 |
| `action`                      | `npm` format, lint, typecheck, tests, type coverage, the audits (runtime at any severity, all at high), and the bundle freshness check                                                                                                                                                    |
| `vscode`                      | format, lint, typecheck, tests, the audits, packaging, the package contents check, and the VS Code integration suite                                                                                                                                                                      |
| `editors`                     | the Neovim and Emacs smoke tests against the server                                                                                                                                                                                                                                       |
| `jetbrains`                   | `./gradlew test buildPlugin`, the lockfile audit, and `verifyPlugin`                                                                                                                                                                                                                      |
| `wrapper`                     | `gradle/actions/wrapper-validation` on every `gradle-wrapper.jar` in the repository                                                                                                                                                                                                       |
| `zed`                         | `cargo fmt`, clippy, the unit tests, `cargo-deny`, and the WASM build                                                                                                                                                                                                                     |
| `binary`                      | PyInstaller builds for four platforms, and `tests/test_binary.py` on each                                                                                                                                                                                                                 |
| `binaries`                    | passes when all four `binary` builds pass, so one check can be required                                                                                                                                                                                                                   |
| `action-on-a-failing-project` | the action on the fixture projects in `action/test/fixtures/`: a failing clause, 11 failing clauses with and without a token (and the check run they make), an unbound clause with and without `strict`, and `ref`; checks each outcome, the outputs, job summary and the report artifact |
| `action-notice`               | the notice that links the report artifact of `action-on-a-failing-project`                                                                                                                                                                                                                |
| `codeql`                      | CodeQL on the TypeScript of the action and the VS Code client; skipped on pull requests from forks                                                                                                                                                                                        |

`pr.yml` requires every pull request title to be a Conventional Commit.

## 7. How to change the code

**Add a language kit.**

1. Create `src/spec_ledger/kits/<name>/kit.toml` with the four required fields, as in `kits/python/kit.toml`.
   To support `bind` drafts and suggestions, also add a tree-sitter query (`signatures`) and the grammar
   package that runs it (`grammar`), as the Python kit does with `signatures.scm`.
2. Write an adapter that is standard library only and speaks the wire in section 4. Start from
   `runners/container_runner.py`, which holds the value encoding and the reply shape.
3. Give the kit its `image` and, if its dependencies build an image, `dependency_files` and `build`. Add its
   name to `SHIPPED_KITS` in `kits/__init__.py`, which is how drafting, suggestions and `check` find it.
   `KitRunners` picks the kit by the module's file extension.
4. Add the language's value codec on the adapter side, and the judge's comparison in `judging/compare.py` if
   the types differ.
5. Add unit tests in `tests/runners/`, beside `test_docker_runner.py`. Do not edit `tests/oracle/`. Judge and
   status changes need owner review (AGENTS.md).

**Add a CLI command.**

1. Add `commands.add_parser(...)` in `main` in `src/spec_ledger/cli.py`.
2. Add a dispatch branch in `main` and a handler `_<name>` that returns an exit code. Print errors to stderr.
   Catch `ConfigError`, `LedgerError` and `CannotStart`, as `_check` does.
3. Put the logic in the module that owns it, not in `cli.py`.
4. If the command changes state, call `log_event(project, ..., command_origin())`.
5. Add a row to the Commands table in `README.md`, a section in `docs/user-guide.md`, and tests in
   `tests/test_cli.py`.
6. If the change touches a file in the AGENTS.md list, such as `judging/`, `spec/records.py` or
   `review/confirm.py`, stop and ask the owner before writing it.
