> Note: Diagrams (pipeline and roadmap) live in the original doc and are not in this export.

# Proposal: A spec language with ambiguity discovery and a trust ledger

Nov 26, 2026 · @Andrew Walsh

## Summary

We propose an open-source tool that turns the Markdown specs people already give coding agents into reviewed, checkable ones: it finds where a spec is ambiguous, shows the ambiguity as concrete examples a person can settle with one click, and records how much each clause can be trusted. Spec-driven development is now mainstream, but current tools treat the spec as prose an agent reads, so nobody can tell which parts were verified, which were guessed, and which decisions the agent made silently.

The first release is a CLI and local review page, not a new language. It reads an existing spec, samples candidate implementations, surfaces inputs on which they disagree, and writes the user's answers back as examples and decision records. A trust report then shows which clauses are backed by passing examples, property checks, or nothing. A purpose-built spec format and a C or Rust back end come later, only if usage shows that Markdown is not enough.

The decision we need: approve a 6-week prototype (Phase 1 in the roadmap) to test one claim, that people will resolve agent ambiguities through examples faster and more completely than through prose review.

## Problem

Agents now write most of the code, so the human job has shifted from writing logic to deciding whether it is right, and the tools for that decision have not kept up. Researchers studying agentic engineering note that [review capacity and system stability degrade as agents produce more code](https://arxiv.org/pdf/2608.25202), which is the pressure spec-driven development was meant to relieve.

Specs help, but three gaps remain:

1. **Ambiguity is invisible.** A spec like "coupons apply on top of the gold discount" has at least two valid readings (add the percentages or compound them). The agent picks one silently, and the reviewer sees only code that looks plausible.
2. **Verification is unlabeled.** A clause might be covered by tests, by a property check, by a proof, or by nothing. Markdown specs carry no record of which, so confidence is a feeling rather than a fact.
3. **Decisions are lost.** When a person does resolve a question in chat, the answer lives in a transcript, not in the spec, so the next agent session can reopen it.

Research on the first gap is encouraging but not yet productized. [One prototype](https://www.arxiv.org/pdf/2508.14114) suggests specific inputs on which a task specification may be ambiguous and asks for limited human feedback, on the premise that a good programmer would ask clarifying questions before writing code. Another [measured that ambiguous task descriptions reduced model performance by about 20%](https://arxiv.org/pdf/2505.07270v1). The gap is in the workflow around that idea: a place where the answers are kept, reviewed, and tied to evidence.

## Market and prior art

Every ingredient of this idea exists somewhere, but no product combines them. Spec-driven tooling is large and fast-growing, formal verification of generated code is advancing, and ambiguity detection is an active research area; none of them keeps a per-clause trust record or a durable log of resolved decisions.

| Player | Category | What it does today | What it lacks for this idea |
| --- | --- | --- | --- |
| [GitHub Spec Kit](https://github.blog/ai-and-ml/github-copilot/spec-driven-development-with-ai-get-started-with-a-new-open-source-toolkit/) | Open-source spec-first toolkit | Specify, plan, and task phases that drive Copilot, Claude Code, and Gemini CLI; [over 115,000 GitHub stars by June 2026](https://ssojet.com/blog/best-spec-driven-development-tools.md) | Specs are prose; in the sources we read, no search for disagreeing readings and no per-clause evidence record |
| [Kiro (AWS)](https://kiro.dev/docs/specs/concepts) | Spec-driven IDE | Requirements in EARS notation, a design doc, and a task list per spec | Structure is a template for requirements and tasks; in the docs we read, no per-clause record of how each is verified |
| [Tessl](https://codemyspec.com/blog/tessl-review) | Spec-as-source platform | Pursues specs as the primary artifact with disposable code; [raised $125 million](https://fortune.com/2024/11/14/tessl-funding-ai-software-development-platform/) | Reviewers call it the [most ambitious and least proven](https://codemyspec.com/blog/tessl-review) vision; commercial, with higher lock-in |
| [Vericoding research](https://arxiv.org/abs/2509.22908v1) | Verified code from formal specs | Off-the-shelf LLMs reach 27% in Lean, 44% in Verus/Rust, and 82% in Dafny on a 12,504-spec benchmark | Requires specs written in a formal language, which most teams will not write |
| [ARHF](https://www.arxiv.org/pdf/2508.14114) | Ambiguity research prototype | Proposes inputs where a spec is ambiguous and seeks limited human feedback | A research prototype; answers are not stored in a spec or tied to evidence |
| [ClarifyGPT](https://ar5iv.labs.arxiv.org/html/2310.10996) | Ambiguity research | Detects ambiguity by checking consistency across generated code, then asks clarifying questions | Operates on single prompts, not on a maintained spec |

Thoughtworks' Birgitta Böckeler [separates three levels](https://www.martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html): spec-first, spec-anchored, and spec-as-source, where only the spec is edited by humans. InfoWorld's review of four tools says it is [not sure any current tool implements spec-as-source](https://infoworld.com/article/4171332/four-cutting-edge-tools-for-spec-driven-development.html). This proposal targets the step that makes the higher levels credible: knowing, per clause, why the spec can be trusted.

Adoption is already broad. A recent study found [spec files in over 73,000 public GitHub repositories](https://arxiv.org/pdf/2608.25202), almost all first committed in 2025. That is the install base for a tool that works on existing Markdown specs, and it is why the first release should not ask anyone to learn a new syntax.

## Product

The product is a review loop for agent-built software: the agent proposes, the tool shows where the spec is underdetermined, and the person answers in examples. The target user is an engineer or tech lead already running a spec-driven workflow with a coding agent, who is reviewing more generated code than they can read.

**The core loop**

1. **Read the spec.** Ingest existing Markdown or Gherkin-style specs and split them into clauses.
2. **Find ambiguity.** Generate several plausible implementations per clause, run them on sampled inputs, and keep the inputs where they disagree.
3. **Ask in examples.** Show each disagreement as one concrete input with the competing outputs side by side. The person picks one, or describes a third behavior.
4. **Write it back.** Each answer becomes an example and a decision record in the spec, so it cannot be reopened by accident.
5. **Show the ledger.** Every clause displays how it is known to hold: ambiguous, human-confirmed, property-checked, or example-verified, tied to a hash of the code it was checked against.

**Positioning.** Not another spec generator. The tool sits beside Spec Kit, Kiro, or any agent workflow and answers one question those tools leave open: which parts of this spec do we actually know are right? Its one memorable output is the screen that says two readings of your spec disagree on this input.

**Open-source strategy.** Release under a permissive license, with the spec file format and the decision log as plain, documented files so any agent can read them. Start with a CLI and a local review page, integrate with the agents people already use, and keep the file format stable before adding features. Hosted team features, such as shared ledgers and CI gates, are a later option and not part of this proposal.

**Why not a new language first.** New languages rarely get adopted, and the value here appears before any syntax is needed. If users outgrow Markdown, the demand will show which constructs to formalize, and the structured data model in the next section is designed so that step is a migration, not a rewrite.

## Technical design

The system pairs a deterministic oracle with nondeterministic synthesis, and all trust comes from the oracle. The spec is lowered to a typed model; from it the tool generates checks that never change between runs, while agents propose implementations that are judged only by those checks.

&#91;embedded content: pipeline · 6 components, 1 feedback loop\]

The highlighted oracle is the only component that decides what counts as verified. The ambiguity engine and the agent's code feed it candidates, and a person's answers flow back into the spec as examples.

### Data model

Only four record types are written by humans: clauses, examples, invariants, and decisions. They live in one versioned file. Everything else is derived and can be deleted and rebuilt.

```yaml
clauses:
  - id: c2
    text: Gold members get 10% off, and coupons apply on top.

examples:
  - id: e1
    clause: c2
    given:  { tier: gold, subtotal: 200.00, coupon_pct: 20 }
    expect: { total: 144.00 }
    source: decision:d1        # human | decision:<id> | generated

invariants:
  - id: i1
    clause: c4
    text: discount >= 0 and discount <= subtotal

decisions:
  - id: d1
    clause: c2
    question: How do the gold discount and a coupon combine?
    chosen: compound
    rejected: [additive]
    witness: e1               # the input that told the readings apart
    by: user
    at: 2026-11-26
```

The working state is machine-written and disposable:

```yaml
ambiguities:
  - clause: c1
    witness: { coupon_expires: 2026-11-30, applied_at: "2026-11-30T23:30-08:00" }
    readings:
      - { name: customer-local, output: { discount: 20.00 } }
      - { name: server-utc,     output: { discount: 0.00 } }
    impact: 3                  # sampled inputs on which the readings differ

evidence:
  - clause: c2
    kind: examples             # examples | property | proof | none
    result: pass
    detail: 4/4
    code_hash: 9f3a1c          # the code this was checked against
```

The trust status of a clause is computed, never stored: an open ambiguity shows as ambiguous, a decision with no check as human-confirmed, and passing examples or properties as verified. Evidence is keyed by `code_hash`, so when the generated code changes, old evidence stops matching and the clause drops back to unverified until it is rechecked.

### Ambiguity engine

1. Sample several candidate implementations of each clause, varying prompts and temperature, so the spread reflects the spec's slack rather than one model's habit.
2. Build probe inputs from the existing examples, boundary values, and property-based generators.
3. Run every candidate on every probe and group candidates by identical output. More than one group on any probe means the clause is ambiguous there.
4. Shrink each disagreement to a minimal witness input, then rank by impact (share of probes that disagree) and by a severity tag on the clause, such as money or data loss.
5. Show the top witness as a question. An answer adds an example and a decision, and the engine re-runs only the affected clause.

This follows the approach in the research above, where [ambiguity is estimated from semantic discrepancies among sampled programs](https://arxiv.org/pdf/2505.07270v1), and adds the persistent record and ranking that make it usable as a workflow.

### Verification layer

The oracle is generated from the model without an LLM: an executable harness that runs every example and fuzzes every invariant. Evidence tiers, in rising strength: examples pass, property checks pass over a stated number of cases, bounded model checking or proof where the target supports it.

The synthesizer must not be able to edit the oracle or the spec. Verification benchmarks already document this failure: a DafnyBench analysis lists [cheats such as modifying the formal specification or using assume false](https://dash.harvard.edu/bitstreams/99a732be-3386-4456-bfb9-3553eef12369/download). The tool therefore runs the oracle in a separate process with the spec files read-only to the agent, and records the code hash it checked.

### Targets

Phase 1 generates whatever language the user's agent already writes, usually Python or TypeScript, so there is nothing new to adopt. The intermediate model keeps a second goal open: lowering to a restricted C subset or to a verified language later. C offers mature checking (sanitizers, fuzzers, CBMC, Frama-C, KLEE) and a stable ABI, but silent undefined behavior makes it risky without those tools. Rust with Verus and Dafny are the alternatives; Dafny is where [LLMs currently do best at generating verified code, at 82%](https://arxiv.org/abs/2509.22908v1). The choice is deferred until Phase 3, when real usage shows which targets matter.

### Reproducibility and provenance

Generated code is pinned and cached, keyed by a hash of its clause, so a module is regenerated only when its clause changes and the behavioral diff against the previous version is part of the review. Each generated function carries a link to the clauses and decisions it implements, so a failing example points back to a spec line instead of a code line.

## Roadmap

Phase 1 is the only commitment this proposal requests: six weeks to learn whether people answer ambiguity questions in examples and find them real.

&#91;embedded content: roadmap · 3 phases, 2 gates\]

Each gate tests real use rather than a build milestone, so a phase starts only if the previous one showed that people want it. The week ranges and gate thresholds are starting proposals to refine at the first review.

## Risks and open questions

The largest risk is that ambiguity questions turn out to be noisy, so users stop answering them; the prototype exists to test that first.

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| Question fatigue | Too many or trivial questions will be ignored | Rank by impact and severity, batch near-duplicates, cap questions per session |
| Spec grows into code | Examples and invariants can swell until the spec is as hard to review as the code | Keep the model to four record types; review by examples, not by logic |
| Overclaiming trust | A ledger that says verified when it is not is worse than none | Name the evidence tier and the code hash on every status; never show a bare checkmark |
| Agent games the checks | Models can weaken specs or oracles to pass | Read-only spec and oracle for the synthesizer; separate process for checks |
| Incumbents add it | Spec Kit or Kiro could ship ambiguity checks | Stay format-neutral and open so the ledger works across them |
| Nondeterminism | Sampled candidates can vary between runs | Pin generated code by clause hash; record sampling settings |
| Limits of examples | Performance, UX feel, and integration quirks do not fit examples | Out of scope for v1; state it plainly in the docs |

Open questions for the first review, each judged by what it means for adoption:

| Question | Adoption stake | How Phase 1 answers it |
| --- | --- | --- |
| What counts as a question worth asking? | The largest risk. If the first questions feel trivial, users will drop the tool in their first session, so first-run quality sets retention. | Measure the share of questions owners judge real (Gate 1); show only the top three on first run. |
| How fast does the first useful question appear? | A tool that needs setup before it shows value loses people before they see it. Time to the first real ambiguity on their own spec is the activation moment. | Record time from install to the first question the owner confirms as real. |
| Will anyone act on the ledger? | A trust status nobody consults is dead weight. It has to change a behavior, such as what gets reviewed or what a CI check blocks. | Ask testers whether the ledger changed what they reviewed or merged. |
| Which agent integration comes first? | Users will not leave the agent they already use, so a tool that needs a new workflow is abandoned. Spec Kit's file layout has the widest reach among the tools reviewed above. | Read Spec Kit-style files first; work with Claude Code and Cursor through plain files, with no plugin. |
| Repo or separate store for the decision log? | Decisions in the repo are reviewed in pull requests and survive tool churn. A separate store adds an account and a service to trust. | Plain files in the repo by default, with no account. |
| Solo engineer or team? | Solo use spreads by word of mouth but is easy to drop. Teams need shared ledgers, which raises setup cost before any value is shown. | Start solo and local; note whether users ask for sharing unprompted. |

The first two rows carry the most adoption risk and should be settled before any feature work. The stakes column is our judgment, not measured data, and Phase 1 is designed to test it.
