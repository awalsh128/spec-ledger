> Note: The pipeline diagram lives in the original doc and is not in this export. The roadmap diagram here is
> a new one, not the original.

# Proposal: A spec language with ambiguity discovery and a trust ledger

Nov 26, 2026 · @Andrew Walsh

## Summary

We propose an open-source tool that turns the Markdown specs people already give coding agents into reviewed,
checkable ones: it finds where a spec is ambiguous, shows the ambiguity as concrete examples a person can
settle by picking an output, and records how much each clause can be trusted. In our judgment, spec-driven
development is now mainstream. Some tools already
[ask about ambiguity before code is written](#market-and-prior-art), but in the documentation we read, neither
Spec Kit's core commands nor Kiro describes a per-clause record of what was verified against which version of
the code. In our judgment it therefore stays hard to tell which parts were verified, which were guessed, and
which decisions the agent made silently.

The first release is a CLI and local review page, not a new language. It reads an existing spec, samples
candidate implementations, surfaces inputs on which they disagree, and writes the user's answers as examples
and decision records to a ledger file beside the spec. A trust report then shows which clauses are backed by
passing examples, property checks, or nothing. A purpose-built spec format and a back end for another
language, such as C or Rust, come later, only if usage shows that Markdown is not enough.

The decision we need: approve a 6-week prototype (Phase 1 in the roadmap) to test one claim, that people will
resolve agent ambiguities through examples faster and more completely than from the list an agent gives when a
plain prompt asks it for ambiguities. The share of questions that people judge real decides whether Phase 1
passed, and a small timed comparison with that plain prompt supports it. The owner will be the first tester.
Other testers will be drawn from the people interviewed; their names and the date of first access were
deferred by the owner on 2026-12-01 ([issue 6](https://github.com/awalsh128/spec-ledger/issues/6)), and the
proposed default is not yet accepted.

## Problem

In our judgment, agents now write most of the code, so the human job has shifted from writing logic to
deciding whether it is right, and the tools for that decision have not kept up. Researchers studying agentic
engineering note that
[review capacity and system stability degrade as agents produce more code](https://arxiv.org/pdf/2608.25202),
which is the pressure spec-driven development was meant to relieve.

Specs help, but in our judgment three gaps remain:

1. **Ambiguity can stay invisible.** A spec like "coupons apply on top of the gold discount" has at least two
   valid readings (add the percentages or compound them). Unless a clarification step catches it, the agent
   picks one silently, and the reviewer sees only code that looks plausible.
2. **Verification is unlabeled.** A clause might be covered by tests, by a property check, by a proof, or by
   nothing. In the [documentation we read](clarification-features.md) for the core of Spec Kit and Kiro, we
   found nothing that records this per clause against a version of the code. In our judgment, confidence then
   rests on feeling.
3. **Decisions lose their detail.** A question resolved in ordinary chat lives in a transcript, so the next
   agent session can reopen it. The [clarification steps of Spec Kit and Kiro](clarification-features.md)
   write answers into the spec, but in what we read neither keeps the rejected reading together with an input
   that told the readings apart, and no page describes an answer becoming a check directly.

Research on the first gap is encouraging and has begun to reach products.
[One prototype](https://www.arxiv.org/pdf/2508.14114) suggests specific inputs on which a task specification
may be ambiguous and asks for limited human feedback, on the premise that a good programmer would ask
clarifying questions before writing code. Another
[measured that ambiguous task descriptions reduced model performance by about 20%](https://arxiv.org/pdf/2505.07270v1).
Since May 2026, Kiro's requirements analysis has
[sampled several formal readings of a requirement, compared them and asked which was meant](https://kiro.dev/blog/deep-spec-analysis/),
and Spec Kit has a
[clarify command](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md) that asks about
underspecified areas. In our judgment the open part is narrower: finding disagreements by running code, and
keeping the answers where they are reviewed and tied to evidence.

## Market and prior art

In our judgment from the sources below, every ingredient of this idea exists somewhere, and Spec Kit and Kiro
already combine some: they ask about ambiguity and write the answer into the spec. As far as we found, neither
of the two tools whose documentation we read combines all of them; we did not search the market for others.
Spec-driven tooling is large and fast-growing, formal verification of generated code is advancing, and
ambiguity detection is an active research area. In what we read, neither Spec Kit's core commands nor Kiro
keeps a per-clause trust status tied to a version of the code, though
[community extensions of Spec Kit](clarification-features.md#5-checks-and-verification-status) write coverage
and decision records. We read the two tools' documentation on 2026-11-28 through a fetch tool that passes
pages through a small model, and rechecked the main quotes against the downloaded pages; the
[findings](clarification-features.md) grade each claim. Spec Kit's clarify command was later run in our
[trial](side-by-side-results.md). Kiro has not been run.

| Player                                                     | Category                        | What it does today                                                                                                                                                                                                                                                                                                                                                                       | What it lacks for this idea                                                                                                                                                     |
| ---------------------------------------------------------- | ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [GitHub Spec Kit](https://github.com/github/spec-kit)      | Open-source spec-first toolkit  | Specify, plan, and task phases that drive coding agents; an optional [clarify command](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md) asks up to 5 questions, one at a time, and writes each question and answer into the spec; [152.6k GitHub stars when read on 2026-11-28](https://github.com/github/spec-kit)                                           | Specs are prose; in the core commands we read, no instruction to find disagreements by running code, and no per-clause pass status tied to a code version                       |
| [Kiro (AWS)](https://kiro.dev/docs/specs/)                 | Spec-driven IDE                 | Requirements in EARS notation, a design doc, and a task list per spec; optional [requirements analysis](https://kiro.dev/docs/specs/analyze-requirements/) that [compares formal readings](https://kiro.dev/blog/deep-spec-analysis/) and asks questions with suggested fixes; optional [property-based tests](https://kiro.dev/docs/specs/correctness/) run against the code in the IDE | In the pages we read, readings are compared as logic, not by running code; no log of questions and answers, and no per-clause pass result tied to a code version, is documented |
| [Tessl](https://codemyspec.com/blog/tessl-review)          | Spec-as-source platform         | Pursues specs as the primary artifact with disposable code; [raised $125 million](https://fortune.com/2024/11/14/tessl-funding-ai-software-development-platform/)                                                                                                                                                                                                                        | Reviewers call it the [most ambitious and least proven](https://codemyspec.com/blog/tessl-review) vision; commercial, with higher lock-in                                       |
| [Vericoding research](https://arxiv.org/abs/2509.22908v1)  | Verified code from formal specs | Off-the-shelf LLMs reach 27% in Lean, 44% in Verus/Rust, and 82% in Dafny on a 12,504-spec benchmark                                                                                                                                                                                                                                                                                     | Requires specs written in a formal language, which most teams will not write                                                                                                    |
| [ARHF](https://www.arxiv.org/pdf/2508.14114)               | Ambiguity research prototype    | Proposes inputs where a spec is ambiguous and seeks limited human feedback                                                                                                                                                                                                                                                                                                               | A research prototype; answers are not stored in a spec or tied to evidence                                                                                                      |
| [ClarifyGPT](https://ar5iv.labs.arxiv.org/html/2310.10996) | Ambiguity research              | Detects ambiguity by checking consistency across generated code, then asks clarifying questions                                                                                                                                                                                                                                                                                          | Operates on single prompts, not on a maintained spec                                                                                                                            |

**What still differs, in our judgment.** In the documentation we read, we found none of these in Spec Kit's
core commands or in Kiro:

- Finding ambiguity by running candidate implementations, and showing one literal input with the outputs they
  computed.
- Keeping each answer with that input and the rejected outputs, as an example that is run against the code,
  with answers meant to come only from a person. In our design this is a speed bump: an agent with a shell on
  the same machine could still drive the page or edit the files. Kiro's post describes
  [letting a model critic choose](https://kiro.dev/blog/deep-spec-analysis/).
- A trust status on every clause that names its evidence tier and the code it was checked against.

Not finding a feature does not show it is absent: Kiro has not been run, Spec Kit's clarify command was run
only to compare the questions it asks, and Tessl was not examined for this. We recall, but have not confirmed,
that Kiro's IDE records a status for each property test against its task; check this in the product before any
public claim. Whether these differences justify a separate tool is not shown. In the one
[judged result of our trial](side-by-side-results.md#what-the-owner-judged), on one small demo spec, the first
difference gained no support: comparing implementations raised 2 findings, and the 1 judged worth asking was
about a point both other methods also raised. Phase 1 tests whether people answer such questions and find them
real.

Thoughtworks' Birgitta Böckeler
[separates three levels](https://www.martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html): spec-first,
spec-anchored, and spec-as-source, where only the spec is edited by humans. InfoWorld's review of four tools
says it is
[not sure any current tool implements spec-as-source](https://infoworld.com/article/4171332/four-cutting-edge-tools-for-spec-driven-development.html).
This proposal targets the step that makes the higher levels credible: knowing, per clause, why the spec can be
trusted.

Adoption is already broad. A recent study found
[spec files in over 73,000 public GitHub repositories](https://arxiv.org/pdf/2608.25202), almost all first
committed in 2025. In our judgment that is the install base for a tool that works on existing Markdown specs,
and it is why the first release should not ask anyone to learn a new syntax.

## Product

The product is a review loop for agent-built software: the agent proposes, the tool shows where the spec is
underdetermined, and the person answers in examples. The target user is an engineer or tech lead already
running a spec-driven workflow with a coding agent, who is reviewing more generated code than they can read.

**The core loop**

1. **Read the spec.** Ingest existing Markdown specs and split them into clauses. Reading Gherkin files comes
   later if at all.
2. **Find ambiguity.** Generate several plausible implementations of each bound function (one function binding
   and every clause that uses it) through the user's agent CLI (one of a fixed list), which runs in its own
   container. Run them on sampled inputs in a second container and keep the inputs where they disagree.
3. **Ask in examples.** Show each disagreement on the review page as one concrete input with the competing
   outputs side by side, without saying which the repository code follows. The person picks one, describes a
   third behavior, says either is fine, says it is not a real question or says the spec already says which is
   right. Where several clauses share the function, the person also confirms which one the question belongs
   to. There is no command-line way to answer.
4. **Write it back.** A picked or described behavior, or one the spec already states, becomes an example and a
   decision record; "either is fine" and "not a real question" become a decision record only. Examples and
   decision records go to a ledger file beside the spec, so the answer is kept. "Either is fine" and "not a
   real question" suppress later disagreements only where the shown output pattern also matches: the same
   fields differ by the same numeric amounts and other values are identical. An unanswered question stays open
   until a new search completes; one the records have settled is listed and no longer marks the clause
   ambiguous. The tool never edits the Markdown.
5. **Show the ledger.** Every clause displays how it is known to hold: source changed, failing, ambiguous,
   property-checked, example-verified, human-confirmed or unchecked, with the evidence tier and a hash of the
   repository code it was checked against, or the words "not checked". A failing clause stays failing until
   each check that failed passes, under the rules in the data model below, and each deleted one is confirmed
   on the review page as meant to go.

**Positioning.** Not another spec generator. The tool sits beside Spec Kit, Kiro, or any agent workflow and is
meant to answer one question that, in what we read, those tools leave largely open: which parts of this spec
do we actually know are right? Kiro already asks which of two readings was meant, so the one memorable output
has to be more concrete: a screen showing one input on which two candidate implementations sampled from your
spec computed different results.

**Open-source strategy.** Release under a permissive license, with the spec file format and the decision log
as plain, documented files so any agent can read them. Start with a CLI and a local review page, integrate
with the agents people already use, and keep the file format stable before adding features. Hosted team
features, such as shared ledgers and CI gates, are a later option and not part of this proposal.

**Why not a new language first.** In our judgment, new languages rarely get adopted, and the value here
appears before any syntax is needed. If users outgrow Markdown, the demand will show which constructs to
formalize, and the structured data model in the next section is designed so that step is a migration, not a
rewrite.

## Technical design

The system pairs a deterministic oracle with nondeterministic synthesis, and all trust comes from the oracle.
The spec is lowered to a typed model, which in Phase 1 is the records in the ledger with their bindings; from
it the tool generates checks by fixed rules, with recorded seeds that vary between repeats, and only those
checks decide whether code is verified.

&#91;embedded content: pipeline · 6 components, 1 feedback loop\]

The oracle is the only component that decides what counts as verified, and in Phase 1 it can mark only code in
the user's repository. Candidates sampled by the ambiguity engine are used to find disagreements and never
count as evidence. A person's answers flow into the ledger file as examples.

### Data model

Only four record types are written by humans: clauses, examples, invariants, and decisions. They live in one
versioned ledger file beside each spec. Two other files are kept: a configuration file naming the specs and
source roots, and the failures file, which is machine-written, committed beside the ledger and holds each
recorded failure until it is cleared. Everything else is machine-written and disposable, though a rebuilt
search may find different disagreements and the log used for measurement cannot be rebuilt.

A clause that can be run also carries a binding: the function it describes, with that function's input and
output types, input domain and valid errors. The tool drafts it and a person confirms it. Each clause also
keeps an anchor to its Markdown text, an example may expect an error instead of outputs, and a decision
records which kind of answer was given. The [Phase 1 design](design.md#record-formats) gives the formats.

```yaml
# shortened sample: hashes are cut short and some fields omitted
# which field names are provisional is listed in design.md
version: 1

clauses:
  - id: c2
    text: Gold members get 10% off, and coupons apply on top.
    anchor: { file: pricing.md, headings: [Pricing], hash: 4be1 }
    binding: # shortened: domain and errors omitted; see design.md
      call: pricing:price
      inputs: { tier: enum, subtotal: decimal, coupon_pct: int }
      outputs: { total: decimal, discount: decimal }
  - id: c4
    text: A discount is never negative and never exceeds the subtotal.
    anchor: { file: pricing.md, headings: [Pricing], hash: 9ab2 }
    binding: c2 # shares c2's function

examples:
  - id: e1
    clause: c2
    given: { tier: gold, subtotal: 200.00, coupon_pct: 20 }
    expect: { total: 144.00, discount: 56.00 }
    source: decision:d1 # human | decision:<id> | generated

invariants:
  - id: i1
    clause: c4
    text: discount >= 0 and discount <= subtotal

decisions:
  - id: d1
    clause: c2
    outcome: picked # picked | either | not_real | in_spec
    question: How do the gold discount and a coupon combine?
    chosen: compound
    rejected: [additive]
    witness: e1 # the input that told the readings apart
    readings: # every output shown, including the rejected ones
      - { name: compound, output: { total: 144.00, discount: 56.00 } }
      - { name: additive, output: { total: 140.00, discount: 60.00 } }
    by: user
    at: 2026-11-26
```

The working state is machine-written and disposable. This sample is shortened and illustrative, and its clause
`c1`, about coupon expiry, is not in the ledger sample above:

```yaml
ambiguities:
  - clause: c1 # suggested; the person confirms it when answering
    witness: { coupon_expires: 2026-11-30, applied_at: "2026-11-30T23:30-08:00" }
    readings:
      - { name: customer-local, output: { discount: 20.00 } }
      - { name: server-utc, output: { discount: 0.00 } }
    impact: 3 # count of differing sampled inputs; ranking uses it as a share of probes

evidence:
  - clause: c2
    kind: examples # examples | property
    result: pass
    detail: 4/4
    code_hash: 9f3a1c # the code this was checked against
    check_hash: 71d0e4 # the clause, anchor, binding, examples and invariants used
    env_hash: c52b9a # the container image and installed packages
    oracle_version: 0.1.0
```

The trust status of a clause is computed, never stored. The first that applies is shown: source changed (the
Markdown no longer matches the clause; the headline for a clause that has lost its text altogether is not yet
decided), failing, ambiguous, property-checked, example-verified, human-confirmed (a decision that picked a
behavior, or said the spec already states it, whose example is still accepted, ticked again if the clause's
text changed, with no recorded evidence) and unchecked. Only the oracle's results produce the two verified
statuses, property-checked and example-verified, and property-checked needs, for each invariant, at least 100
evaluated cases or every input of a domain smaller than 100, each one evaluated, with every accepted example
passing too. Property-checked needs at least one invariant, and example-verified needs at least one accepted
example, with all of them passing. The 100 here and the twenty runs below are the owner's choices, recorded in
the [design's decisions table](design.md#owner-decisions).

Evidence of a pass counts only while all four of its keys match, so when the code, the clause's text, anchor,
binding, accepted examples or invariants, the environment or the oracle changes, the pass stops counting:
unless a status listed earlier applies, the clause reads unchecked, with the evidence shown as out of date,
until it is rechecked. `code_hash` covers every file under the configured source roots and the dependency
files.

A failure does not drop away when something changes: the clause stays failing until each check that failed
passes or, where one has been deleted, the person confirms on the review page that it was meant to go.
Removing the clause does not hide the failure: the report lists it and exits non-zero until the person
confirms. A clause whose Markdown has changed reads "source changed", and a recorded failure stays visible
there too, with a non-zero exit. A clause that has lost its text altogether is treated like a removed one.

Clearing a failure takes more than any passing run. Nothing clears while the clause's text has changed, or
from a run that started before the failure was recorded. A property failure needs its failing cases replayed
and a full property pass, a flaky check needs twenty passing runs in a row, and a changed binding on a failing
clause needs the person's confirmation. The id of a check is never reused; the failures file marks a name
deleted once a run sees it gone, and a deletion and re-adding between runs is not seen. A pass on uncommitted
code can clear a failure.

An empty expected result is a record error. Each status shows each domain's size and the output fields no
example checks (as a count or by name is not yet decided), and a verified status also says where its records
came from and that authorship is not established. None of this stops a weak invariant.

### Ambiguity engine

1. Sample several candidate implementations of each bound function through the user's agent CLI (one of a
   fixed list), varying prompts, so the spread reflects the spec's slack. The CLI runs in a container without
   the repository. Temperature is not assumed to be adjustable by this route. In our judgment, unchecked, the
   CLI adds its own instructions, which the tool cannot see, so candidates may share more habits than
   independent samples would.
2. Build probe inputs from the existing examples, boundary values, and property-based generators.
3. Run every candidate on every probe and group candidates by identical output. More than one group on any
   probe means the function is ambiguous there.
4. Shrink each disagreement to a small witness input, then rank by impact (the share of probes that disagree,
   shown with the count).
5. Show the top witness as a question. The answer is recorded, and the engine regroups the candidates for the
   affected function only. It samples again when the person asks.

This follows the approach in the research above, where
[ambiguity is estimated from semantic discrepancies among sampled programs](https://arxiv.org/pdf/2505.07270v1),
and adds the persistent record and ranking that make it usable as a workflow.

### Verification layer

The oracle is generated from the model without an LLM: an executable harness that runs every example a person
has written or accepted and fuzzes every invariant. Phase 1 has two evidence tiers, in rising strength:
examples pass, and property checks pass over a stated number of cases: at least 100, or every input of a
smaller domain. Bounded model checking and proof come later if at all.

The synthesizer must not edit the oracle or the spec. Verification benchmarks already document this failure: a
DafnyBench analysis lists
[cheats such as modifying the formal specification or using assume false](https://dash.harvard.edu/bitstreams/99a732be-3386-4456-bfb9-3553eef12369/download).
Phase 1 therefore runs candidates and repository code in a container with no network and no access to the
ledger or failures file, and records the code hash it checked. Code that runs there can still misreport its
own outputs.

The agent CLI used for sampling runs in a separate container that has network access but holds neither the
repository nor the ledger. Phase 1 cannot stop an agent running with the user's permissions from editing the
spec, the ledger or the failures file: the report flags uncommitted changes to them and to the configuration,
and committed changes rely on pull request review. Continuous integration uses `report --fresh`, which ignores
stored evidence. The [Phase 1 design](design.md#keeping-the-synthesizer-out) lists what is prevented, what is
only detected and what is neither.

### Targets

Phase 1 supports Python only: the tool is written in Python, checks Python functions in the user's repository
and samples candidates in Python. It checks importable functions (since 2026-12-17 also methods and async
functions) whose inputs and outputs use a closed set of value types; other code needs a wrapper function in
the repository. Teams whose agent writes another language are outside the Phase 1 test. The intermediate model
keeps a second goal open: lowering to a restricted C subset or to a verified language later. C offers mature
checking (sanitizers, fuzzers, CBMC, Frama-C, KLEE) and a stable ABI, but in our judgment silent undefined
behavior makes it risky without those tools. Rust with Verus and Dafny are the alternatives; Dafny is where
[LLMs currently do best at generating verified code, at 82%](https://arxiv.org/abs/2509.22908v1). The choice
is deferred until Phase 3, when real usage shows which targets matter.

### Reproducibility and provenance

Phase 1 does not generate, pin or regenerate the user's code. Sampled candidates are cached with their
sampling settings and used only to find disagreements. Evidence names a hash of the repository code it was
checked against, and each clause's binding links it to the function that implements it, so a failing example
points back to a clause of the spec instead of a code line.

## Roadmap

Phase 1 is the only commitment this proposal requests: six weeks to learn whether people answer ambiguity
questions in examples and find them real. The throwaway test starts those weeks, with the interviews running
alongside it (Q-122, in the design), and the interviews' length is not estimated.

This roadmap was drawn on 2026-11-28 in place of the original diagram. Its week ranges, contents beyond what
this proposal already stated and gate thresholds are the owner's choices from values we proposed; they rest on
judgment, not measurement.

```mermaid
flowchart LR
  P1["Phase 1, weeks 1-6<br/>find and record ambiguity"] --> G1{"Gate 1<br/>questions judged real"}
  G1 --> P2["Phase 2, weeks 7-14<br/>daily use"]
  P2 --> G2{"Gate 2<br/>still using it"}
  G2 --> P3["Phase 3, unscheduled<br/>targets, if usage asks"]
```

| Phase                        | Weeks                             | Contents                                                                                                                                                                                        | Gate to leave                                                                                                     |
| ---------------------------- | --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| 1: find and record ambiguity | 1 to 6                            | A throwaway test in weeks 1 and 2, then the [Phase 1 design](design.md)                                                                                                                         | Gate 1: at least 50% of answered questions judged real, from at least 6 testers and 60 answers on their own specs |
| 2: daily use                 | 7 to 14                           | Fix the top setup and noise problems, fit Spec Kit layouts and edit invariants and examples on the review page. Python only. Contents are confirmed at Gate 1 against where testers dropped off | Gate 2: at least 5 outside users who answer, check or search 28 or more days after first use                      |
| 3: targets                   | Not scheduled until Gate 2 passes | Choose a lowering target and a spec format, only if usage asks                                                                                                                                  | None                                                                                                              |

Development of the tool will use an AI workflow for code generation. In our judgment this changes none of the
weeks, contents or gates above: no time saved has been measured, and finding testers, collecting their answers
and watching four weeks of use are not shortened by writing code faster. Agents may write the oracle's code,
but the owner approves its tests before agents code against them, agents must not edit those tests while
coding, and the owner reviews changes to the judge and status rules. On 2026-12-04 the owner chose not to
block such edits and to detect them instead, by a hash of the approved files compared at each pull request and
by review (Q-138 and Q-139, in the design).

**Before the build.** Eight target users who each share a spec are asked for a recent case where an agent's
silent reading cost them, and the clauses in their specs that the tool can handle are counted; anyone who
cannot share a spec is replaced. Work continues if at least 5 of the 8 describe such a case from the last 3
months that cost at least an hour of rework or reached merged code, and the median participant has at least a
third of their clauses handled without a wrapper. Every clause is in that count, and only existing importable
functions are handled. The interview guide, kept outside the repository, gives the steps.

On 2026-11-30 the owner chose how to recruit them (Q-113 to Q-119 and F-2 to F-5 in the
[design's decisions table](design.md#owner-decisions)). Direct messages to people the owner knows, and their
referrals, come first; authors of public spec files are added if fewer than 8 people have passed screening by
2026-12-18. No incentive is offered. Invitations go out from 2026-12-07, with the aim of finishing the
interviews by 2027-01-22. A participant must both write specs in files and have more agent-written code than
they can read. The longer invitation asks for a readable copy of the files without requiring one, and both
invitations say that notes and files stay private and anything written up from them is only unnamed counts and
percentages. Someone who only shows the files on screen counts if every clause can be counted while they are
visible. Both invitations say that it ends there for someone who cannot show the files, who is not
interviewed. The recruiting plan, kept outside the repository, gives the messages, screening and tracking.
Nothing has been sent.

The interviews share nothing from this proposal or the design. A prompt asking an agent for ambiguities, Spec
Kit's clarify command and a hand-run comparison of candidates have been tried on four public specs
([trial plan](side-by-side-trial.md), [results](side-by-side-results.md)). The owner judged the sample from
one, a small demo spec: 8 of the prompt's 13 judged findings were worth asking, against 1 of the comparison's
2 and 2 of the 5 from Spec Kit's command, and the comparison added none of its own. One of those marks was
given after the results by method had been shown. The other three specs are not scored. In our judgment one
spec cannot show which method is better, and nothing judged so far shows that comparing implementations finds
what a prompt misses. The [Spec Kit and Kiro clarification docs have been read](clarification-features.md).
The owner then chose the plain prompt as the comparison baseline. The owner will be the first tester. Other
testers are drawn from the people interviewed. Their names and the date of their first access were deferred by
the owner on 2026-12-01 ([issue 6](https://github.com/awalsh128/spec-ledger/issues/6)); neither is supplied
yet. The throwaway test starts first and the six weeks start with it, with the interviews alongside (Q-122, in
the design). The same people may take part in the throwaway test (the early look at the questions), Gate 1 and
the comparison.

**Deferred on 2026-12-03.** The owner deferred all interview work, recruiting and tester naming, so the
invitation dates above no longer stand, and started building a prototype with full tests ahead of the
interview bar (D-52, in the design). Public spec files may be used in its tests. The prototype is not Phase 1
passed or approved: its gates still need users.

**Weeks 1 and 2.** A throwaway test checks the container sign-in, uses hand-written bindings, samples
candidates, runs probes in a container with no network and shows printed disagreements to named users. Work
continues if at least 3 users judge at least 20 disagreements and half or more are worth asking. This is the
early look at whether the questions are worth asking. Each build step is then estimated and the build order
set.

**Gate 1.** Phase 1 passes or fails on the share of answered questions judged real: the person picked a
reading or described a third behavior. "Either is fine", "not a real question" and "the spec already says
this" are each reported on their own, are not counted as real and stay in the total.

Answers on the prepared comparison specs do not count. No one working on the tool counts, no tester supplies
more than a third of counted answers, with that tester's latest answers dropped first, and a tester with fewer
than five answers counts toward neither the six testers nor the 60 answers. Skips, every started install and
where it stopped, time to the first real question against a target of 30 minutes including the image build and
sampling, and whether a tester runs a second search unasked are reported beside the share without changing the
gate.

**Comparison.** A small comparison with a plain prompt, which asks an agent to list a spec's ambiguities,
supports that result. Six testers review specs both ways, timed, and it passes if at least four resolve more
of the listed ambiguities and use fewer review minutes per resolved one with the tool. Setup and sampling time
are reported apart; total and attended time on testers' own specs are reported too. Each resolution is
recorded in one written sentence in both arms. The comparison specs are shown to no tester beforehand, each
tester does the comparison before using the tool on their own specs, and results are split by earlier
exposure. The sample is small, so the result is a signal, not proof. If Gate 1 passes and the comparison
fails, Phase 2 may start and the speed claim is reported as unsupported.

**Gate 2.** The count of at least 5 is reported against all who started and all who reached a first question.
An outside user is anyone not working on the tool, recruited or not, and only actions a person starts count.

Each gate tests real use rather than a build milestone, so a phase starts only if the previous one showed that
people want it. The week ranges and gate thresholds the owner chose are starting values, to be refined at the
first review.

## Risks and open questions

In our judgment, the largest risk is that ambiguity questions turn out to be noisy, so users stop answering
them; the prototype exists to test that first.

| Risk                             | Why it matters                                                                    | Mitigation                                                                                                                                                                                                                                                         |
| -------------------------------- | --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Question fatigue                 | Too many or trivial questions will be ignored                                     | Rank by impact, batch near-duplicates, cap questions per session                                                                                                                                                                                                   |
| Spec grows into code             | Examples and invariants can swell until the spec is as hard to review as the code | Keep the model to four record types; review by examples, not by logic                                                                                                                                                                                              |
| Overclaiming trust               | In our judgment, a ledger that says verified when it is not is worse than none    | Name the evidence tier and the code hash on every status, or say "not checked"; show domain sizes and unchecked fields; never show a bare checkmark                                                                                                                |
| Agent games the checks           | Models can weaken specs or oracles to pass                                        | Run code in a container without the ledger or failures file; flag uncommitted spec, ledger, failures file and configuration changes; review committed ones in pull requests; say that record authorship is not established; rerun checks in continuous integration |
| Incumbents already do part of it | Spec Kit and Kiro ship clarification steps, and either could add the rest         | Stay format-neutral and open so the ledger works across them; Spec Kit's clarify command was tried beside our method before the build ([results](side-by-side-results.md))                                                                                         |
| Nondeterminism                   | Sampled candidates can vary between runs                                          | Cache sampled candidates; record the sampling settings the tool sets and the agent CLI reports                                                                                                                                                                     |
| Limits of examples               | Performance, UX feel, and integration quirks do not fit examples                  | Out of scope for the first release; state it plainly in the docs                                                                                                                                                                                                   |

Open questions for the first review, each judged by what it means for adoption:

| Question                                        | Adoption stake                                                                                                                                                                 | How Phase 1 answers it                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Who tests beyond the owner, and from when?      | Gate 1 needs at least 6 testers, and the early look needs 3 users. Without them "not passed" cannot tell a weak product from missing testers.                                  | The owner is the first tester, and others are drawn from interviewees. Names and the first-access date are deferred; the proposed default and deadline (2026-12-11) are in [issue 6](https://github.com/awalsh128/spec-ledger/issues/6).                                                                                                                                                                                                          |
| What counts as a question worth asking?         | The largest risk. If the first questions feel trivial, users will drop the tool in their first session, so first-run quality sets retention.                                   | Interview target users before the build, run the throwaway test in weeks 1 and 2 and measure the share of questions people judge real (Gate 1); show only the top three on first run.                                                                                                                                                                                                                                                             |
| How fast does the first useful question appear? | A tool that needs setup before it shows value loses people before they see it. Time to the first real ambiguity on their own spec is the activation moment.                    | Record time from install to the first question the person confirms as real, against a target of 30 minutes including the image build and sampling, and where each started install stopped.                                                                                                                                                                                                                                                        |
| Will anyone act on the ledger?                  | A trust status nobody consults is dead weight. It has to change a behavior, such as what gets reviewed or what a CI check blocks.                                              | Ask testers whether the ledger changed what they reviewed or merged.                                                                                                                                                                                                                                                                                                                                                                              |
| Which agent integration comes first?            | Users will not leave the agent they already use, so a tool that needs a new workflow is abandoned. Spec Kit's file layout has the widest reach among the tools reviewed above. | Phase 1 reads generic Markdown and is to be tried on Spec Kit-style files first; their layout has not been checked against the reader's rules. Fitting Spec Kit layouts is Phase 2 work. Work with Claude Code and Cursor through plain files, with no plugin. Sampling drives an agent CLI in a container: Claude Code first, then GitHub Copilot CLI, which is not yet tried with a real account, and OpenAI Codex CLI, which is not built yet. |
| Repo or separate store for the decision log?    | Decisions in the repo are reviewed in pull requests and survive tool churn. A separate store adds an account and a service to trust.                                           | Plain files in the repo by default, with no account.                                                                                                                                                                                                                                                                                                                                                                                              |
| Solo engineer or team?                          | Solo use spreads by word of mouth but is easy to drop. Teams need shared ledgers, which raises setup cost before any value is shown.                                           | Start solo and local; note whether users ask for sharing unprompted.                                                                                                                                                                                                                                                                                                                                                                              |

The first two rows carry the most adoption risk. The first is looked at early, in the interviews before the
build and in the throwaway test. The second, time to the first real question, is measured once testers answer
questions. The stakes column is our judgment, not measured data, and Phase 1 is designed to test it.
