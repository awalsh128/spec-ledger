# Clarification features in Spec Kit and Kiro

> [!NOTE] Research from 2026-11-28, kept as the source of claims in the proposal and the design. Both tools
> may have changed since.

Date: 2026-11-28. Track: product. This answers one question from the
[design's work before the build](../design.md#before-the-build): what do GitHub Spec Kit and Kiro do today to
find and resolve ambiguity in a spec? It decides nothing.

## How to read this

| Grade | Meaning                                                                     |
| ----- | --------------------------------------------------------------------------- |
| [V]   | The page or file that owns the claim was opened in this session             |
| [S]   | The owning source appeared in search results and was summarised, not opened |
| [M]   | From memory, not fetched in this session                                    |
| [I]   | Inference from cited evidence                                               |
| [R]   | Recommendation                                                              |

Two limits apply to every [V] below:

- Pages were read through a fetch tool that converts them to text and answers questions about them with a
  small model. Quotes are as that tool returned them. None was compared with the raw file.
- Neither product was installed or run. Statements about behaviour are statements about what the documentation
  or the command prompt says. A Spec Kit command is a prompt that a model follows, so a given run may not obey
  it.

"Not found" means not found in the pages listed under [Sources](#sources). It does not show that a feature is
absent.

## Findings in brief

1. Kiro ships ambiguity detection that samples several readings of each requirement, compares them and asks a
   two-option question ([Kiro blog, 2026-05-12](https://kiro.dev/blog/deep-spec-analysis/),
   [docs](https://kiro.dev/docs/specs/analyze-requirements/)) [V]. This contradicted parts, as they then
   stood, of the proposal.
2. Spec Kit's `/speckit.clarify` writes each question and accepted answer, under a dated heading, into the
   spec file ([template](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md)) [V].
   That is a durable log of resolved decisions, though a thin one.
3. Neither tool's pages describe running implementations to find ambiguity, or showing a literal input with
   outputs computed from code [I].
4. Kiro can turn requirements into property-based tests that run against the code, optionally and in the IDE
   only ([docs](https://kiro.dev/docs/specs/correctness/)) [V]. Spec Kit's core commands create tests only on
   request and assess code against requirements by model review
   ([tasks](https://github.com/github/spec-kit/blob/main/templates/commands/tasks.md),
   [converge](https://github.com/github/spec-kit/blob/main/templates/commands/converge.md)) [V].
5. No persisted per-requirement verification status tied to a code version was found in either core product
   [I]. Spec Kit community extensions already write per-requirement coverage records
   ([Spec Trace](https://github.com/Quratulain-bilal/spec-kit-trace),
   [SpecAssay](https://github.com/rdryfoos/specassay)) [V].

## Side by side

Sources and grades are in the two sections that follow.

| Question                               | Spec Kit                                                                                                | Kiro                                                                                       |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| Clarification step                     | `/speckit.clarify`; also markers in `/speckit.specify`, and `/speckit.analyze` and `/speckit.checklist` | Analyze Requirements; also up-front questions in Quick Spec, Quick Plan and Plan mode      |
| Trigger                                | Run by the person; optional                                                                             | Chosen by the person; optional                                                             |
| Method                                 | Model prompt with a category checklist                                                                  | Model samples formalizations; automated reasoning compares them and checks logic           |
| Concrete inputs with competing outputs | Not instructed                                                                                          | Natural-language situation with two readings; no literal input values shown in the sources |
| Questions at once                      | Clarify: one, at most 5. Specify: at most 3, together                                                   | Stream into chat; number at once not stated                                                |
| Answers                                | An offered option, accept the recommendation, a short free answer, or stop                              | Suggested fix, custom answer or dismiss                                                    |
| Where recorded                         | Q and A bullets in `spec.md`, and the spec text is edited                                               | `requirements.md` is edited; no question log documented                                    |
| Later sessions                         | Commands that read `spec.md` see it                                                                     | Spec files are in the repository and can be pulled in with `#spec`                         |
| Answer becomes a check                 | Not automatically                                                                                       | Possibly, through requirements, then property, then optional test                          |
| Per-requirement status                 | None persisted in core                                                                                  | Requirement-to-test link; persisted result not documented                                  |

## GitHub Spec Kit

State on the access date: 152.6k stars and MIT licence ([repository](https://github.com/github/spec-kit)) [V];
latest release 1.4.5, dated "25 Nov" with no year shown
([releases](https://github.com/github/spec-kit/releases)) [V].

### 1. Step, name and trigger

- `/speckit.clarify` (written `/speckit-clarify` in newer pages). Its description: "Identify underspecified
  areas in the current feature spec by asking up to 5 highly targeted clarification questions"
  ([template](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md)) [V].
- The person runs it. The quickstart makes it optional, part of the longer path, before planning
  ([quickstart](https://github.com/github/spec-kit/blob/main/docs/quickstart.md)) [V]. The template says it is
  "expected to run (and be completed)" before planning, and that if the user skips it the agent may proceed
  but "must warn that downstream rework risk increases" [V].
- The bundled `speckit` workflow runs specify, a review gate, plan, a review gate, tasks and implement.
  Clarify is not a step in it
  ([workflow.yml](https://github.com/github/spec-kit/blob/main/workflows/speckit/workflow.yml)) [V].
- `/speckit.specify` may leave at most 3 `[NEEDS CLARIFICATION]` markers, makes "informed guesses" for the
  rest and records assumptions
  ([specify](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md)) [V].
- `/speckit.analyze` (after tasks) and `/speckit.checklist` are further optional quality steps
  ([command reference](https://github.com/github/spec-kit/blob/main/docs/reference/agentic-sdd.md)) [V].

### 2. How ambiguity is found

- Clarify is a model prompt. The model rates the spec as Clear, Partial or Missing across a fixed list:
  functional scope and behaviour, domain and data model, interaction and UX flow, non-functional attributes,
  integrations, edge cases and failures, constraints and trade-offs, terminology, completion signals, and
  miscellaneous placeholders. Questions are ranked by impact and uncertainty
  ([template](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md)) [V]. If nothing
  qualifies it reports "No critical ambiguities detected worth formal clarification." [V]
- Analyze is a read-only model review of the spec, plan and tasks, with six passes including one for ambiguity
  (vague qualities without measurable criteria, unresolved placeholders). It is capped at 50 findings and its
  report is not saved ([analyze](https://github.com/github/spec-kit/blob/main/templates/commands/analyze.md))
  [V].
- Checklist generates what it calls "UNIT TESTS FOR REQUIREMENTS WRITING": items about whether the wording is
  complete, clear and consistent, which a reviewer ticks
  ([checklist](https://github.com/github/spec-kit/blob/main/templates/commands/checklist.md)) [V].
- Concrete examples: the lines of the clarify template that mention examples, scenarios, tests or code contain
  no instruction to show sample inputs and expected outputs
  ([template](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md)) [I]. A model could
  volunteer one. The spec template separately asks for Given/When/Then acceptance scenarios and edge cases
  ([spec template](https://github.com/github/spec-kit/blob/main/templates/spec-template.md)) [V].
- No core command read here runs the user's code or sampled implementations to find ambiguity. The commands
  run setup scripts and extension hooks [I].

### 3. How questions are put

- Clarify: "Maximum of 5 total questions across the whole session" and "Present EXACTLY ONE question at a
  time" ([template](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md)) [V].
- Each question is multiple choice with 2 to 5 options, or a short answer of at most 5 words, with a
  recommended or suggested answer. The user can reply "yes" or "recommended", give their own answer, or stop
  with words such as "done". An unclear reply gets a follow-up that does not count against the limit [V].
- Specify: all marker questions are presented together, each with three suggested answers and a custom row
  ([specify](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md)) [V].
- Checklist asks up to 3 questions, plus up to 2 follow-ups, about what the checklist should cover
  ([checklist](https://github.com/github/spec-kit/blob/main/templates/commands/checklist.md)) [V].

### 4. Where answers go

All from the [clarify template](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md)
[V] unless noted:

- After each accepted answer the agent adds `- Q: <question> → A: <final answer>` under `## Clarifications`
  and `### Session YYYY-MM-DD` in the spec.
- It also edits the relevant spec section, replaces any statement the answer invalidates ("leave no obsolete
  contradictory text") and saves after each answer.
- High-impact categories left over at the limit are flagged as Deferred in the completion report. The page
  returned no instruction to write that report to a file.
- The recorded format holds no rejected option, author or requirement link [I]. Specify's markers are replaced
  by the answer, and no question log was found for that path
  ([specify](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md)) [I].
- Later sessions: plan reads the spec
  ([plan](https://github.com/github/spec-kit/blob/main/templates/commands/plan.md)) [V], tasks requires
  `spec.md` ([tasks](https://github.com/github/spec-kit/blob/main/templates/commands/tasks.md)) [V] and
  converge reads it ([converge](https://github.com/github/spec-kit/blob/main/templates/commands/converge.md))
  [V]. The implement lines returned list `tasks.md` and `plan.md` as required reads. One says to check that
  features "match the original specification", but none says to open `spec.md`
  ([implement](https://github.com/github/spec-kit/blob/main/templates/commands/implement.md)) [I].
- Plan also writes `research.md` entries with "Decision", "Rationale" and "Alternatives considered", for
  planning unknowns ([plan](https://github.com/github/spec-kit/blob/main/templates/commands/plan.md)) [V].

### 5. Checks and verification status

- Tests are optional: "Only generate test tasks if explicitly requested in the feature specification or if
  user requests TDD approach"
  ([tasks](https://github.com/github/spec-kit/blob/main/templates/commands/tasks.md)) [V]. No step turning a
  clarification into a test was found [I].
- Implement says to validate that tests pass, without naming a command, and marks finished tasks `[X]`
  ([implement](https://github.com/github/spec-kit/blob/main/templates/commands/implement.md)) [V].
- Converge assesses requirements, acceptance criteria, plan decisions and constitution principles against the
  code. It reports only gaps (missing, partial, contradicts, unrequested) and appends them as tasks to
  `tasks.md`, its only write. A request for its lines containing "test" returned none
  ([converge](https://github.com/github/spec-kit/blob/main/templates/commands/converge.md)) [V], and no
  instruction to run the code was found [I]. Its success message is "Converged — the implementation satisfies
  the spec, plan, and tasks", which rests on model review [I].
- No persisted status for each requirement was found in the core commands [I]. Task ticks and checklist ticks
  are the persisted states, and checklist ticks are about requirement wording
  ([checklist](https://github.com/github/spec-kit/blob/main/templates/commands/checklist.md)) [V].

Community extensions go further. The project says it does "not review, audit, endorse, or support the
extension code itself" ([catalog](https://github.com/github/spec-kit/blob/main/docs/community/extensions.md))
[V]. Descriptions below are from each repository page; none was run.

| Extension                                                                    | What its page says                                                                                                                                                                                                                               | Stars |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----- |
| [Reconcile (SuhaibAslam)](https://github.com/SuhaibAslam/spec-kit-reconcile) | `decisions.md` with proposals and human resolutions, approver and time; "Existing records are never edited, reordered, or deleted" [V]                                                                                                           | 3     |
| [Spec Trace](https://github.com/Quratulain-bilal/spec-kit-trace)             | Writes `.specify/trace.md` marking each requirement covered or gap, by finding `REQ-XXX` tokens in test files; text matching, no test run described [V]. The core template numbers requirements `FR-001`, so the two may not match unadapted [I] | 5     |
| [SpecAssay](https://github.com/rdryfoos/specassay)                           | Writes `trace-manifest.json` with a status per requirement and can fail CI. `proven` means "a fact that a carrier exists, not a claim the code is correct"; no code hash mentioned [V]                                                           | 3     |
| [TDD](https://github.com/d0whc3r/spec-kit-tdd)                               | Runs tests and records failing output per cycle in `tdd/cycle-log.md` [V]                                                                                                                                                                        | 11    |
| [Memory Hub](https://github.com/DyanGalih/spec-kit-memory-hub)               | Git-tracked `DECISIONS.md` that later planning reads; its page conflicts on whether capture needs approval [V]                                                                                                                                   | 16    |
| [adrkit](https://github.com/mbeacom/adrkit)                                  | Decision records in git, served to agents, with lint and pull request comments [V]                                                                                                                                                               | 26    |
| [Verify](https://github.com/ismaelJimenez/spec-kit-verify)                   | Read-only report on requirement coverage; the page does not say it runs tests or saves the report [V]                                                                                                                                            | 29    |

A local browser review page for Spec Kit documents, with inline comments and accept, reject or defer on agent
findings, was proposed as an extension on 2026-11-25 and is open
([#5580](https://github.com/github/spec-kit/issues/5580)) [V].

### 6. Limits, setup, cost and user reports

- Setup: Python 3.11+, `uv` and a supported coding agent
  ([README](https://github.com/github/spec-kit/blob/main/README.md)) [V]. The toolkit is MIT licensed [V].
  Model use is paid through whatever agent the user runs [I].
- Stated limits: 5 clarify questions, 3 specify markers, 50 analyze findings (sources above) [V].

Issue tracker. A title search for "clarify" returned 20 issues, some unrelated to the command
([search](https://api.github.com/search/issues?q=repo:github/spec-kit+is:issue+clarify+in:title)) [V]. These
are individual reports, not measured rates.

| Report                                                                                                                                                                                  | State as read                                                                   |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| [#617](https://github.com/github/spec-kit/issues/617): 5 questions is too few. A commit raising it to 10 was linked                                                                     | Closed as not planned for inactivity, 2026-08-27; the template still says 5 [V] |
| [#1147](https://github.com/github/spec-kit/issues/1147): options and a recommendation shown without the question (Codex, also Copilot)                                                  | Closed for inactivity, 2026-09-28 [V]                                           |
| [#1484](https://github.com/github/spec-kit/issues/1484): questions truncated in Copilot                                                                                                 | Closed for inactivity [V]                                                       |
| [#776](https://github.com/github/spec-kit/issues/776): during clarify the agent went on to change code                                                                                  | Closed for inactivity [V]                                                       |
| [#1717](https://github.com/github/spec-kit/issues/1717): spec-level items deferred to planning, then "no critical ambiguities" reported; a maintainer questioned the way it was invoked | Closed as completed, 2026-09-15 [V]                                             |
| [#4156](https://github.com/github/spec-kit/issues/4156): wants a revise command with visible history; says clarify "asks questions I already answered"                                  | Open, marked stale; one requester [V]                                           |
| [#756](https://github.com/github/spec-kit/issues/756): wants re-spec or re-clarify                                                                                                      | Closed for inactivity [V]                                                       |
| [#1063](https://github.com/github/spec-kit/issues/1063): spec drifts from shipped code; wants post-implementation questions                                                             | Closed; delivered as a community extension [V]                                  |
| [#2181](https://github.com/github/spec-kit/issues/2181): table-and-letter questions are awkward in Claude Code                                                                          | Delivered as a community preset [V]                                             |
| [Discussion #2387](https://github.com/github/spec-kit/discussions/2387): clarify does not cover every ambiguity; hook text runs into questions                                          | Discussion [V]                                                                  |

## Kiro

Kiro's GitHub repository was used here as an issue tracker only; no product source code was examined.

### 1. Step, name and trigger

- Analyze Requirements, called requirements analysis in the blog. `/spec analyze_requirements [feature-name]`
  in the CLI ([slash commands](https://kiro.dev/docs/reference/slash-commands/), page updated 2026-11-24) [V].
- The person chooses it after requirements are generated and before design, from chat or the editor's Continue
  menu. It can be skipped, and re-run after manual edits
  ([docs](https://kiro.dev/docs/specs/analyze-requirements/), page updated 2026-11-17) [V].
- Released with IDE 0.12 on 2026-05-06 ([changelog](https://kiro.dev/changelog/ide/0-12/)) [V]; two posts
  describing it are dated 2026-05-12 ([announcement](https://kiro.dev/blog/faster-smarter-specs/),
  [engineering](https://kiro.dev/blog/deep-spec-analysis/)) [V].
- Availability conflicts between pages. The [specs overview](https://kiro.dev/docs/specs/) table lists IDE and
  CLI, not Web or Mobile [V]. The analysis page appears to carry a Web tab whose content was not returned [V].
- It applies to feature specs and specs with no recorded type; other types, such as bugfix specs, are excluded
  ([docs](https://kiro.dev/docs/specs/analyze-requirements/)) [V].
- Separately, Quick Spec and Quick Plan ask "a set of clarifying questions up front" about the prompt
  ([Quick Spec](https://kiro.dev/docs/specs/quick-spec/)) [V], and Plan mode asks structured questions that
  can be skipped ([Plan mode](https://kiro.dev/docs/specs/plan/)) [V].

### 2. How ambiguity is found

From the [engineering blog](https://kiro.dev/blog/deep-spec-analysis/) [V]:

- A model rewrites acceptance criteria into testable ones, then translates them into a solver language
  (SMT-LIB).
- "We sample multiple candidate formalizations of each requirement". An automated reasoning engine groups them
  by logical equivalence. "Semantic entropy measures how much the LLM disagrees with itself about the meaning
  of the requirement". Between two thresholds this raises a question; above the upper one the translation is
  abandoned and the requirement needs rewording.
- For a question, "We compute a semantic diff between the top two candidates" and translate it back into
  words.
- The engine also checks across requirements for conflicts and gaps, and generates behaviours the requirements
  accept or reject. A model judge filters those to the surprising ones "To prevent flooding the user".

The user-facing documentation names no model or solver; it says analysis "reasons across your full requirement
set" ([docs](https://kiro.dev/docs/specs/analyze-requirements/)) [V].

Concrete examples. The blog's sample ambiguity question is: "in this situation, these two readings disagree on
whether the record still exists after deletion, which one did you mean?"
([blog](https://kiro.dev/blog/deep-spec-analysis/)) [V]. It also describes scenario questions about "concrete
system behaviors" [V]. So Kiro does present a situation and two competing behaviours. No sample with literal
input values and output values was found, and no screenshot of a question [I]. The compared objects are formal
readings of the requirement, not running implementations [I].

### 3. How questions are put

- Questions "stream into chat". Each names the requirements involved, explains the issue and offers suggested
  fixes; the person may select one, type their own answer or dismiss the question as intentional
  ([docs](https://kiro.dev/docs/specs/analyze-requirements/)) [V].
- The blog says each finding is "a concise question with two concrete answer options", where for scenario
  questions A keeps the requirement and B changes it. It also says "You pick an answer (or you let an
  LLM-based critic select an answer for you)" ([blog](https://kiro.dev/blog/deep-spec-analysis/)) [V]. The
  docs page returned no mention of the critic.
- The docs give no number shown at once and no cap [I]. One user reports about 25 questions on a requirements
  file of about 500 lines ([#9340](https://github.com/kirodotdev/Kiro/issues/9340)) [V].
- Plan mode answers can be option letters, free text or a skip
  ([Plan mode](https://kiro.dev/docs/specs/plan/)) [V].

### 4. Where answers go

- "As you resolve questions, Kiro updates `requirements.md` in the editor"
  ([docs](https://kiro.dev/docs/specs/analyze-requirements/)) [V]. A model rewrites the affected requirements
  ([blog](https://kiro.dev/blog/deep-spec-analysis/)) [V].
- No log of questions, answers or dismissals is documented, and nothing says whether a dismissed question
  returns on a re-run [I].
- Spec files are meant to be version-controlled with the code, and `#spec` in chat includes `requirements.md`,
  `design.md` and `tasks.md` ([best practices](https://kiro.dev/docs/specs/best-practices/)) [V]. A later
  session therefore sees the changed requirement when the spec is included, but not what was rejected [I].
- A Plan mode plan "lives in conversation context" and is not saved as a file
  ([Plan mode](https://kiro.dev/docs/specs/plan/)) [V].
- Other stores that carry choices across sessions:
  - Kiro Memory, introduced in the IDE on 2026-10-19 and off by default from 2026-10-20
    ([changelog](https://kiro.dev/changelog/ide/page/2/)) [V]. It can hold corrections and "approaches already
    ruled out", stored "locally per user account, not per workspace" ([Memory](https://kiro.dev/docs/memory/))
    [V].
  - Kiro Crew, a separate free, Apache-licensed workspace that uses the Kiro plan for model calls. Its page
    says a review bot "Checks each new PR against the decisions you've already made" and that corrections are
    saved as Markdown ([Crew](https://kiro.dev/crew/)) [V]. Its memory documentation shows files and databases
    under the user's home directory, learned "lessons" capped at 50, and no link to spec requirements
    ([Crew memory](https://kiro.dev/docs/crew/features/memory/)) [V].

### 5. Checks and verification status

- Kiro extracts testable properties from requirements and generates property-based tests that run against the
  implementation. They are "optional by default", IDE only, run "hundreds or thousands of random test cases"
  and shrink failures ([correctness](https://kiro.dev/docs/specs/correctness/), page updated 2026-08-04) [V].
  The 2025-11-17 post says Hypothesis generates 100 cases by default
  ([blog](https://kiro.dev/blog/property-based-testing/)) [V].
- On failure the developer chooses to "fix the code, fix the spec, or fix the PBT"
  ([blog](https://kiro.dev/blog/property-based-testing/)) [V].
- "Hovering over a property reveals its connection to the original requirement and linked task"
  ([correctness](https://kiro.dev/docs/specs/correctness/)) [V].
- An answer from analysis can therefore reach a test by way of the rewritten requirement, if design is
  regenerated, a property is extracted and the person runs it. No page describes an answer becoming a check
  directly [I].
- Task states are shown as in progress or completed ([specs](https://kiro.dev/docs/specs/)) [V], and syncing
  can mark tasks complete by scanning the code ([best practices](https://kiro.dev/docs/specs/best-practices/))
  [V]. A January 2026 post says each task's output "is verified against property-based tests" in run-all mode
  ([blog](https://kiro.dev/blog/run-all-tasks/)) [V], which sits uneasily with tests being optional.
- No persisted pass or fail status for each requirement, and nothing tying a result to a code version, is
  documented in the pages read [I]. My recollection is that the IDE records a status for each property test
  against its task [M]. I could not confirm it. Check this in the product before any public claim.
- Stated limit: a property test is evidence, not proof; weak properties can pass; some requirements do not map
  to properties ([correctness](https://kiro.dev/docs/specs/correctness/)) [V].

### 6. Limits, setup, cost and user reports

- Setup: the Kiro IDE or CLI. Plans run from Free (50 credits) to Pro at 20 USD per user per month (1,000
  credits) and higher, with add-on credits at 0.04 USD; spec work consumes credits
  ([pricing](https://kiro.dev/pricing/)) [V]. No separate price or credit figure for analysis was found [I].
- "The analysis takes minutes, not seconds" ([docs](https://kiro.dev/docs/specs/analyze-requirements/)) [V].
- Stated method limits: sampling makes ambiguity signals vary, domain background is often missing, and
  rewriting does not guarantee a consistent or complete set
  ([blog](https://kiro.dev/blog/deep-spec-analysis/)) [V]. The post reports no accuracy or latency figures of
  its own [V].

Issue tracker. Searches returned 13 issues for "analyze requirements" and 31 for "requirements analysis", many
unrelated
([search](https://api.github.com/search/issues?q=repo:kirodotdev/Kiro+is:issue+%22analyze+requirements%22))
[V]. No report on whether the questions are worth asking was found among those opened.

| Report                                                                                                                                     | State as read                                           |
| ------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------- |
| [#9340](https://github.com/kirodotdev/Kiro/issues/9340): crash after answering about 25 questions, 4 of 4 tries (IDE 0.12)                 | Open; reporter has left Kiro [V]                        |
| [#11808](https://github.com/kirodotdev/Kiro/issues/11808): stream error and no findings on about 730 lines and 19 requirements, 2026-10-06 | Open; a contributor suspects a size or time limit [V]   |
| [#9138](https://github.com/kirodotdev/Kiro/issues/9138): analysis often "not responding"                                                   | Closed for no response [V]                              |
| [#8839](https://github.com/kirodotdev/Kiro/issues/8839): crashes lose work; "Impossible to converse about the requirement concern"         | Closed for no response [V]                              |
| [#10705](https://github.com/kirodotdev/Kiro/issues/10705): analyze Gherkin as well                                                         | Open feature request [V]                                |
| [#8525](https://github.com/kirodotdev/Kiro/issues/8525): questions only in English                                                         | Closed as not planned [V]                               |
| [#7921](https://github.com/kirodotdev/Kiro/issues/7921): stop defaulting to property or random-input tests                                 | Open; a contributor says opt-in is being considered [V] |
| [#5809](https://github.com/kirodotdev/Kiro/issues/5809): loop of errors turning requirements into correctness properties (0.9.2)           | Closed as outdated [V]                                  |

## Check against the proposal

These cut against [proposal.md](proposal.md) as it stood on 2026-11-28. It has since been corrected, so some
of the wording quoted here is no longer in it.

### Market table rows

| Row text                                                                                        | What the sources show                                                                                                                                                                                                                                                             | Assessment [I]                                                   |
| ----------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| Spec Kit does: "Specify, plan, and task phases that drive Copilot, Claude Code, and Gemini CLI" | Clarify, analyze, checklist and converge also exist (above) [V]. The cited [launch post](https://github.blog/ai-and-ml/github-copilot/spec-driven-development-with-ai-get-started-with-a-new-open-source-toolkit/) is dated 2025-09-02 and does not mention a clarify command [V] | Seriously incomplete. It omits the features closest to this idea |
| Spec Kit lacks: "Specs are prose"                                                               | Prose with numbered requirements and Given/When/Then scenarios ([template](https://github.com/github/spec-kit/blob/main/templates/spec-template.md)) [V]                                                                                                                          | Holds, with that qualification                                   |
| Spec Kit lacks: "no search for disagreeing readings"                                            | Clarify searches for ambiguity by checklist prompt, not by comparing readings                                                                                                                                                                                                     | Literally holds; reads as "no ambiguity search", which is false  |
| Spec Kit lacks: "no per-clause evidence record"                                                 | None in core; community extensions write per-requirement coverage                                                                                                                                                                                                                 | Holds for core; weakened for the ecosystem                       |
| Kiro does: "Requirements in EARS notation, a design doc, and a task list"                       | Also requirements analysis and property-based tests                                                                                                                                                                                                                               | Seriously incomplete                                             |
| Kiro lacks: "Structure is a template for requirements and tasks"                                | Requirements are formalized, compared and checked for conflicts and gaps, and can drive tests                                                                                                                                                                                     | Contradicted                                                     |
| Kiro lacks: "no per-clause record of how each is verified"                                      | A requirement-to-property-to-task link exists; no persisted result documented                                                                                                                                                                                                     | Weakened. A narrower claim may hold                              |
| Kiro link `kiro.dev/docs/specs/concepts`                                                        | Returned HTTP 404 on 2026-11-28 [V]                                                                                                                                                                                                                                               | The citation needs replacing                                     |

### "No product keeps a durable log of resolved decisions"

The sentence reads: "none of them keeps a per-clause trust record or a durable log of resolved decisions."

- **Durable log of decisions: contradicted [I].** Spec Kit's dated question and answer bullets are saved in
  the spec file [V]. Spec Kit community extensions add decision files, one described as append-only with an
  approver [V].
- **What may still differ [I].** The core Spec Kit format keeps no rejected options, no distinguishing input,
  no author and no clause link, and omits questions that were deferred. Nothing read shows an answer later
  being enforced against code. A claim narrowed to those points was not contradicted, but only two products
  and some extensions were examined.
- **Kiro [I].** The pages read support only that the requirement is rewritten. Memory and Crew keep choices
  across sessions, but per user and not as a record beside the spec.
- **Per-clause trust record [I].** Not found in either core product. Spec Trace and SpecAssay keep
  per-requirement coverage records, so "none keeps one" needs the words "in core" or a stricter definition,
  such as a pass result tied to a code version.

### Other statements that the findings weaken

| Proposal statement                                                                                                 | Evidence against [I]                                                                                                                                                                         |
| ------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Research on ambiguity is "not yet productized" ([Problem](proposal.md#problem))                                    | Kiro's sampling-based analysis shipped in May 2026                                                                                                                                           |
| An answer resolved in chat "lives in a transcript, not in the spec" ([Problem](proposal.md#problem))               | Both tools' clarification steps edit the spec file; Spec Kit also logs the question. It can still hold for Kiro's Plan mode and for ordinary chat                                            |
| "current tools treat the spec as prose an agent reads" ([Summary](proposal.md#summary), labeled there as judgment) | Kiro formalizes requirements and derives tests                                                                                                                                               |
| The memorable output is that "two readings of your spec disagree on this input" ([Product](proposal.md#product))   | Kiro's sample question is close in form. Differences these sources did not contradict: disagreement found by running implementations on a literal input, and no option for a model to answer |
| Risk: incumbents "could ship ambiguity checks" ([Risks](proposal.md#risks-and-open-questions))                     | Both have shipped them, so the risk has occurred in part                                                                                                                                     |

## What this means for the comparison baseline

Everything in this section is a recommendation or inference, written before the choice. The owner has since
chosen the plain prompt in place of prose review (Q-98,
[design](../design.md#comparison-with-a-plain-prompt)), after the side-by-side run (Q-59).

| Option                                | For [I]                                                                                                                                                                                            | Against [I]                                                                                                                                                                                                         |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Prose review (current)                | Tests the proposal's wording as written                                                                                                                                                            | A pass says nothing about whether the tool beats features users can already run                                                                                                                                     |
| `/speckit.clarify`                    | Free toolkit; the prompt is a file that can be pinned by release; runs in a coding agent, including Claude Code ([#2181](https://github.com/github/spec-kit/issues/2181)); records written answers | 5-question cap affects completeness; results vary with model and agent; its categories include matters examples cannot express; expects Spec Kit's feature layout                                                   |
| Kiro Analyze Requirements             | Closest rival in method                                                                                                                                                                            | Needs an account and credits; hosted behaviour can change mid-study; no page read says which model analysis uses or lets it be chosen; IDE or CLI; minutes per run and reported failures; rewrites the requirements |
| A plain prompt asking for ambiguities | Cheapest; already in the side-by-side                                                                                                                                                              | No stable public definition, and a weak version is easy to beat                                                                                                                                                     |

[R] Recommended:

1. Consider `/speckit.clarify`, at a pinned release, in Claude Code with the same model the tool uses for
   sampling, as the comparison baseline. It is the strongest option found that can be held constant. Confirm
   in the side-by-side that it does at least as well as the plain prompt on the three specs.
2. Run Kiro's analysis once on those three specs as a reference, not as a timed arm. This adds to the
   side-by-side's scope, and sends the specs to another provider, so it needs the owner's approval and the
   spec owners' consent.
3. If clarify is chosen, fix these before testing: whether it may be run again after 5 questions (a single
   capped run would favour the tool), which ambiguities on the scoring list are in scope, how setup time is
   counted, and the same one-sentence recording rule in both arms.
4. If prose review stays, report clarify's results beside it and limit the claim to prose review.
5. In the interviews, note whether participants already use either feature; "as they review specs today" may
   already include one. Ask only about what they do, as the interview guide (kept outside the repository)
   requires.

[R] The side-by-side should test the differences that survive this research: whether running implementations
finds ambiguities that checklist review and formal comparison miss, and whether a literal input with competing
outputs is settled faster or more reliably than a worded question.

## Not verified and not researched

- Neither tool was run for this research, so it observed no question quality, wording, question counts or file
  edits. Spec Kit's clarify command was later run in the [trial](side-by-side-results.md).
- Whether Kiro ever shows literal input and output values; what its question screen looks like.
- Whether Kiro stores questions, answers or dismissals anywhere, and whether dismissed questions return.
- Whether Kiro persists property test results per requirement or task ([M] above).
- Credits used by analysis, plan restrictions, and Web availability (pages conflict).
- Changes to Kiro's analysis between May and November. IDE changelog pages for May to July were not read, one
  older changelog page and the CLI changelog address tried returned 404.
- The Spec Kit spec-persistence page address tried returned 404, and so did a workflows reference page.
- Issue trackers were searched by keyword and not read in full. Several search results were truncated, one
  GitHub search request was refused (HTTP 403), and discussions were barely read. Issues
  [#4794](https://github.com/github/spec-kit/issues/4794) and
  [#1391](https://github.com/github/spec-kit/issues/1391) appeared in search summaries only [S] and are not
  relied on.
- Community extensions: seven repository pages out of a larger catalog were opened; no code was read or run.
- Practitioner write-ups, adoption of either clarification feature, and any user study of their usefulness
  were not researched.
- Other products, including Tessl, were not examined, so nothing here confirms any "no product" claim across
  the market.
- The proposal's star figure for June 2026 was not checked; only the current count was read.

## Sources

All accessed 2026-11-28.

### Spec Kit

- Repository and files: [repository](https://github.com/github/spec-kit),
  [README](https://github.com/github/spec-kit/blob/main/README.md),
  [releases](https://github.com/github/spec-kit/releases), command templates
  [clarify](https://github.com/github/spec-kit/blob/main/templates/commands/clarify.md),
  [specify](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md),
  [plan](https://github.com/github/spec-kit/blob/main/templates/commands/plan.md),
  [tasks](https://github.com/github/spec-kit/blob/main/templates/commands/tasks.md),
  [implement](https://github.com/github/spec-kit/blob/main/templates/commands/implement.md),
  [analyze](https://github.com/github/spec-kit/blob/main/templates/commands/analyze.md),
  [checklist](https://github.com/github/spec-kit/blob/main/templates/commands/checklist.md),
  [converge](https://github.com/github/spec-kit/blob/main/templates/commands/converge.md),
  [spec template](https://github.com/github/spec-kit/blob/main/templates/spec-template.md),
  [workflow](https://github.com/github/spec-kit/blob/main/workflows/speckit/workflow.yml),
  [quickstart](https://github.com/github/spec-kit/blob/main/docs/quickstart.md),
  [command reference](https://github.com/github/spec-kit/blob/main/docs/reference/agentic-sdd.md),
  [community extensions](https://github.com/github/spec-kit/blob/main/docs/community/extensions.md). Files
  were fetched from the raw content address of the same paths.
- [Launch post](https://github.blog/ai-and-ml/github-copilot/spec-driven-development-with-ai-get-started-with-a-new-open-source-toolkit/).
- Issues opened: [617](https://github.com/github/spec-kit/issues/617),
  [745](https://github.com/github/spec-kit/issues/745), [756](https://github.com/github/spec-kit/issues/756),
  [776](https://github.com/github/spec-kit/issues/776), [803](https://github.com/github/spec-kit/issues/803),
  [860](https://github.com/github/spec-kit/issues/860),
  [1063](https://github.com/github/spec-kit/issues/1063),
  [1147](https://github.com/github/spec-kit/issues/1147),
  [1484](https://github.com/github/spec-kit/issues/1484),
  [1538](https://github.com/github/spec-kit/issues/1538),
  [1717](https://github.com/github/spec-kit/issues/1717),
  [2181](https://github.com/github/spec-kit/issues/2181),
  [4156](https://github.com/github/spec-kit/issues/4156),
  [4943](https://github.com/github/spec-kit/issues/4943),
  [5431](https://github.com/github/spec-kit/issues/5431),
  [5580](https://github.com/github/spec-kit/issues/5580),
  [discussion 2387](https://github.com/github/spec-kit/discussions/2387).
- Extensions opened: [Reconcile](https://github.com/SuhaibAslam/spec-kit-reconcile),
  [SpecAssay](https://github.com/rdryfoos/specassay),
  [Spec Trace](https://github.com/Quratulain-bilal/spec-kit-trace),
  [Verify](https://github.com/ismaelJimenez/spec-kit-verify),
  [Memory Hub](https://github.com/DyanGalih/spec-kit-memory-hub), [adrkit](https://github.com/mbeacom/adrkit),
  [TDD](https://github.com/d0whc3r/spec-kit-tdd).

### Kiro

- Docs: [specs](https://kiro.dev/docs/specs/),
  [analyze requirements](https://kiro.dev/docs/specs/analyze-requirements/),
  [correctness](https://kiro.dev/docs/specs/correctness/),
  [feature specs](https://kiro.dev/docs/specs/feature-specs/),
  [requirements-first](https://kiro.dev/docs/specs/feature-specs/requirements-first/),
  [bugfix specs](https://kiro.dev/docs/specs/bugfix-specs/),
  [Quick Spec](https://kiro.dev/docs/specs/quick-spec/), [Plan mode](https://kiro.dev/docs/specs/plan/),
  [best practices](https://kiro.dev/docs/specs/best-practices/),
  [slash commands](https://kiro.dev/docs/reference/slash-commands/), [Memory](https://kiro.dev/docs/memory/),
  [Crew memory](https://kiro.dev/docs/crew/features/memory/).
- Posts and product pages: [requirements analysis](https://kiro.dev/blog/deep-spec-analysis/),
  [faster, smarter specs](https://kiro.dev/blog/faster-smarter-specs/),
  [property-based testing](https://kiro.dev/blog/property-based-testing/),
  [run all tasks](https://kiro.dev/blog/run-all-tasks/),
  [introducing Crew](https://kiro.dev/blog/introducing-kiro-crew/), [Crew](https://kiro.dev/crew/),
  [pricing](https://kiro.dev/pricing/).
- Changelog: [IDE 0.12](https://kiro.dev/changelog/ide/0-12/), [IDE page 1](https://kiro.dev/changelog/ide/),
  [page 2](https://kiro.dev/changelog/ide/page/2/), [page 3](https://kiro.dev/changelog/ide/page/3/),
  [correctness and CLI](https://kiro.dev/changelog/spec-correctness-and-cli/).
- Issues opened: [5809](https://github.com/kirodotdev/Kiro/issues/5809),
  [7921](https://github.com/kirodotdev/Kiro/issues/7921),
  [8358](https://github.com/kirodotdev/Kiro/issues/8358),
  [8480](https://github.com/kirodotdev/Kiro/issues/8480),
  [8525](https://github.com/kirodotdev/Kiro/issues/8525),
  [8839](https://github.com/kirodotdev/Kiro/issues/8839),
  [9138](https://github.com/kirodotdev/Kiro/issues/9138),
  [9340](https://github.com/kirodotdev/Kiro/issues/9340),
  [10705](https://github.com/kirodotdev/Kiro/issues/10705),
  [11808](https://github.com/kirodotdev/Kiro/issues/11808).
