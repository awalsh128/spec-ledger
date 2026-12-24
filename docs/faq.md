# FAQ: why Spec Ledger, and not something else

Spec Ledger is early and pre-release (see the [user guide's limits](user-guide.md#-limits)). This page
compares it with tools you may already use or be considering. It describes the code on `main`. Where a
statement is our judgment rather than a fact about the code or another tool, it says so.

## The short answer

Spec Ledger reads a Markdown spec into clauses and reports, for each clause, how far your code is known to
honour it, and against which code. For Python, TypeScript, Java, Kotlin, C++ and Go, in our judgment no tool
we know of combines these four things:

- **A trust status per clause, tied to the spec text.** Each clause has one headline status, such as
  `example-verified` or `property-checked`, and its line names the code it was checked against. A clause's
  anchor hashes its text and headings.
- **Checks from examples and invariants that a person accepted, run in a sandbox.** Your code runs in a Docker
  container with no network, on a read-only copy of the source roots.
- **An ambiguity search that turns two readings into a question.** Several candidate implementations run on
  the same inputs. Where they disagree, you see the input and answer which output is right. Your answer
  becomes a decision, and for a pick, an example.
- **Drift detection.** Editing a clause's text makes its earlier evidence stop counting, and the status shows
  `source changed`. A clause that disappears from the spec shows `orphaned`.

Each piece has an equivalent somewhere else. The questions below say what each one does, and where you should
use it instead.

## What a status means

Each clause gets one headline status. It is the first of these that applies, in this order (from the status
table in `judging/status.py` and the report in `judging/report.py`):

| Status             | Meaning                                                                                  |
| ------------------ | ---------------------------------------------------------------------------------------- |
| `source changed`   | The clause's spec text changed since it was checked                                      |
| `failing`          | A check failed, or a failure is recorded in the failures file until it is cleared        |
| `ambiguous`        | The ambiguity search has an open question; the line still shows what the checks found    |
| `property-checked` | Its invariants passed on generated cases                                                 |
| `example-verified` | Its accepted examples passed                                                             |
| `human-confirmed`  | Its examples come from a person's answer, and no check has run against the current code  |
| `unchecked`        | Nothing has run, and the line says why (no binding, no Docker, not confirmed, and so on) |

A clause whose text is no longer in the spec shows `orphaned` instead, outside this order.

A passing result counts only while four things are unchanged: the code hash, a hash of the clause's records
(text, anchor, binding, accepted examples and invariants), the environment, and the oracle version. Each
status line names the code hash it was checked against. In our judgment, this is the part that most separates
it from a passing test suite: a green build does not say which code it ran against.

## Why not just write unit tests? I already have high coverage.

Keep them. Spec Ledger does not replace a test suite. A passing test says the code does what the test expects.
It does not say which spec clause the test is for, or whether the test came from the spec or from the code.
Coverage says which lines ran, not whether the result matches the spec.

Spec Ledger's examples are input and output pairs like unit tests, and they run against your real function.
What it adds is the link to the spec text and a status for each clause. A clause with no binding reads
`unchecked`, so a gap shows in the report instead of being silent.

|                                   | Unit tests               | Spec Ledger                                                              |
| --------------------------------- | ------------------------ | ------------------------------------------------------------------------ |
| Tied to spec text                 | By convention, if at all | Each clause has an anchor; an edit to its text shows as `source changed` |
| One status per spec clause        | No                       | Yes, with the code hash it was checked against                           |
| Finds where the spec is ambiguous | No                       | Yes, where independent candidates disagree                               |
| Where it runs                     | Your test runner         | A Docker container with no network                                       |

## How is it different from property-based testing (Hypothesis, QuickCheck)?

Property-based tools such as [Hypothesis](https://hypothesis.readthedocs.io/en/latest/) and
[QuickCheck](https://github.com/nick8325/quickcheck) generate many inputs for a property you wrote, and shrink
a failure to a small input. Spec Ledger's invariants work in a similar way. Each invariant is judged on
generated cases, a failing case is shrunk, the cases come from a seed so a run can be replayed, and each run
is repeated in reverse order to catch results that depend on earlier calls.

The differences matter:

- Spec Ledger evaluates up to 100 cases per invariant, or the whole domain when that is smaller. The domain
  comes from the binding's typed inputs, and only a closed set of value types is supported.
- An invariant is written as text in the ledger, in a small expression language that is parsed, not run as
  Python.
- A passing invariant gives `property-checked`, not proof. The status line says what was checked and against
  which code.
- Property tests live in your test suite and fail the build. Spec Ledger's invariants belong to a clause, and
  the clause's status is the result.

Use both. Write properties your team owns in your test framework. Use Spec Ledger when the property is a
clause of the spec.

|            | Property-based libraries                                               | Spec Ledger invariants                                             |
| ---------- | ---------------------------------------------------------------------- | ------------------------------------------------------------------ |
| Written as | Code in the test suite, in Python (Hypothesis) or Haskell (QuickCheck) | Text in the ledger file, tied to a clause                          |
| Inputs     | Strategies you describe                                                | Typed inputs from the binding, up to 100 cases or the whole domain |
| Failure    | Test failure with a shrunk input                                       | `failing` on the clause, recorded until it passes again            |

## How is it different from mutation testing (PIT, Stryker, mutmut)?

Mutation testers such as [PIT](https://pitest.org/), [Stryker](https://stryker-mutator.io/) and
[mutmut](https://github.com/boxed/mutmut) change your code, for example `<` becomes `<=`, and check whether
the tests fail. It measures your tests: how many of these faults they catch. Spec Ledger measures your code
against the spec.

Spec Ledger's candidates are implementations that a model writes for the same clause. They are not changes to
your code. A disagreement is not a bug report. It means the spec is ambiguous, or the agent guessed, and the
question is whether the spec or the code is right. Your answer is recorded as a decision.

|                  | Mutation testers                     | Spec Ledger                                                    |
| ---------------- | ------------------------------------ | -------------------------------------------------------------- |
| What changes     | Your code, one small fault at a time | Nothing in your code; candidates are written for the clause    |
| What it measures | Whether your tests catch the faults  | Whether your code matches the clause's examples and invariants |
| Output           | Mutation score; surviving mutants    | Status per clause; questions where candidates disagree         |

## How is it different from fuzz testing (AFL, libFuzzer, Atheris, Jazzer)?

Coverage-guided fuzzers such as [AFL++](https://aflplus.plus/),
[libFuzzer](https://llvm.org/docs/LibFuzzer.html), [Atheris](https://github.com/google/atheris) and
[Jazzer](https://github.com/CodeIntelligenceTesting/jazzer) mutate inputs toward new code paths and report
crashes, hangs and sanitizer errors. They need no spec, because no reading of a spec makes a crash correct.

Spec Ledger does not look for crashes in general. It finds answers that are wrong but do not crash, such as a
rounding rule applied the wrong way. It checks only the functions bound to clauses. A crash inside a bound
function shows as a failing or error result for that clause. Code outside a bound function is not checked.

Use a fuzzer to find crashes. Use Spec Ledger to find answers that disagree with the spec.

## How is it different from BDD and Gherkin (Cucumber, behave)?

BDD tools such as [Cucumber](https://cucumber.io/docs/gherkin/) and
[behave](https://behave.readthedocs.io/en/latest/) take scenarios written in the plain-language Gherkin
syntax, with Given/When/Then steps, and your team binds each step to code. The scenarios are your tests, and a
failed step fails the run.

Spec Ledger does not read Gherkin files. Phase 1 reads Markdown, and Gherkin is
[not part of Phase 1](design.md#scope); it may come later. Each clause is bound to one function, and the
status records whether the accepted examples passed against the current code. Use Cucumber or behave for
scenarios that describe a whole flow. Use Spec Ledger for clauses that say what one function returns.

## How does it relate to spec-driven development tools (Spec Kit, Kiro, OpenSpec)?

[GitHub Spec Kit](https://github.com/github/spec-kit), [Kiro](https://kiro.dev/docs/specs/) and
[OpenSpec](https://openspec.dev/docs) help you write the spec and plan the work with a coding agent. Spec
Ledger takes a finished spec and checks code against it. It does not write specs or drive an agent.

It reads Markdown files in the layouts these tools use. `spec-ledger init --detect` looks for Kiro's
`.kiro/specs/*/requirements.md`, Spec Kit's `specs/*/spec.md` and OpenSpec's `openspec/specs/**/spec.md`.
OpenSpec change proposals under `openspec/changes/` are not read, so a change is not proposed twice. The
[user guide](user-guide.md#-spec-kit-and-openspec) says how each file is read, and there is a demo for
[Kiro](../demo/kiro/README.md), [Spec Kit](../demo/spec-kit/README.md) and
[OpenSpec](../demo/openspec/README.md).

## Why not have an LLM or a code review check the code against the spec?

You can, and it is cheap. A model's review is an opinion. It does not rerun, nothing records what it looked
at, and it can miss what the agent that wrote the code missed.

In Spec Ledger, a model may propose clauses and candidate implementations. Only code decides a status. The
status is recorded with its code hash, and it changes only when the checks run again. In our judgment, a model
review and Spec Ledger work well together: the review finds candidates to look at, and the check records the
result.

## How is it different from formal verification (TLA+, Dafny) and design by contract?

Formal verification proves a property over all inputs, or checks a model of a system. It needs the code or
design written in a language or notation the tool accepts, plus proof effort. [Dafny](https://dafny.org/) is a
verification-aware language in which specifications are written next to the code.
[TLA+](https://lamport.org/tla/tla.html) is a language for modeling programs and systems, especially
concurrent and distributed ones, and its TLC model checker checks those models.

Design by contract puts preconditions, postconditions and invariants into the code and checks them when it
runs. Python's [icontract](https://github.com/parquery/icontract) provides this, with violation messages that
say which contract failed.

Spec Ledger is between the two. It does not prove anything, and it checks a finite set of examples and
generated cases. It does not ask you to put contracts in your code: its invariants live in the ledger, and the
function stays as it is. Use a proof tool when a property must hold for every input. Use Spec Ledger when you
want to know which spec clauses your code is known to honour.

## How is it different from requirements traceability tools?

Traceability tools link requirements to tests and code by hand, and show which requirement has a linked test.
[Doorstop](https://doorstop.readthedocs.io/) is an open-source example that keeps requirements as files in
version control.

A traceability link is a claim that someone made. Spec Ledger's link is a clause bound to a function, with
examples that ran, and the status says whether they passed against the current code. Its anchor catches a
changed clause text, but it cannot tell whether a binding points at the right function. Use traceability when
you need a record of who linked what. Use Spec Ledger when you need the link to be checked by running code.

## When should I not use Spec Ledger?

- **Your code is not in a supported language.** Spec Ledger supports Python, TypeScript, Java, Kotlin, C++ and
  Go, each with its own limits: TypeScript must be erasable syntax on Node 22; Java and Kotlin need the Gradle
  wrapper (`gradlew`); C++ is built by CMake, with libraries from FetchContent only, or compiled with g++ when
  the project has no CMake file, and Make, Meson, vcpkg and Conan are not supported yet; Go needs a `go.mod`
  and takes no methods or generic functions. See the [user guide's limits](user-guide.md#-limits).
- **The functions you need to check take values the binding cannot express.** A function that needs an object
  it cannot build from plain inputs, stored state, the clock, a file or a service needs a wrapper that takes
  those as inputs. Otherwise its clauses stay `unchecked`.
- **You want crashes found.** Use a fuzzer.
- **You cannot run Docker.** `check`, `search` and a current `report` need it.
- **You want a finished tool.** It is pre-release, not on a package registry, and has had no outside users
  yet. The live search has not been run end to end ([user guide](user-guide.md#the-live-sampler)).
- **You will accept examples without reading them.** Spec Ledger checks code against the examples a person
  accepted. It does not check that the person was right, and it cannot tell who wrote a record
  ([user guide](user-guide.md#-limits)).

## Can I use it alongside these tools?

Yes. They answer different questions, so one project can use several:

| Question                                                            | Tool                                      |
| ------------------------------------------------------------------- | ----------------------------------------- |
| Does the spec say what it means?                                    | Spec Kit, Kiro or OpenSpec to write it    |
| Does the code do what the spec says, and where is the spec unclear? | Spec Ledger                               |
| Are my unit tests strong enough?                                    | Mutation testing                          |
| Do my own properties hold?                                          | Property-based testing in your test suite |
| Does any input crash the code?                                      | Fuzzing                                   |

To set up a project, read the [user guide](user-guide.md) and the [Quick Start](../README.md#quick-start).
