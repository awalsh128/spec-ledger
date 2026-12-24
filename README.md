<p align="center">
  <img src="assets/logo.svg" alt="Spec Ledger logo" width="128" height="128">
</p>

<h1 align="center">Spec Ledger</h1>

<p align="center">
  Know which parts of your <a href="https://daringfireball.net/projects/markdown/">Markdown</a> spec your code
  really honours, and where your coding agent guessed.
</p>

<p align="center">
  <a href="https://github.com/awalsh128/spec-ledger/actions/workflows/ci.yml"><img src="https://github.com/awalsh128/spec-ledger/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

Spec Ledger is a command-line tool and local review page for projects whose behaviour is written down in
Markdown specs, in Python, TypeScript, Java, Kotlin, C++ or Go. It reads a spec into clauses, samples
candidate implementations, finds the inputs where they disagree, and records your answers as examples and
decisions. It runs on [uv](https://docs.astral.sh/uv/) and runs code under test in
[Docker](https://docs.docker.com/).

New here? Start with the [walkthrough](demo/README.md).

## Why Spec Ledger

When a coding agent builds from a Markdown spec, three things can go wrong quietly:

- **It guesses.** "Coupons apply on top of the gold discount" can mean adding the percentages or compounding
  them. The agent picks one, and the code looks plausible either way.
- **You can't tell what is verified.** Some clauses have tests, some a property check, many nothing, and
  nothing records which, or against which version of the code.
- **Answers get lost.** A question settled in chat lives in a transcript, so the next session can reopen it.

Spec Ledger runs several candidate implementations of a clause and shows you the exact input where they
disagree, so you settle it by picking an output instead of rewriting prose. Your pick becomes an example that
runs against your real code, and every clause gets a status (ambiguous, failing, unchecked, example-verified,
property-checked) naming the code it was checked against. Your editor, the review page and CI all show the
same status.

Spec Kit's [clarify command](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md) and
Kiro's [requirements analysis](https://kiro.dev/docs/specs/analyze-requirements/) ask questions about the
text. Spec Ledger finds disagreements by running code, and keeps each answer as a check. It reads their spec
files, so you can use it alongside them.

- 🔀 See the exact input where two reasonable readings of your spec give different answers.
- ✍️ Settle it with one click; the answer becomes an example run against your code.
- 🔒 Every clause says how it is known to hold, and against which code; nothing is "verified" on a feeling.
- ⚠️ Editing a clause warns you, in your editor, that its evidence will need re-accepting.
- 🚦 Gate pull requests on it with the [GitHub Action](action/README.md).

<p align="center">
  <a href="https://kiro.dev/docs/specs/"><img src="https://kiro.dev/icon.svg" alt="Kiro" height="22"></a>&nbsp;
  <a href="https://kiro.dev/docs/specs/">Kiro</a>&nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://github.com/github/spec-kit"><img src="assets/frameworks/spec-kit.webp" alt="GitHub Spec Kit" height="22"></a>&nbsp;
  <a href="https://github.com/github/spec-kit">Spec Kit</a>&nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://openspec.dev/"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/frameworks/openspec-dark.svg"><img src="assets/frameworks/openspec-light.svg" alt="OpenSpec" height="22"></picture></a>&nbsp;
  <a href="https://openspec.dev/">OpenSpec</a>&nbsp;&nbsp;·&nbsp;&nbsp;
  <a href="https://daringfireball.net/projects/markdown/"><picture><source media="(prefers-color-scheme: dark)" srcset="assets/frameworks/markdown-dark.svg"><img src="assets/frameworks/markdown-light.svg" alt="Markdown" height="22"></picture></a>&nbsp;
  <a href="https://daringfireball.net/projects/markdown/">plain Markdown</a>
</p>

<p align="center">
  Reads specs written for Kiro, Spec Kit and OpenSpec, or in plain Markdown; <code>init --detect</code> finds
  each layout.
</p>

<p align="center">
  <a href="https://github.com/sponsors/awalsh128"><img src="https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor awalsh128"></a>
</p>

<p align="center">
  Kept up by one person.<br />
  If it saves you time, <a href="https://github.com/sponsors/awalsh128">sponsor it monthly</a> or
  <a href="https://github.com/sponsors/awalsh128?frequency=one-time">leave a small one-time tip</a>. Every bit
  helps.
</p>

> [!IMPORTANT] Spec Ledger is early and pre-release, used by its owner. It is not published to any registry,
> and Phase 1 has not been passed or approved. See the [design](docs/design.md), and the
> [proposal and roadmap](docs/history/proposal.md).

> [!NOTE] `check`, `search` and `report` need Docker running.

## How it works

```mermaid
flowchart TB
    you(("You"))

    subgraph ask["1 · Find where the spec is ambiguous"]
        direction LR
        spec["Markdown spec"] --> search["spec-ledger search"]
        search -->|"Agent CLI in Docker<br/>writes several versions"| candidates["Candidate<br/>implementations"]
        candidates -->|"inputs where<br/>they disagree"| page["Review page<br/>(local)"]
    end

    subgraph checkstage["2 · Check your code"]
        direction LR
        ledger["Ledger<br/>examples, invariants,<br/>decisions"] --> check["spec-ledger check"]
        code["Your code"] --> check
        check -->|"Docker, no network,<br/>through a language kit"| results["Evidence and<br/>failures file"]
    end

    subgraph show["3 · Show what holds"]
        direction LR
        report["spec-ledger report<br/>a status per clause"] --> editor["Your editor"]
        report --> ci["CI: GitHub Action"]
    end

    you -->|"pick the right output"| page
    page -->|"writes"| ledger
    results --> report
```

`search` samples candidate implementations of each clause bound to your code and finds the inputs where they
disagree. On the review page you pick the right output, and that answer is written to the ledger as an
example. `check` runs the ledger's examples and invariants against your own code in a container with no
network, and `report` gives each clause a status from that evidence and any open questions. The
[developer guide](docs/dev-guide.md) follows each step through the code.

## Quick Start

- **Try it**: the [walkthrough](demo/README.md) takes one small project from spec to answered question, with
  no agent and no sign-in. It links to the other demos.
- **Your own project**: the steps below, then the [user guide](docs/user-guide.md).
- **Why this and not unit tests, fuzzing or another tool**: the [FAQ](docs/faq.md).

To use it on your own project, install from source, then run the guided setup:

```sh
git clone https://github.com/awalsh128/spec-ledger.git
cd spec-ledger
uv sync
uv tool install --from . spec-ledger   # puts spec-ledger on your PATH; use 'spec-ledger[lsp]' for editor support
spec-ledger doctor                     # checks Python, git, Docker and each language's image; prints the fix for each failure
cd path/to/your/project
spec-ledger start                      # doctor, detected config, then a guided Set up page
```

`start --yes --json` runs the same setup without questions, for agents and CI. In GitHub Actions, the
[action](action/README.md) runs `check` and `report` and annotates the spec line of each failing clause; see
[Using it in CI](docs/user-guide.md#-using-it-in-ci).

To have a coding agent do the setup, point it at the [agent setup guide](docs/agent-setup.md);
[llms.txt](llms.txt) indexes the docs for agents.

## Requirements

Linux or macOS; on Windows, use [WSL](https://learn.microsoft.com/en-us/windows/wsl/). Python 3.12 or later,
[uv](https://docs.astral.sh/uv/) and git for the tool. Docker for `check`, `search` and `report`, and a
[Claude Code](https://code.claude.com/docs/en/overview) sign-in inside a container for `search`. GitHub
Copilot CLI or OpenAI Codex CLI can take its place, but neither is yet tried with a real account.

| Language   | Project needs                                                                               | Limits                                                                                                                                                                                                                                                                       |
| ---------- | ------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Python     | nothing beyond its sources                                                                  | importable functions, methods (`module:Class.method`) and async functions; no properties or nested classes                                                                                                                                                                   |
| TypeScript | Node 22 image, `package.json`                                                               | [erasable syntax](https://nodejs.org/api/typescript.html) only: no `enum`, `namespace` or parameter properties                                                                                                                                                               |
| Java       | [Gradle wrapper](https://docs.gradle.org/current/userguide/gradle_wrapper.html) (`gradlew`) | the build runs only through `gradlew`; without it the build step fails                                                                                                                                                                                                       |
| Kotlin     | [Gradle wrapper](https://docs.gradle.org/current/userguide/gradle_wrapper.html) (`gradlew`) | the build runs only through `gradlew`; without it the build step fails                                                                                                                                                                                                       |
| C++        | its sources, and a `CMakeLists.txt` in the top folder if it has one                         | built by [CMake](https://cmake.org/) with FetchContent libraries, or directly with [g++](https://gcc.gnu.org/) without one; no [Make](https://www.gnu.org/software/make/), [Meson](https://mesonbuild.com/), vcpkg or Conan yet; no `float`, `date` or `datetime` values yet |
| Go         | `go.mod` at the top of the project                                                          | built with [Go](https://go.dev/) 1.27; exported top-level functions only, not methods or generic functions; no [cgo](https://pkg.go.dev/cmd/cgo) or [workspaces](https://go.dev/ref/mod#workspaces)                                                                          |

Each limit is explained in the [user guide](docs/user-guide.md#what-can-be-bound).

## Usage

Run each command as `spec-ledger <command>` (or `uv run spec-ledger <command>` from the clone); `--help` on
any command lists its options.

### Commands

| Command        | Does                                                                                                 |
| -------------- | ---------------------------------------------------------------------------------------------------- |
| `read`         | Propose clauses from Markdown specs                                                                  |
| `start`        | Guided setup: doctor, detected configuration, then the Set up page; `--yes --json` for agents and CI |
| `doctor`       | Check this machine can run spec-ledger, and print the fix for each failure                           |
| `init`         | Write the configuration file; `--detect` proposes it from the folder's layout                        |
| `bind`         | Draft a binding from a function's signature                                                          |
| `binding-hash` | Print the value that confirms each binding                                                           |
| `check`        | Run the accepted examples and invariants against the code                                            |
| `search`       | Sample candidates and show where they disagree                                                       |
| `sign-in`      | Build the search agent's image and print the sign-in command for you to run                          |
| `report`       | Print the trust status of every clause                                                               |
| `review`       | Serve the review page on this machine                                                                |
| `lsp`          | Serve the language server for editors (needs the `lsp` extra); it only reads                         |

## Developing

The [developer guide](docs/dev-guide.md#6-tests) has the setup, the tests and how to change the code. Read
[AGENTS.md](AGENTS.md) before contributing.
