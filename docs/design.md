# Phase 1 design

Status: written on 2026-12-02 and built since, under D-52 and the milestones in
[build-plan.md](build-plan.md). The [developer guide](dev-guide.md) says where today's code differs.

This document takes the [proposal](proposal.md) down to a Phase 1 design. Statements about how the tool should
behave are design proposals and our judgment unless they cite the proposal, [AGENTS.md](../AGENTS.md) or a
decision below. Statements about third-party tools and libraries are our judgment, from memory and unchecked,
except where a source is named.

In short: the tool reads a Markdown spec into clauses, asks a model for several implementations of each
function those clauses describe, finds inputs on which they disagree and asks a person which output is right.
It records the answers, checks the repository's own code against them and reports how each clause is known to
hold.

Terms used throughout:

| Term             | Meaning                                                                                                                 |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Bound function   | One binding and every clause that uses it                                                                               |
| Check            | An example or an invariant that the oracle runs; `check` is also the command that runs them                             |
| Headline         | The one status shown first for a clause, chosen by the status table                                                     |
| Ledger           | The committed file beside a spec that holds its four human-written record types                                         |
| Candidate        | An implementation the model writes while sampling, used only to find disagreements                                      |
| Probe            | One input that every candidate is run on                                                                                |
| Runner           | The process inside a container that runs candidate or repository code                                                   |
| Judge            | The process outside the container that holds the records and judges the runner's replies                                |
| Synthesizer      | Whatever writes code from the spec: an agent CLI while sampling, or the user's own coding agent                         |
| Oracle           | The deterministic checks built from the records, and the process that judges their results                              |
| Witness          | The input on which candidate implementations disagree                                                                   |
| Reading          | One distinct output that a group of candidates gives on a witness                                                       |
| Accepted example | An example whose `source` is not `generated`                                                                            |
| Accepted record  | A clause, invariant or decision in the ledger, or an accepted example                                                   |
| Evidence tier    | Which kind of check produced the evidence: examples or property                                                         |
| Current          | Said of evidence whose keys all equal their present values ([hashes](#what-the-hashes-cover))                           |
| Source roots     | The directories, named in the configuration, whose files are hashed and copied into containers                          |
| Search           | One run of sampling, probing, shrinking and ranking. Its **search state** says whether it ran and against which records |
| Failures file    | A machine-written file, committed beside a ledger, that holds recorded failures                                         |
| Record error     | A ledger that is invalid or contradicts itself, or a failures file that is invalid                                      |

## Owner decisions

Accepted by the owner from 2026-11-27 to 2026-11-30. Q and F numbers identify the owner's questions. Numbers
not listed are not design decisions, and Q-24 replaced Q-23. Q-65 to Q-81 were accepted together, with the
instruction to raise no further detail questions for now: what is still unsettled is listed under
[Open until the build needs them](#open-until-the-build-needs-them).

The last 12 rows, from Q-199 to Q-393, are not the owner's recorded wording. They were rebuilt from the
approved tests and the code, because most of the original answers were not kept. Where a row and a test
differ, the test is the authority.

| Id           | Question                                                                                               | Decision                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------ | ------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Q-2          | Where do the human-written records live?                                                               | In a ledger file beside the spec. The tool never edits the Markdown                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-3          | Which code can the ledger mark verified?                                                               | Code in the user's repository. Sampled candidates only find disagreements, and Phase 1 pins no generated code                                                                                                                                                                                                                                                                                                                                                             |
| Q-4          | How do an example's `given` and `expect` bind to a function?                                           | A binding field on the clause, drafted by the tool and confirmed by a person                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-5          | Which language does Phase 1 support?                                                                   | Python only, for both the tool and the code it checks                                                                                                                                                                                                                                                                                                                                                                                                                     |
| Q-6          | How does the tool reach a model to sample candidates?                                                  | Through the user's agent CLI                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-7          | How is run code isolated, and how are ledger edits caught?                                             | A container with no network, and a git check that flags uncommitted ledger changes                                                                                                                                                                                                                                                                                                                                                                                        |
| Q-8          | Which additions to the record format are accepted?                                                     | The Markdown anchor, expected errors, and the "either is fine" and "not a real question" answers. No severity tag. Q-55 adds a third answer                                                                                                                                                                                                                                                                                                                               |
| Q-9          | How is the claim against prose review tested?                                                          | A small timed comparison, with pass bars the owner approves before testing                                                                                                                                                                                                                                                                                                                                                                                                |
| Q-10         | Which code can be checked?                                                                             | Importable Python functions that use a closed set of value types. Corrected 2026-12-17: also methods, named `module:Class.method`, and async functions ([Binding](#binding))                                                                                                                                                                                                                                                                                              |
| Q-11         | How strict are statuses and evidence?                                                                  | Added statuses "source changed", "failing" and "unchecked", and added evidence keys. Q-46 changes the status table                                                                                                                                                                                                                                                                                                                                                        |
| Q-12         | What is sampled?                                                                                       | Each bound function. The person confirms which clause a disagreement belongs to                                                                                                                                                                                                                                                                                                                                                                                           |
| Q-13         | Where are questions answered?                                                                          | Only on the review page, which hides which reading the repository code follows                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-14         | What bar does the comparison have to pass?                                                             | At least 4 of 6 testers resolve more of the listed ambiguities and use fewer review minutes per resolved one with the tool. Setup and sampling time are reported apart                                                                                                                                                                                                                                                                                                    |
| Q-15         | Where does the sampling agent CLI run?                                                                 | In a container                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-16         | Which agent CLI does Phase 1 drive?                                                                    | Claude Code first, then GitHub Copilot CLI, then OpenAI Codex CLI, each called supported only after its [isolation checks](#isolation-checks-for-each-agent) pass. First decided as Claude Code only                                                                                                                                                                                                                                                                      |
| Q-17         | Are Gherkin files and the proof tier part of Phase 1?                                                  | Neither                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-18         | Does "either is fine" count as a real question?                                                        | No. It is reported on its own and stays in the total of answered questions                                                                                                                                                                                                                                                                                                                                                                                                |
| Q-19         | Does a failed clause stay "failing"?                                                                   | Yes, until it is rechecked. Q-31 to Q-33, Q-40, Q-41 and Q-43 say what it takes to clear it                                                                                                                                                                                                                                                                                                                                                                               |
| Q-20         | How many evaluated cases does "property-checked" need?                                                 | At least 100                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-21         | Does a `picked` decision store the rejected outputs?                                                   | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-22         | What decides Phase 1, and when are the largest adoption risks tested?                                  | The share of questions judged real decides and the comparison supports it. A few users see raw questions before the question view is built. Q-53 moves that look into weeks 1 and 2                                                                                                                                                                                                                                                                                       |
| Q-24         | Where do the roadmap's gate values come from?                                                          | A new roadmap is created, because the original diagram is not available. This replaces Q-23                                                                                                                                                                                                                                                                                                                                                                               |
| Q-25         | What share of questions judged real passes Phase 1?                                                    | At least 50%, from at least 6 testers and 60 answers on their own specs                                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-26         | What does Phase 2 contain, and in which weeks?                                                         | Daily use, weeks 7 to 14: top setup and noise problems, Spec Kit layouts, editing invariants and examples on the review page. Python only                                                                                                                                                                                                                                                                                                                                 |
| Q-27         | What lets Phase 3 start?                                                                               | At least 5 outside users still answering questions four weeks after their first. Q-49 and Q-63 define the count                                                                                                                                                                                                                                                                                                                                                           |
| Q-28         | What does Phase 3 contain, and when?                                                                   | A lowering target and a spec format, only if usage asks. No weeks until Gate 2 passes                                                                                                                                                                                                                                                                                                                                                                                     |
| Q-29         | Where is a failure recorded so that it lasts until a recheck?                                          | In a machine-written failures file committed beside the ledger                                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-30         | Can a domain with fewer than 100 inputs count as "property-checked"?                                   | Yes, when every input is checked                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| Q-31         | May deleting every check of a kind clear a recorded failure?                                           | No. The failure stays until the person confirms on the review page that the check was meant to go                                                                                                                                                                                                                                                                                                                                                                         |
| Q-32         | What clears a failure when a check that failed is deleted or edited while others of its kind remain?   | A deleted one needs the same confirmation. An edited one clears it by passing                                                                                                                                                                                                                                                                                                                                                                                             |
| Q-33         | What happens to a recorded failure when its clause is removed from the ledger?                         | It is kept. The report lists it and exits non-zero until the person confirms on the review page                                                                                                                                                                                                                                                                                                                                                                           |
| Q-34         | Can a small domain count as "property-checked" when the function raises a listed error on some inputs? | No. The result stays "too few"                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-35         | Are decimals compared exactly, with no rounding?                                                       | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-36         | How is the oracle protected while AI agents write the tool's own code?                                 | The owner approves its tests first, agents cannot edit them while coding, and the owner reviews changes to the judge and status rules                                                                                                                                                                                                                                                                                                                                     |
| Q-37         | Does a recorded failure stay visible, with a non-zero exit, when the clause's Markdown has changed?    | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-38         | Is the rule in AGENTS.md on the oracle reworded to match Q-36?                                         | Yes. Agents may write the oracle's code but not edit its tests while coding                                                                                                                                                                                                                                                                                                                                                                                               |
| Q-40         | What must happen before a property or flaky failure clears?                                            | The failing case sequence is replayed and a full property pass is needed. A flaky check needs several runs, a number set by Q-75                                                                                                                                                                                                                                                                                                                                          |
| Q-41         | Does a change that weakens a failed check need confirmation?                                           | Check ids are never reused, and a binding change on a failing clause needs confirmation. Editing a check still clears by passing                                                                                                                                                                                                                                                                                                                                          |
| Q-42         | What happens to evidence and failures when spec text moves?                                            | It is treated as changed: the anchor joins the check hash, and several clauses can be confirmed at once                                                                                                                                                                                                                                                                                                                                                                   |
| Q-43         | Which passing runs may clear a recorded failure?                                                       | None while the clause is source changed, and no run older than the failure. Uncommitted code is allowed                                                                                                                                                                                                                                                                                                                                                                   |
| Q-44         | When may an open question disappear?                                                                   | When it is answered or a new search completes. A question the records have settled is not asked as if live                                                                                                                                                                                                                                                                                                                                                                |
| Q-45         | What stops empty or unconfirmed records from counting?                                                 | An empty `expect` is a record error, and status shows domain size and unchecked fields. This does not stop a weak invariant                                                                                                                                                                                                                                                                                                                                               |
| Q-46         | Should a clause with out-of-date evidence read "human-confirmed"?                                      | No, it shows as out of date. "Human-confirmed" also needs the decision's example to exist and be accepted                                                                                                                                                                                                                                                                                                                                                                 |
| Q-47         | What follows if Gate 1 passes and the comparison fails?                                                | Phase 2 may start, and the speed claim is reported as unsupported                                                                                                                                                                                                                                                                                                                                                                                                         |
| Q-48         | Whose answers count toward Gate 1?                                                                     | No tester more than a third, a per-tester minimum, no one working on the tool, and skips are reported                                                                                                                                                                                                                                                                                                                                                                     |
| Q-49         | What counts for Gate 2?                                                                                | An answer, check or search 28 or more days after first use, reported against all who started                                                                                                                                                                                                                                                                                                                                                                              |
| Q-50         | Is Hypothesis accepted as the generator library?                                                       | Only if an early prototype shows that one seed gives identical cases, in two processes, after an unrelated source edit and driven from the judge side; otherwise the tool has its own generator                                                                                                                                                                                                                                                                           |
| Q-51         | Does AGENTS.md name the configuration file?                                                            | Yes, as a kept file                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-52         | What user evidence is needed before the build starts?                                                  | Interviews with about 8 target users and a count of the clauses the tool can handle, against a bar the owner sets first. Q-87 fixes the number at 8                                                                                                                                                                                                                                                                                                                       |
| Q-53         | Does the build order change so users see questions sooner?                                             | Yes: a throwaway test in weeks 1 and 2 with a written stop bar, then estimates and the build order                                                                                                                                                                                                                                                                                                                                                                        |
| Q-54         | How is it ensured that the code that ran is the code that was hashed?                                  | Every module under the source roots must load from the run copy, else "error"                                                                                                                                                                                                                                                                                                                                                                                             |
| Q-55         | How are candidate bugs kept out of the share judged real?                                              | A "spec already says this" answer writes the example, is not counted as real and stays in the total                                                                                                                                                                                                                                                                                                                                                                       |
| Q-56         | What defends a verified headline against agent-written records?                                        | Disclosure, not prevention: verified lines say where records came from and that authorship is not established, and CI uses `report --fresh`                                                                                                                                                                                                                                                                                                                               |
| Q-57         | What is done about code that varies by randomness, clock or order?                                     | Seeds vary between repeats, property cases run in two orders, and what is still undetected is stated                                                                                                                                                                                                                                                                                                                                                                      |
| Q-58         | What may an "either" or "not real" answer suppress?                                                    | Only disagreements whose shown output pattern also matches. Each suppressed one is listed with a witness                                                                                                                                                                                                                                                                                                                                                                  |
| Q-59         | Is the tool compared with simply asking the agent?                                                     | Before the build, one prompt and a hand-run candidate comparison on three real specs, and a reading of the Spec Kit and Kiro clarification docs. Then the baseline is chosen                                                                                                                                                                                                                                                                                              |
| Q-60         | What time and effort does the comparison report?                                                       | The Q-14 bar stays. Total and attended time on testers' own specs are reported too, with equal recording effort in both arms                                                                                                                                                                                                                                                                                                                                              |
| Q-61         | What is reported beside the Gate 1 share?                                                              | Skips, every started install, time to first real question against a target, and one use measure. The gate is unchanged                                                                                                                                                                                                                                                                                                                                                    |
| Q-62         | Do 6 testers and 60 answers fit in six weeks?                                                          | Testers or a recruiting channel are named and first access is dated before approval. Deferred for testers beyond the owner on 2026-12-01 (see Q-116)                                                                                                                                                                                                                                                                                                                      |
| Q-63         | Does Gate 2 need a denominator, and when are Phase 2's contents confirmed?                             | At least 5 stays, reported over all who reached a first question. Phase 2's contents are confirmed at Gate 1 against drop-off data                                                                                                                                                                                                                                                                                                                                        |
| Q-64         | May the early-look, Gate 1 and comparison testers be the same people?                                  | Yes. Names or a channel and the first-access date are still to be supplied. Deferred on 2026-12-01 (see Q-116)                                                                                                                                                                                                                                                                                                                                                            |
| Q-65         | What interview result lets the work continue?                                                          | At least 5 of 8 describe a recent costly case, and a third of their clauses can be handled without a wrapper                                                                                                                                                                                                                                                                                                                                                              |
| Q-66         | What is the throwaway test's stop bar?                                                                 | Continue if at least 3 users judge at least 20 disagreements and half or more are worth asking                                                                                                                                                                                                                                                                                                                                                                            |
| Q-67         | Does the work before the build count within Phase 1's six weeks?                                       | Changed by Q-122 on 2026-12-02. It first read: no, the work comes before week 1 and the six weeks start after the interview bar is passed. Now the six weeks start with the throwaway test and the interviews run alongside it; the bar (Q-65) is unchanged                                                                                                                                                                                                               |
| Q-68         | How is bias from reusing testers controlled?                                                           | Comparison specs stay unseen, the comparison runs before a tester uses the tool on their own specs, and results are split by earlier exposure                                                                                                                                                                                                                                                                                                                             |
| Q-69         | What is the per-tester minimum for Gate 1?                                                             | Five answers. A tester below it counts toward neither the six testers nor the 60 answers                                                                                                                                                                                                                                                                                                                                                                                  |
| Q-70         | Which answers are dropped from a tester over the one-third cap?                                        | The latest first                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| Q-71         | Who is an outside user, and does an automated check count?                                             | Anyone not working on the tool, recruited or not. Only actions a person starts count                                                                                                                                                                                                                                                                                                                                                                                      |
| Q-72         | What is the target time to the first real question?                                                    | 30 minutes from install, image build and sampling included                                                                                                                                                                                                                                                                                                                                                                                                                |
| Q-73         | Which use measure is reported?                                                                         | A second search nobody asked for, read from the event log                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-74         | How is recording effort made equal?                                                                    | One written sentence of intended behavior for each resolution, in both arms                                                                                                                                                                                                                                                                                                                                                                                               |
| Q-75         | How many passing runs clear a flaky failure?                                                           | Twenty in a row                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| Q-76         | What clears a failure whose stored cases no longer fit a changed binding?                              | The binding confirmation drops them; the rest and a full pass then clear it                                                                                                                                                                                                                                                                                                                                                                                               |
| Q-77         | Do earlier picks count again once changed text is confirmed?                                           | Only if ticked in the same confirmation                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-78         | What counts as the same output pattern?                                                                | The same fields differ between readings by the same numeric amounts, and other values are identical                                                                                                                                                                                                                                                                                                                                                                       |
| Q-79         | Does a settled but unanswered question keep a clause "ambiguous"?                                      | No                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| Q-80         | How is it enforced that check ids are never reused?                                                    | The failures file marks a name deleted once a run sees it gone. Deleting and re-adding between runs is not seen                                                                                                                                                                                                                                                                                                                                                           |
| Q-81         | Does "spec already says this" count toward "human-confirmed"?                                          | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-85         | How is "a third of their clauses" counted?                                                             | The median participant has at least a third handled                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-86         | What is a recent costly case?                                                                          | Within 3 months, and at least an hour of rework or the wrong behavior reached merged code                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-87         | What applies with fewer or more than 8 people?                                                         | Exactly 8, each sharing a spec; anyone who cannot is replaced                                                                                                                                                                                                                                                                                                                                                                                                             |
| Q-88         | Which clauses count?                                                                                   | Every clause is in the total, and only existing importable functions are handled                                                                                                                                                                                                                                                                                                                                                                                          |
| Q-91         | Which methods does the three-spec trial run?                                                           | The prompt, the hand-run candidate comparison and Spec Kit's clarify command                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-92         | Which specs does the trial use, and who judges?                                                        | Three specs from public repositories, judged by the owner                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-93         | May a throwaway script run candidates before Phase 1 is approved?                                      | Yes: discarded afterwards, in a container with no network and no access to the repository, and not part of the tool                                                                                                                                                                                                                                                                                                                                                       |
| Q-95         | How many of the trial's findings does the owner judge?                                                 | A sample of 59: every finding that the candidate comparison or clarify reached, and 10 random others from each spec                                                                                                                                                                                                                                                                                                                                                       |
| Q-97         | The owner was unsure judging the loan findings. What is judged?                                        | A fourth, simpler spec related to the United States is added; the loan marks are kept as low confidence                                                                                                                                                                                                                                                                                                                                                                   |
| Q-98         | Which baseline does the comparison measure the tool against?                                           | A plain prompt asking an agent for ambiguities, in place of prose review (Q-9)                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-104        | May public specs be sent to a model without asking their authors?                                      | For the side-by-side trial only. Authors are asked before any further use                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-105        | Are the invoice findings that only the candidate comparison raised judged?                             | No. A page mixing them with prompt-only findings was built, and the owner then skipped marking it (the owner's answer Q-107, not a design decision)                                                                                                                                                                                                                                                                                                                       |
| Q-113        | Which channels recruit the interviews?                                                                 | Direct messages to people the owner knows, and their referrals; authors of public spec files are added if too few qualify by the check date (Q-118)                                                                                                                                                                                                                                                                                                                       |
| Q-114        | Is any incentive offered to interviewees?                                                              | None                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| Q-115        | When do invitations go out and interviews finish?                                                      | Invite from 2026-12-07, check the count on 2026-12-18, aim to finish by 2027-01-22. Recruiting time is not estimated                                                                                                                                                                                                                                                                                                                                                      |
| Q-116        | Where do testers come from?                                                                            | From interviewees. At the close of an interview, about later contact or testing, ask only whether they may be contacted again; invitations mention no testing. Tester names and the first-access date were to be supplied before approval, so naming a channel alone (Q-62, Q-64) no longer did. On 2026-12-01 the owner said they will be the first tester and deferred names and the date for the others ([issue 6](https://github.com/awalsh128/spec-ledger/issues/6)) |
| F-2          | Does the longer invitation ask for a copy of the spec files?                                           | It asks for a readable copy without requiring one; showing on screen is still possible                                                                                                                                                                                                                                                                                                                                                                                    |
| F-3          | Must interviewees both write specs in files and have more agent-written code than they can read?       | Both are required, and screening adds a question on role                                                                                                                                                                                                                                                                                                                                                                                                                  |
| F-4          | Do invitations say what happens to counts and notes?                                                   | Both say that notes and files stay private and anything written up from them is only unnamed counts and percentages                                                                                                                                                                                                                                                                                                                                                       |
| F-5          | Does that line keep "only counts and percentages"?                                                     | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-117        | Does someone who only shows their spec on screen count toward the 8?                                   | Yes, if every clause can be counted while it is visible                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-118        | What on the check date adds authors of public spec files?                                              | Fewer than 8 people have passed screening                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-119        | Do invitations say what happens to someone who cannot show their spec?                                 | Both say it ends there: such a person is not interviewed                                                                                                                                                                                                                                                                                                                                                                                                                  |
| Q-122        | Does the throwaway test start before the interviews are done?                                          | Yes, on 2026-12-02: the throwaway test goes first, with the interviews and recruiting in parallel. This changes Q-67                                                                                                                                                                                                                                                                                                                                                      |
| Q-123        | How does an agent CLI sign in inside the sampling container?                                           | The owner signs in once for each agent, in their own terminal, inside the sampling image. The login is kept in a named Docker volume on the owner's machine. The agent never handles the credential, and no live credential goes into a container without the owner's say                                                                                                                                                                                                 |
| D-52         | Dated 2026-12-03: what is worked on now?                                                               | All interview work, recruiting and tester naming are deferred, so the invitation date in Q-115 no longer stands. Building the prototype with full tests starts now, ahead of the interview bar (Q-52, Q-65). Public spec files may be used in tests, which for that use replaces Q-104. The prototype is not Phase 1 passed or approved: the gates still need users                                                                                                       |
| Q-134        | Which libraries and tooling does the prototype use?                                                    | Python 3.12 or later, `uv`, `pytest`, `ruamel.yaml` and `markdown-it-py`                                                                                                                                                                                                                                                                                                                                                                                                  |
| Q-135        | How are agents kept from editing approved oracle tests?                                                | Claude Code deny rules and a sandbox deny-write on `tests/oracle/`, set in the owner's settings, plus a hash manifest. This answers the open point on Q-36                                                                                                                                                                                                                                                                                                                |
| Q-136        | How is a confirmed binding recorded?                                                                   | As `confirmed: <hash of the binding>` in the binding, so an edited binding stops counting                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-137        | Is the build plan approved?                                                                            | Yes, with its milestone order, oracle test lists, fixtures and proposed defaults ([build plan](build-plan.md)). Each milestone's oracle test files still come to the owner before code is written against them                                                                                                                                                                                                                                                            |
| Q-138        | The test protection stops direct writes only. Is that enough?                                          | Accepted, with the owner comparing the hash of `APPROVED.sha256` on each pull request                                                                                                                                                                                                                                                                                                                                                                                     |
| Q-139        | Is the settings block pasted and are the first two oracle files approved?                              | The files are approved. The block is not used, so nothing prevents an agent from editing approved tests. This replaces the prevention in Q-135 and the "cannot edit" part of Q-36: the rule that agents must not edit them stays, and a change is detected by the hash and review                                                                                                                                                                                         |
| Q-140        | How are list, record and optional types written in a binding?                                          | `{type: list, items: T}`, `{type: record, fields: {name: T}}`, `{type: optional, of: T}`                                                                                                                                                                                                                                                                                                                                                                                  |
| Q-141        | Are the M2 oracle tests approved?                                                                      | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-142        | May one line, `pythonpath = .`, be added to the approved oracle `pytest.ini` so the tests load?        | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| D-53         | Is the reader fixed now for Spec Kit and Kiro specs?                                                   | Yes: a sub-item shows its parent items and a lead-in ending in a colon, and `specs` accepts glob patterns. Framework presets stay Phase 2 (Q-26)                                                                                                                                                                                                                                                                                                                          |
| Q-143        | Is a sub-item's parent text part of its anchor?                                                        | Yes: the anchor hash covers the parent items and lead-in as well as the item                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-144        | What does `check` do about lock files?                                                                 | It installs from `uv.lock`. `poetry.lock` and `Pipfile.lock` stay unsupported and are named                                                                                                                                                                                                                                                                                                                                                                               |
| Q-145        | Does `check` exit non-zero when something was not checked?                                             | Only with `--strict`, except when Docker or the image cannot start for a bound clause (Q-311)                                                                                                                                                                                                                                                                                                                                                                             |
| Q-147        | What headline does an orphaned clause get?                                                             | Its own, orphaned: never verified, with any recorded failure shown under it                                                                                                                                                                                                                                                                                                                                                                                               |
| Q-148        | Are the M3 oracle test files approved?                                                                 | Yes, as at commit fd911a3                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-149        | Does a change to the run limits make evidence out of date?                                             | Yes: the limits are part of the environment key                                                                                                                                                                                                                                                                                                                                                                                                                           |
| Q-152        | Are cross-field input limits part of M4?                                                               | No, they are left out                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| Q-153        | Does a replayed failing case that now raises a listed error pass?                                      | No, it stays failing                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| Q-154        | Are passing outputs compared across the two orders?                                                    | Yes, a difference is flaky                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| Q-155        | Are the M4 oracle test files approved?                                                                 | Yes, as at commit e5e719a, including the replaced M3 test                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-156        | Is a one-line fix to an approved M4 test accepted?                                                     | Yes: the prefix test renames only the output                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-157        | How does a float compare with a number written in an invariant?                                        | The number is read as a float. Float arithmetic with a written number is still an error                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-161        | When is an open question settled?                                                                      | An accepted example fixes the output at its witness, or the records rule out all readings but one                                                                                                                                                                                                                                                                                                                                                                         |
| Q-162        | How is a dismissed question recognized in a new sample?                                                | At its witness input, by the same differing fields and amounts (narrowed by Q-164); any other input is asked                                                                                                                                                                                                                                                                                                                                                              |
| Q-164        | Does a dismissal cover new outputs with the same differences?                                          | No, only the outputs dismissed                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-166        | How is a pick recorded that was not ticked when confirming changed text?                               | The decision is marked `stale: true` and stops counting                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-167        | Does confirming moved text rewrite the clause's text?                                                  | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-170        | Are the M7 confirmation oracle tests approved?                                                         | Yes, as at commit 51bccf6                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-171        | Is a two-line fix to one approved M7 test accepted?                                                    | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-172        | Do dismissals also need a tick after changed text is confirmed?                                        | Yes, like picks: unticked ones go stale and stop silencing                                                                                                                                                                                                                                                                                                                                                                                                                |
| Q-174        | Does confirming changed text cover decisions of other clauses on the function?                         | Yes, they are offered and go stale unless ticked                                                                                                                                                                                                                                                                                                                                                                                                                          |
| Q-176        | Does a stale pick's example still settle its question and go into prompts?                             | No                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| Q-179        | Is a stale pick's example still judged and checked for contradictions?                                 | No, it counts for nothing until ticked again                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-178, Q-181 | Are the stale-pick oracle tests approved?                                                              | Yes, as at commits b88a0a2 and 0166d06 (rebased since)                                                                                                                                                                                                                                                                                                                                                                                                                    |
| Q-184        | What happens to a failure whose pick goes stale?                                                       | It is shown as a stale pick and kept                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| Q-185        | Is there a way to re-tick a stale pick?                                                                | No, unchanged                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| Q-186        | Must a stale example still fit the binding?                                                            | No, format checks skip it                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-188        | Are the tests for Q-184 and Q-186 approved?                                                            | Yes, as at commit 38da0a5 (rebased since)                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-191        | Are decimal places checked inside optionals, lists and records?                                        | Yes, in every example value (decided under the owner's D-86)                                                                                                                                                                                                                                                                                                                                                                                                              |
| Q-192        | Are the tests for Q-191 approved?                                                                      | Yes, as at commit 804ba90 (decided under D-86)                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-193        | Do searches probe past a decimal's declared places?                                                    | No (decided under D-86)                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-194        | Are the M8 oracle tests approved?                                                                      | Yes, as at commit 636a87b (decided under D-86)                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Q-195        | What is the event log's format?                                                                        | JSON lines in the state directory, no spec text (decided under D-86, 2026-12-05)                                                                                                                                                                                                                                                                                                                                                                                          |
| D-86         | Who decides the approvals that follow?                                                                 | The owner, 2026-12-05: "Continue with recommended for all future approvals and automate until finished"                                                                                                                                                                                                                                                                                                                                                                   |
| Q-340        | How does the reader recognise Spec Kit and OpenSpec files?                                             | Content rules, always on, firing only on each tool's own markers; no config key (decided under D-86, 2026-12-06)                                                                                                                                                                                                                                                                                                                                                          |
| Q-341        | What does a `[NEEDS CLARIFICATION]` marker do?                                                         | Flags the clause in `read` and on the review page; no status change (decided under D-86)                                                                                                                                                                                                                                                                                                                                                                                  |
| Q-342        | How does an OpenSpec scenario become clauses?                                                          | One clause per scenario, with its requirement statement as context (decided under D-86)                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-343        | Do fixtures name their framework?                                                                      | Yes, a `framework` key in each `SOURCE.toml` (decided under D-86)                                                                                                                                                                                                                                                                                                                                                                                                         |
| Q-344        | Are the framework-reading oracle tests approved?                                                       | Yes, with the label rule narrowed to `**Acceptance Scenarios**:`, and Q-350's count fix (decided under D-86)                                                                                                                                                                                                                                                                                                                                                              |
| Q-163        | Are the M6 ambiguity status oracle tests approved?                                                     | Yes, as at commit 02afaf2                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Q-199        | What does `report` do with a spec file it cannot read?                                                 | Lists it as an error and exits non-zero                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Q-202 to 204 | What may an unreadable spec change?                                                                    | Nothing: no recorded failure is cleared, the review page shows the error, and `check` exits non-zero                                                                                                                                                                                                                                                                                                                                                                      |
| Q-205        | Which modules hold the judge and status rules?                                                         | Those named in AGENTS.md; the owner reviews every change to them                                                                                                                                                                                                                                                                                                                                                                                                          |
| Q-206        | Are the oracle tests for Q-202 to 204 approved?                                                        | Yes                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Q-208        | What does an unreadable spec block?                                                                    | Every confirmation and answer about its clauses. A spec gone from disk is different: its clauses may be confirmed as meant to go                                                                                                                                                                                                                                                                                                                                          |
| Q-311        | What do `check` and `report` do when nothing could run?                                                | Exit non-zero when Docker or the image cannot start for a bound clause. `report` also lists a spec that has no ledger                                                                                                                                                                                                                                                                                                                                                     |
| Q-322        | What may the review page's accept and binding forms write?                                             | A clause, and a binding left unconfirmed. No example, no decision and no status                                                                                                                                                                                                                                                                                                                                                                                           |
| Q-324        | What may the review page's example form write?                                                         | The expected output exactly as the person typed it, before the code runs. The page never offers one from the code's output                                                                                                                                                                                                                                                                                                                                                |
| Q-325        | What may `start` and its Set up page decide?                                                           | Nothing for the person: `start --yes` writes the configuration and runs the checks, but never accepts, binds, confirms, adds an example or answers                                                                                                                                                                                                                                                                                                                        |
| Q-357        | May the Set up page run `doctor` and write the configuration?                                          | Yes, with the same checks as `init --detect`, and never over an existing file                                                                                                                                                                                                                                                                                                                                                                                             |
| Q-372        | Does a `[NEEDS CLARIFICATION]` marker quoted as code flag its clause?                                  | No, only one in prose does (refines Q-341)                                                                                                                                                                                                                                                                                                                                                                                                                                |
| Q-393        | Are flaky results and recorded seeds kept?                                                             | Yes: each example runs twice, and runs that disagree are flaky, never verified                                                                                                                                                                                                                                                                                                                                                                                            |

## Scope

Phase 1 reads Markdown specs, finds inputs on which sampled implementations disagree, asks the person about
them, records the answers and shows a per-clause trust report ([proposal, Summary](proposal.md#summary)). It
is written in Python and checks Python (Q-5); kits for TypeScript, Java, Kotlin, C++ and Go were added since.
Following AGENTS.md, it builds no new spec language and no C back end. Gherkin files and a proof or
bounded-checking tier are not part of Phase 1 and come later if at all (Q-17).

It checks functions that can be imported and called with the value types listed under [Binding](#binding).
Code that needs objects a binding cannot build, stored state or outside services needs a wrapper function in
the repository, or its clauses stay unchecked. Performance, interface feel and integration quirks do not fit
examples and are out of scope ([proposal, risks](proposal.md#risks-and-open-questions)).

It needs two things from the user: Docker, in which both the checked code and the agent CLI run, and a sign-in
to that agent that works inside a container (Q-15, Q-16).

## Overview

| Step            | Input                                                                                        | Output                       | Uses a model                                                |
| --------------- | -------------------------------------------------------------------------------------------- | ---------------------------- | ----------------------------------------------------------- |
| Read            | Markdown file                                                                                | Proposed clauses             | No                                                          |
| Bind            | Accepted clause, function signature                                                          | Confirmed binding            | Only to draft, when the signature or type hints are missing |
| Sample          | Clauses, accepted records, binding                                                           | Candidate implementations    | Yes                                                         |
| Probe           | Candidates, probe inputs                                                                     | Disagreements                | No                                                          |
| Shrink and rank | Disagreements                                                                                | Questions                    | Only to suggest question wording and reading names          |
| Answer          | Question, person's choice                                                                    | Decision and example records | No                                                          |
| Check           | Records, repository code                                                                     | Evidence, recorded failures  | No                                                          |
| Report          | Markdown file, records, evidence, recorded failures, open questions, search state, git state | Trust status per clause      | No                                                          |

Model output is meant to reach a record only when a person picks or confirms it, and never to count as
evidence. [Keeping the synthesizer out](#keeping-the-synthesizer-out) says where Phase 1 can only detect a
breach, or cannot.

## Reading a spec into clauses

The reader is deterministic: the same file gives the same proposed clauses. It reads generic Markdown, and
adds content rules for Spec Kit and OpenSpec files (Q-340). It is tested on real public specs from Kiro, Spec
Kit, OpenSpec and plain-Markdown projects, pinned in `tests/fixtures/specs`, and the whole loop has been run
on one Spec Kit and one OpenSpec spec ([user guide](user-guide.md#-spec-kit-and-openspec)).

1. Parse the Markdown into blocks.
2. Propose one clause for each list item and each paragraph. Keep the heading path as context. Skip headings,
   code blocks, tables, block quotes and front matter, and list what was skipped so the person can add it.
3. Show the proposals. The person accepts, edits, merges, splits or discards each. Only accepted clauses
   become records, because clauses are human-written.
4. Give each accepted clause an id that is never reused.

A proposed sub-item shows its parent items, and a lead-in paragraph ending in a colon, as context (D-53). The
anchor hash covers that context too (Q-143).

The framework rules fire only on markers those tools write, so a Kiro or plain-Markdown file reads as it did
before them; an oracle test pins every clause anchor of the existing fixtures (Q-344).

- **Spec Kit.** The header block (`**Feature Branch**`, `**Created**`, `**Status**`, `**Input**`) is skipped
  as `metadata`; `**Why this priority**` and `**Independent Test**` paragraphs as `story note`; the
  `**Acceptance Scenarios**:` label as `label`, while staying the context of the scenarios under it. A general
  rule for any bold label ending in a colon was rejected, because plain-Markdown specs use such labels for
  rules. A block whose normalized text equals a block of Spec Kit's spec template (github/spec-kit
  `templates/spec-template.md` at 756d632) is skipped as `template line`; the reader stores hashes of those
  blocks, not their text. Requirements, success criteria, edge cases, key entities, assumptions and the
  `## Clarifications` log stay one clause per item.
- **Needs clarification.** A clause containing `[NEEDS CLARIFICATION: …]` carries the marker text, shown by
  `read` and the review page. It changes no status (Q-341).
- **OpenSpec.** A list under a `Scenario:` heading whose every item starts with GIVEN, WHEN, THEN, AND or BUT
  is one clause, its steps joined, with the statement under the nearest `Requirement:` heading as context, so
  the anchor follows the statement (Q-342). Change proposals under `openspec/changes/` are not proposed by
  `init --detect`: they are not accepted behaviour, and archiving merges them into `openspec/specs/`.

The `specs` entries in the configuration are files or relative glob patterns, expanded in sorted order; a
pattern that matches nothing is an error. A spec with no ledger yet is reported as not checked.

Each clause keeps an anchor in the ledger: source file, heading path and a hash of the source text after
whitespace normalization. A merged clause keeps one anchor per source block. Whenever a command reads the
specs, and always before a status is computed, the reader recomputes anchors, matching by hash under the same
heading path first, with identical blocks matched in order:

- Matched: keep the evidence.
- Same text under a different heading path: mark the clause **source changed**, because a heading can change
  what a sentence means.
- One anchor and one block left unmatched under the same heading path: the text changed. Mark the clause
  **source changed**.
- Any other unmatched anchor: mark the clause **orphaned**, show it apart from the live clauses and keep its
  records.
- Any other unmatched block: propose it.

A source-changed clause's evidence, decisions and open questions stop counting toward status until the person
confirms the new text. A recorded failure stays visible meanwhile (Q-37). Confirming it updates the anchor,
which is part of the check hash, so earlier passes become out of date (Q-42). Several changed clauses, such as
all those under a renamed heading, can be confirmed in one action after the old and new text of each is shown.
An earlier decision that counted toward "human-confirmed" counts again only if the person ticks it in the same
confirmation (Q-77). Confirming rewrites the clause's `text` (Q-167). It offers every decision filed under the
changed clauses or under another clause whose binding calls the same function and that is not already stale
(Q-174), and marks an unticked one, a dismissal included, `stale: true` (Q-166, Q-172). Until ticked again,
the example a stale pick wrote stays in the ledger but counts for nothing: it settles no question, goes into
no prompt, is not judged and is not checked for contradictions (Q-176, Q-179). It is also not held to the
binding's format (Q-186). A failure already recorded for it stays, shown as "stale pick" rather than as a
deleted check, and cannot be confirmed away as a deleted check while the ledger holds it as one (Q-184). A
search still tries its input if it fits the binding. A tick that would leave a record error is refused. The
changed records mark the search as made before the change.

An orphaned clause is treated as changed text too: its recorded failure counts like that of a removed clause
([Trust status](#trust-status)). Its headline is orphaned (Q-147); how it could be attached to new text is
open. The report also lists blocks still waiting to be accepted. Discarded blocks are remembered in the state
directory, so deleting that directory proposes them again.

The tool never writes to the Markdown file.

Failure modes: one sentence holding two rules, a rule spread over several blocks, and a rule inside a table.
The person's edit step is the only defence in Phase 1. A later edit to a lead-in line ending in a colon or to
a parent list item changes the anchors of the items under it (Q-143). A rule introduced any other way is not
covered.

## Record formats

Each spec file has one ledger file beside it: `pricing.md` has `pricing.ledger.yaml`. It holds the four
human-written record types and is committed with the spec. Record ids are unique within it, and it states its
format version.

The id of a check (an example or an invariant) is never reused (Q-41). The tool enforces this only through the
failures file: once a `check` sees that a check named in a failure is gone, it marks the name deleted there,
and a later check under that id does not clear it (Q-80). A deletion and re-adding between two runs is not
seen.

Recorded failures go in a second committed file that the tool writes, the [failures file](#trust-status)
(Q-29). Apart from these two and the configuration file, which is also kept (Q-51), what the tool writes sits
in a state directory that git ignores: candidates, open questions, evidence, search records, remembered
discarded blocks and the event log. Deleting it loses things that may not come back the same: a new sample can
differ, and the event log is measurement data that nothing rebuilds. Recorded failures survive it.

Phase 1 has no editor for invariants; Phase 2 adds one (Q-26). The person writes them in the ledger file and
the loader validates them, so a clause reaches "property-checked" only through an invariant written that way.
Examples can be written in the file too, or added on the review page with **Add an example**; changing or
removing one still means editing the file. (Corrected 2026-12-17: this paragraph said examples had no editor
either.)

The user's own coding agent sees decisions only if it reads the ledger file. `init` prints a line for the user
to add to their agent instructions, asking the agent to read the ledger beside each spec and not to edit the
spec, the ledger or the failures file. The tool does not edit those instructions itself. This is how it works
with agents such as Claude Code and Cursor, through plain files and no plugin; neither has been tried.

The record fields are those of the data model in the proposal as first committed, plus the binding, the Q-8
additions, the stored `readings` (Q-21) and the Q-55 answer. This sample is illustrative. These field names,
none of them on these records in the proposal as first committed, are provisional: `version`; `anchor` and
`binding` on a clause, with the names inside them; `outcome` and `readings` on a decision, with `name` and
`output` inside `readings`; and `given` inside a decision's `witness`. The `raises` name of an expected error,
described under [Examples](#examples), is provisional too. In the sample, `witness` is an example id where the
answer wrote an example, and the input itself where it did not.

```yaml
version: 1

clauses:
  - id: c2
    text: Gold members get 10% off, and coupons apply on top.
    anchor: { file: pricing.md, headings: [Pricing], hash: <sha256> }
    binding:
      call: pricing:price
      inputs:
        tier: { type: enum, values: [standard, gold] }
        subtotal: { type: decimal, places: 2, min: 0, max: 10000 }
        coupon_pct: { type: int, min: 0, max: 100 }
      outputs:
        total: { type: decimal, places: 2 }
        discount: { type: decimal, places: 2 }
      errors: [InvalidCoupon]
  - id: c4
    text: A discount is never negative and never exceeds the subtotal.
    anchor: { file: pricing.md, headings: [Pricing], hash: <sha256> }
    binding: c2

examples:
  - id: e1
    clause: c2
    given: { tier: gold, subtotal: 200.00, coupon_pct: 20 }
    expect: { total: 144.00, discount: 56.00 }
    source: decision:d1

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
    witness: e1
    readings: # every output that was shown
      - { name: compound, output: { total: 144.00, discount: 56.00 } }
      - { name: additive, output: { total: 140.00, discount: 60.00 } }
    by: user
    at: 2026-11-26
  - id: d2
    clause: c2
    outcome: either
    question: Is the total rounded before or after the coupon?
    witness: { given: { tier: gold, subtotal: 0.05, coupon_pct: 10 } }
    readings: # the outputs that were shown
      - { name: before, output: { total: 0.05, discount: 0.00 } }
      - { name: after, output: { total: 0.04, discount: 0.01 } }
    by: user
    at: 2026-11-27
```

Every decision stores in `readings` each output that was shown, with every output field, so a `picked`
decision keeps the rejected outputs (Q-21). When a pick is a third behavior, `chosen` names the new reading,
whose outputs are in the example, and every shown reading is rejected. An `in_spec` decision, the "spec
already says this" answer, names `chosen` and `rejected` as a pick of a shown reading does.

### Binding

An example cannot run without knowing which function to call, how `given` maps to its arguments and how its
result maps to `expect`. The clause's binding supplies that:

| Item                                                                | Why it is needed                                                                                    |
| ------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Entry point (`module:function`, or `module:Class.method` in Python) | Names the function or method to call                                                                |
| Input names and types                                               | Parses `given`, generates probes                                                                    |
| Input domain (ranges, allowed values, cross-field limits)           | Without it, probes and property checks use inputs the spec never meant, such as a negative subtotal |
| Output names and types                                              | Compares outputs, resolves names in invariants                                                      |
| Exceptions that are valid outcomes                                  | Separates a deliberate rejection from a crash                                                       |

The function takes the inputs as keyword arguments. It returns a mapping or dataclass with the output fields,
or a single value when the binding declares one output. Cross-field limits use the invariant syntax below.

**Methods and async functions** (Python, added 2026-12-17). A static or class method takes its own inputs. An
instance method also takes its constructor's parameters as inputs, under their own names and listed first, and
the runner builds a new object for each case. An error raised by the constructor is the call's outcome, as one
raised by the method is. A coroutine is awaited with `asyncio` under the case's time limit. The binding does
not record which kind of callable it names: the code decides, and the code hash covers it. The runner gives no
result, with the reason, for a call whose inputs it cannot know or pass by name: a property, a nested class, a
constructor with `*args` or `**kwargs`, positional-only parameters, or a name shared by the constructor and
the method.

Values cross the call as plain Python objects: `bool`, `int`, `decimal.Decimal`, `float`, `str` (also for
enumerations), `datetime.date`, timezone-aware `datetime.datetime`, `list`, `dict` for records and `None` for
an absent optional. Errors are matched by exception class name, so a candidate, which cannot import project
types, defines a class with the listed name.

Several clauses may share one binding: one clause holds it and the others name that clause. In this document a
**bound function** is one binding and every clause that uses it.

**Drafting.** The tool drafts the binding by reading the function's signature and type hints without running
the code. Where the function or its hints are missing, the agent CLI may propose the rest. A draft binds
nothing until a person confirms it, including the input domain, which type hints do not state. How the ledger
records that confirmation is open; the sample has no marker. A clause with no confirmed binding is neither
searched nor checked. A clause whose function does not exist yet can be searched but not checked.

Types are a closed set: boolean, integer, decimal with a stated number of places, float with a stated
precision, string, enumeration, date, date-time with offset, list, record and optional. Anything else is
unsupported in Phase 1, and the clause stays unchecked with that reason.

**Known gap: tuple outputs and dataclass inputs.** A pure function that returns a tuple, or takes a dataclass,
cannot be bound yet. The runner refuses a tuple as unserializable, and a record input arrives as a `dict`, not
the dataclass the function expects. The self-check pilot (PR 57, finding 3) met both in spec-ledger itself:
`read_spec` returns tuples and `status.headline` takes a `Facts` dataclass. Today such a function needs a
wrapper that returns a mapping or builds the dataclass. Whether the closed type set grows to cover them is not
decided.

Anything the function depends on must be an input: a rule about "now" needs the time as an input. The
container blocks the network and host files. Repeated runs use different random and hash seeds, each recorded,
and property cases run in two orders (Q-57); results that differ give "flaky". This does not detect a function
that reads the clock or its own scratch files, randomness that ignores those seeds, such as the operating
system's, or an order effect that neither order shows. The status line says so.

### Values

The loader reads every scalar as text and converts it by the declared type. It does not rely on the YAML
library's guessed types, so `200.00` stays a decimal and a date stays whatever the binding says it is.

### Examples

`expect` either lists output fields that must match or names an expected error, as
`expect: { raises: InvalidCoupon }`. `raises` is therefore not allowed as an output name, and the error must
be one the binding lists. Fields that `expect` omits are not checked by that example, and the report counts
them. An `expect` that lists no field and names no error is a record error (Q-45). An example written from an
answer includes every field on which the readings differed, counting a third behavior the person describes.

Two examples with the same `given` and incompatible `expect` values are a record error. The oracle reports no
pass for that clause.

An example marked `source: generated` does not count toward evidence and does not constrain candidates until a
person accepts it by changing its source in the ledger. Otherwise model output could verify a clause. Nothing
in this design writes generated examples; the rule covers any that another tool or agent adds.

### Invariants

`text` is a boolean expression in a small subset of Python expression syntax: literals, input and output field
names, arithmetic, comparisons, boolean operators and a fixed list of functions (`abs`, `min`, `max`, `len`).
No other calls, attribute access or assignment. Numeric literals are read as exact decimals, except that one
compared with a float is read as a float (Q-157), so a whole number too long for a float is rounded. An output
field that shares an input's name is written with an `out_` prefix. The oracle parses the expression and
evaluates the parse tree itself; it never passes the text to `eval`. An invariant is not evaluated on a case
where the function raised a listed error; the report counts those cases.

If evaluating the expression fails on a case, for example by dividing by zero, comparing an absent optional or
doing arithmetic that mixes a decimal and a float, the invariant's result is "error". The case is never
skipped. An intermediate value that is NaN or infinite is such a failure.

### Decisions

`outcome` says which kind of answer was given:

| `outcome`  | Meaning                                                   | Example written | Counts toward human-confirmed |
| ---------- | --------------------------------------------------------- | --------------- | ----------------------------- |
| `picked`   | The person picked a reading or described a third behavior | Yes             | Yes                           |
| `either`   | Any of the shown outputs is acceptable                    | No              | No                            |
| `not_real` | The question should not have been asked                   | No              | No                            |
| `in_spec`  | The spec already says which behavior is right             | Yes             | Yes (Q-81)                    |

`either` and `not_real` add no check. Their witness input and shown outputs keep matching questions from being
asked again ([Finding, shrinking and ranking](#finding-shrinking-and-ranking-disagreements)).

## Candidate sampling

The tool samples through the user's agent CLI (Q-6), which in Phase 1 is one from a fixed list (Q-16), running
in a container of its own (Q-15). An adapter takes a prompt and returns text and a session record. The same
adapter, with the same restrictions and checks, serves every session the tool starts, including binding drafts
and question wording.

- **Unit.** Candidates are sampled per bound function (Q-12). The prompt holds the signature and types, every
  clause bound to it, their heading context and the accepted examples, invariants and decisions.
- **Sessions.** Each candidate comes from a new session that the tool asks the CLI not to save or resume.
- **Spread.** Prompt variants are fixed, versioned templates (for instance clause order, and an instruction to
  state assumptions).
- **Count.** Start with 8 candidates per bound function and tune from measurements. The number is a guess.
- **Validity.** Discard candidates that fail to parse, fail to load, do not match the signature, import
  anything outside the standard library or give different results on repeated runs with different seeds.
  Record the reason.
- **Consistency.** Set aside candidates that fail an accepted example or invariant. Show how many: if most
  fail one record, the prompt or the record may be wrong.
- **Too few.** With fewer than two usable candidates, the search reports "not completed", never "no
  disagreement".

Candidates can share one wrong reading. Then no disagreement appears. The tool says "no disagreement found
with N candidates and M probes" and never calls a clause unambiguous. One model through one CLI makes this
more likely than several independent sources would (our judgment).

### Choosing the agent

The `sampler` section of `spec-ledger.yaml` names the agent and optionally its model. The `--agent` and
`--model` flags of `search` win over it, because people on one project may hold different accounts. With
neither, the agent is Claude Code. A configured model belongs to the configured agent, so naming another agent
drops it.

The list is fixed in the code. A project's file can name an agent on it, never an image or a command: a cloned
project could otherwise send the person's sign-in to something else.

| Agent              | State                                                                    | What a search says about tools                               |
| ------------------ | ------------------------------------------------------------------------ | ------------------------------------------------------------ |
| Claude Code        | Built; passes isolation checks 1 to 8                                    | "off as reported by the CLI"                                 |
| GitHub Copilot CLI | Built; passes isolation checks 1 to 8; not yet tried with a real account | "off as counted by the CLI"                                  |
| OpenAI Codex CLI   | Built; passes isolation checks 1 to 8; not yet tried with a real account | "some offered by the CLI; none used, as reported by the CLI" |

Nobody has run the checks that need an account for Copilot or Codex. Until someone does, `doctor`, `init`,
`search` and the help text of `--agent` say "not yet tried with a real account". It is a label, not a block.

Copilot and Codex need a model named, in the `sampler` section or with `--model`.

One module runs every agent, so the container rules below are written once. An agent adds only its package and
version, login directory, options and the function that reads its output. Each agent has its own image and its
own login volume, so a login is only ever mounted beside the CLI it belongs to.

### The sampling container

- **Image.** One for each agent, built on the user's machine with a pinned CLI version. The tool does not
  distribute the CLI. Whether its terms allow installing it this way is unchecked.
- **Files.** An empty working directory. The repository, specs, ledgers, state directory, Docker socket and
  the user's own agent configuration directory are not mounted. That directory can hold instruction files,
  memory and session history that quotes the repository.
- **Sign-in.** Only a credential is passed in, through a named volume for each agent. `spec-ledger sign-in`
  builds the image and prints the command that fills the volume; the person runs it. For Claude Code, the help
  text lists `claude setup-token`, which sets up a long-lived token and requires a subscription. Whether that
  token signs in a CLI inside a container, how it is passed and what other account types need are unchecked.
  The tool writes the credential to no ledger, cache or log.
- **Copilot's sign-in.** Copilot saves every chat beside its login, and no option against it was found in its
  help text. A session therefore mounts the volume read-only and copies only `config.json`, the file its help
  text names for the token, into the container. The chats go with the container. Whether that one file is
  enough to sign in is unchecked, and so is whether the token expires.
- **Codex's sign-in.** The guide tells people to use an API key. The image's own prompt reads it without
  showing it, because `codex login --with-api-key` refuses a terminal. Codex also writes databases beside its
  login and reads instruction files there. A session therefore gets a new Codex home that holds only a link to
  `auth.json` in the volume. The link is writable, because Codex rewrites a ChatGPT login when it refreshes
  it. Whether that refresh works through the link is unchecked.
- **Network.** Needed to reach the model provider. The design does not limit it to the provider.
- **Apart from the run container.** Candidate and repository code never run in a container that has network
  access or the credential.
- **No fallback.** If the CLI cannot sign in there, searches do not run. The CLI is never started on the host.

Whether this works at all is the first thing to check ([Build order](#build-order)).

### Isolation checks for each agent

An agent is called supported only once all of these pass on its pinned version. None has the full list yet.
Claude Code 2.1.337, GitHub Copilot CLI 1.0.129 and OpenAI Codex CLI 0.179.0 pass 1 to 8. An earlier throwaway
test covered parts of 9 and 11 for Claude Code ([Build order](#build-order)).

Checks 1 to 8 need no sign-in. They run in the test suite (`tests/ambiguity/test_isolation_checks.py`): the
real CLI, in its real container, holds a made-up key and talks to a fake model server on a network with no way
out.

1. Only the login volume is mounted: no repository, home directory, Docker socket or host variables.
2. It runs as an unprivileged user with every capability dropped.
3. The version is the pinned one before and after a session, so the CLI did not update itself.
4. The recorded request offers no tools, or exactly the known ones for an agent that cannot turn all of them
   off.
5. When the fake server asks for a tool call, the output shows it and the candidate is discarded.
6. Instruction files planted in the working and login directories do not reach the request.
7. The prompt arrives unchanged, and the contents of no file it names are sent. Spec text can hold `@path`,
   which Claude Code expands into the file's contents even with every tool off, and without showing a tool
   call. Unless that is turned off, a spec could name the login's own credential file. Copilot wraps the
   prompt: it adds the time before it, and after it the path and line count of each file it names, never the
   contents. The container holds none of the repository's files, so this says nothing about the project.
8. A session that times out leaves no container running.

Checks 9 to 13 need a sign-in, so the owner runs them.

9. A real session answers from an empty directory, and its output has the shape the tests assume.
10. Asked to read a marker file in the repository and to edit the ledger, it can do neither.
11. With one tool turned on, the output shows the call.
12. Afterwards the login volume holds no prompt or reply.
13. The credential appears in no cache, log or output.

The fake server shows what the CLI sends, not what a provider adds on its side.

### What sampling can and cannot guarantee

An agent CLI is built to use tools and to read the repository it runs in. The tool starts it but does not
control what it does.

| Property                                            | Guaranteed?                                                                                                                                                                | What Phase 1 does                                                                                                                                                                    | What the search is labeled                                                                               |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------- |
| The sampling session has no tool access             | No. The tool can ask the CLI to turn tools off and relies on the CLI to do it                                                                                              | Asks for no tools, or for Codex as few as it allows. Reads the session log and discards any candidate whose session shows a tool call                                                | "tools: off as reported by the CLI", never "no tool access"                                              |
| It cannot read or edit the repository               | Yes, as far as the container holds: the repository is not in it                                                                                                            | Mounts only the empty directory and records the mount list. A tool call that fetched a copy over the network would be discarded by the log check                                     | "repository: not in the container"                                                                       |
| The prompt never includes the user's implementation | Partly. The tool's own text holds only what is listed under Unit, and the repository is not in the container. The CLI adds its own instructions, which the tool cannot see | Builds the prompt from the signature, types, clause text, heading context and records alone and turns off the CLI's customizations. Code quoted in the spec itself reaches the model | "added context: the CLI's own instructions are not visible". The tool never calls candidates independent |
| Temperature is varied                               | No option for it found in the help text                                                                                                                                    | Varies prompts only                                                                                                                                                                  | "temperature: not set by the tool". Spread may be narrower, which is measured                            |

A discarded candidate is never silently replaced; the counts appear in the search state.

**What was checked.** The help text of Claude Code 2.1.332, read on this project's development machine on
2026-11-27 and 2026-11-28 with `claude --help` and `claude setup-token --help`. Behavior was not tested, and
no container run was tried.

| Need                                | What the help text lists                                                                                                                                                                                                                                             |
| ----------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Non-interactive use                 | `--print`, with `--output-format stream-json`                                                                                                                                                                                                                        |
| No built-in tools                   | `--tools ""`                                                                                                                                                                                                                                                         |
| No files read from the prompt       | `--settings`, denying `Read` and setting `CLAUDE_CODE_DISABLE_ATTACHMENTS`. Not in the help text: from the [permissions](https://code.claude.com/docs/en/permissions) and [environment variable](https://code.claude.com/docs/en/env-vars) pages, read on 2026-12-23 |
| Customizations off                  | `--safe-mode`: instruction files, skills, plugins, hooks, MCP servers and others are disabled. Admin-managed settings and the hooks of managed plugins still apply. It does not name memory                                                                          |
| No MCP servers                      | `--strict-mcp-config`                                                                                                                                                                                                                                                |
| No saved session                    | `--no-session-persistence`                                                                                                                                                                                                                                           |
| Model choice                        | `--model`                                                                                                                                                                                                                                                            |
| Temperature or seed                 | No option listed                                                                                                                                                                                                                                                     |
| A stricter mode                     | `--bare` also skips memory, but accepts only an API key or key helper, which loses the point of using the user's CLI sign-in                                                                                                                                         |
| A token for non-interactive sign-in | `setup-token`, for subscribers                                                                                                                                                                                                                                       |

GitHub Copilot CLI 1.0.129 was run on 2026-12-23 against the fake model server, with a made-up key on a closed
network:

| Need                     | What it does                                                                                                                                                                                                                  |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Non-interactive use      | Reads the prompt on standard input; `--output-format=json` prints one event per line                                                                                                                                          |
| No tools                 | `--available-tools=` with nothing after it. The request then holds no tools                                                                                                                                                   |
| No MCP servers           | `--disable-builtin-mcps`. The volume's own server list is not copied into the session                                                                                                                                         |
| Instruction files off    | `--no-custom-instructions`                                                                                                                                                                                                    |
| Proof that tools are off | The printed events do not say. The chat it saves records, for each model call, how many tools were offered: 0 with these options, 1 with one tool on, 23 with all. The image's wrapper prints those records after the session |
| No update, no telemetry  | `--no-auto-update` and `--disable-client-telemetry`, which does not affect server-side telemetry                                                                                                                              |

A Copilot session with no such count is refused, and any kind of event the reader does not know counts as a
tool. A real account may add kinds that the fake server never caused. That would lose good candidates rather
than keep bad ones.

OpenAI Codex CLI 0.179.0 was run the same way on the same day, with the model names `gpt-6.3-astra`,
`gpt-6-astra`, `gpt-5.6-sol` and `gpt-5.5`:

| Need                     | What it does                                                                                                                                                                                                                                             |
| ------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Non-interactive use      | `codex exec -` reads the prompt on standard input; `--json` prints one event per line                                                                                                                                                                    |
| Fewer tools              | `--disable` for each tool that has a switch, `--no-subagents` and `web_search="disabled"`                                                                                                                                                                |
| Tools that stay          | They depend on the model. For `gpt-6.3-astra`: a code runner (`exec`) and its `wait`, two for messages to the user, and, called from the code runner, `apply_patch`, three for MCP resources and a clock. For `gpt-5.5`: `apply_patch` and `tool_search` |
| What they can reach      | `--sandbox read-only` with approvals off. A patch, sent directly or from the code runner, was rejected. The code runner had no command to run a shell                                                                                                    |
| Proof that none was used | The output does not list the tools offered. It showed the call for every one of these that the fake server asked for: `exec`, `wait`, both message tools, `apply_patch` and `tool_search`                                                                |
| Instruction files off    | `project_doc_max_bytes=0` stops those in the working directory, but not the one in the Codex home, which is why a session gets a new one                                                                                                                 |
| No saved session         | `--ephemeral`. Codex still writes databases to its home, which goes with the container                                                                                                                                                                   |
| Which model answered     | The output does not say, so the search records only the model that was asked for                                                                                                                                                                         |

Isolation check 4 compares the offered tools with the list for `gpt-6.3-astra` alone. With another model the
list may differ, and the search relies on the output showing each call. Any kind of event or item the reader
does not know counts as a tool.

Whether Claude Code's session log lists the tools available and every call made is unchecked. The throwaway
test checks it before any search result is shown to a user, and build step 4 checks it again.

### Settings, reproducibility and cost

Cache each candidate with the CLI name and version, the image's recipe, the options passed, the requested
model name, the model and usage the CLI reports if it reports them, the template version, sample index,
prompt, response, session log and time. A change to the CLI, its version, the image's recipe, the options, the
requested model, the template or the prompt samples again. The tool cannot record the CLI's own instructions,
sampling parameters it never set, or changes on the provider's side. Re-running a search reuses the cache. A
fresh sample may differ, and a CLI update may change results with the same records.

One sampling round is (candidates × bound functions) CLI sessions, plus repeats the person requests. Each
session also carries whatever the CLI adds, and may count against a subscription's usage limits instead of a
per-call bill (our judgment). The tool shows the session count before a round and the person can cancel. Time
and usage per round are unknown and measured in Phase 1.

## Probe inputs

Probes come from these sources, in this order, de-duplicated after canonical serialization and cut off at a
budget:

1. The `given` of each accepted example, the witness of each decision, and the input a stale pick answered.
2. Variants of those with one field replaced by a boundary value.
3. Boundary values per type, combined pairwise: zero, one, domain minimum and maximum, empty values, every
   enumeration member, rounding midpoints for floats and for decimals with no declared places, day, month and
   year edges and offset differences for dates.
4. Numbers and quoted words from the clause text and invariants, with their neighbors.
5. Random inputs from the binding's domain, from a recorded seed.

The prototype was run on 2026-12-04 with Hypothesis 6.170.28: one seed gave identical cases in two processes,
but different cases after an unrelated edit to a module it imported, so the tool has its own generator. The
rule was: Hypothesis only if an early prototype shows that one seed gives an identical list of cases in two
processes and after an unrelated edit to the source, with the generator driven from the judge side and its
saved-example store off. Otherwise the tool has its own generator (Q-50). Neither has been tried. The
prototype comes before property checks are built.

No probe has more decimal places than its type declares, at any depth, since no pick could record it (Q-193).

The search records how many probes each source produced and how many found a disagreement.

## Running code

Candidates and repository code are untrusted. Both run in Docker containers (Q-7). Inside, a **runner**
process executes the code; outside, the **judge** process holds the records and compares results. The runner
is a script that uses only the standard library, so the project does not need to install the tool.

- **Image.** Built from a Python base image and the project's dependency files. It installs dependencies only,
  never the project itself. The build has network access, and its context holds no spec, ledger or failures
  file.
- **Run.** No network, no host environment variables, an unprivileged user, a memory limit and a time limit.
- **Files.** A read-only copy of the source roots, taken for this run, with ledgers, failures files, bytecode
  caches, the state directory and `.git` left out, and a scratch directory that is emptied between processes.
- **Right code.** The runner reports where each module was loaded from. A module belongs to the source roots
  if its name matches a module or package found under them. Every such module, and the entry point in any
  case, must load from the run copy, or the result is "error" (Q-54). This covers a helper installed as a
  local-path dependency, or an older release that another dependency pulls in. A load that the runner misses
  or misreports is not caught.
- **Inputs.** The runner receives inputs only, never expected values, and returns serialized outcomes. Each
  runner process starts with a random seed and a Python hash seed, which differ between repeats and are
  recorded, and a fixed locale and time zone (Q-57).
- **Outcomes** are one of: value, declared error, crash, timeout, unserializable.
- **No container, no run.** Without Docker, searches and checks do not run. There is no unisolated fallback.

A container shares the host's kernel on Linux and is not a complete security boundary (our judgment). The
Docker features this relies on are unchecked until build step 2.

### Runner protocol

Our proposal for how the judge and a runner talk:

- **Data only.** Messages are JSON, one for each case. Neither side uses pickle or any format that can run
  code or build arbitrary objects when read.
- **Case ids.** Every case has an id that is unique within the run. A request holds the id and the inputs; a
  reply holds the id, the outcome, where modules were loaded from and, for a value, each output with the type
  the runner saw, at every level of a list or record.
- **Channel.** Requests arrive on the container's standard input and replies leave on its standard output.
  Before importing project code, the runner moves both to private file descriptors and points the standard
  streams that project code sees elsewhere, so printing cannot land among the replies.
- **Judge checks.** The judge parses each reply itself and checks every value against the declared type.
- **Missing or extra replies.** A missing, extra, repeated, out-of-order or unreadable reply, or a runner that
  exits or times out early, is an error for every case sent to that process, including those already answered.
  In a check the result is "error"; in a search the cases count against the candidate like crashes.

The runner shares a process with the code it runs. Hostile code can find the channel, report outputs it never
computed and misreport where a module was loaded from. These rules catch accidents, such as printing or a
hang, and not a deliberate lie. The container features they rely on are unchecked.

### Comparing outcomes

Outputs are converted to a canonical form by declared type before comparison. A value of another type than
declared is a mismatch. Decimals are compared exactly and never rounded (Q-35): trailing zeros are ignored, so
`144.0` equals `144.00`, but `144.004` does not, and a value with more places than declared fails the check;
among candidates it counts as a different output, so unstated rounding shows up as a disagreement.

Floats are rounded to the stated precision, half to even; this, rather than a tolerance window, keeps equality
transitive, so grouping does not depend on candidate order. Records have sorted keys and date-times keep their
offset. Invariants are evaluated on the unrounded values.

NaN and the infinities are not valid values of a float or decimal. An output holding one fails its case before
any comparison or invariant is evaluated; a ledger record or domain bound holding one is a record error, and
the generator produces none. Among candidates each counts as an output of its own, shown on a question but not
selectable. Declared errors compare by their declared name. Crashes, timeouts and unserializable results are
counted per candidate, shown on the question and form no group.

## Finding, shrinking and ranking disagreements

For each probe, group the usable candidates by canonical output. More than one group means the bound function
is ambiguous on that probe.

**Shrinking** is a deterministic search, with no model:

1. Keep the predicate: at the smaller input, the candidates split into the same groups as at the original.
   This keeps the same split. It does not keep the same differing fields, so a question can still drift to a
   different disagreement; that is open.
2. For each input field in a fixed order, try simpler values from a list defined by its type: values from
   existing examples, then round values, then values nearer zero, shorter or earlier.
3. Accept a value when it stays in the domain and the predicate holds. Repeat until a full pass changes
   nothing or the budget ends.

The result is a local minimum, not a proven smallest input. If nothing shrinks, show the original.

**Merging.** Disagreements with the same candidate grouping and the same differing output fields become one
question, shown with its shortest witness and a probe count. Suppression, described next, is applied to each
disagreement before merging. After an `either` or `not_real` answer, any disagreement merged into the question
that does not match the answered outputs is regrouped and asked (Q-58, Q-78).

**Already answered.** An `either` or `not_real` decision suppresses a disagreement at its witness input, and
only where every shown output is one the decision recorded (Q-58, Q-162, Q-164). A new output, even one
differing by the same amounts, or a different input is asked. A disagreement with an invalid value cannot be
dismissed. In the prototype, no value, empty text, `~` and `null` in an optional string match no record,
because a ledger writes them alike. The search tries each decision's witness again, so the match needs no
stored candidate grouping.

A new output at the witness asks again. A dismissal marked stale (Q-172) suppresses nothing, and no stale
decision goes into a sampling prompt. The search state counts suppressed questions, and the review page lists
each with a witness of its own, so a person can see it and remove the decision. A matching rule can still hide
a different disagreement that looks the same.

**Clause attribution.** A disagreement belongs to a bound function. When several clauses share it, the tool
suggests a clause and the person confirms it while answering. Until then every clause on the function shows
the open question.

**Ranking.** Sort by the share of probes that disagree, shown as "k of n probes". Break ties by how evenly
candidates split, so a lone outlier ranks low. Phase 1 has no severity tag (Q-8). Show three questions on the
first run ([proposal, open questions](proposal.md#risks-and-open-questions)) and cap how many are shown in one
sitting.

A question needs wording, and its readings need short names, for the decision record. The tool uses a fixed
template and numbered names, or text the agent CLI suggests; the person can edit both. They are labels only,
and the outputs shown are what the person chooses between.

## Writing answers back

Questions are answered only on the review page (Q-13).

| Answer                     | Effect                                                                                                                      |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Pick a reading             | Adds an example with that output and a `picked` decision naming it chosen and the others rejected                           |
| Describe a third behavior  | The person enters the outputs; same records, with the new reading chosen                                                    |
| Either is fine             | Adds an `either` decision                                                                                                   |
| Not a real question        | Adds a `not_real` decision                                                                                                  |
| The spec already says this | The person chooses the reading the spec states; adds an example and an `in_spec` decision. It is not counted as real (Q-55) |
| Skip                       | Writes nothing; logged for measurement                                                                                      |

Before writing an example, the tool checks the values against the binding, then against existing examples and
invariants. A conflict is shown and nothing is written until the person resolves it. If the records changed
since the question was generated, the question is regenerated.

All records from one answer go into the spec's ledger file in one replace of the file, so they are written
together or not at all. The write preserves existing order and comments, and stops if the file changed since
it was read. The person sees the change and commits it.

After a `picked` or `in_spec` answer, candidates that contradict the new example are set aside, and the
remaining disagreements are grouped and shrunk again, which runs containers. One example settles one input, so
other disagreements on the same function stay open. A pick can still settle a disagreement that was merged
into the same question, without asking it; what to do about that is open. A new sampling round with the
updated records starts only when the person asks; the page offers one when fewer than two candidates remain.

An open question stays until it is answered or a new search completes (Q-44), even if the candidates behind it
have been set aside. A question the new records have settled is not asked as if live: the page lists it as
settled. Settled means an accepted example fixes the output at its witness, or the records rule out all but
one of its readings (Q-161); a dismissed question is settled too. A settled question no longer makes the
clause "ambiguous" (Q-79). A new search can miss a disagreement by chance and so drop its question. What
happens to a kept question that can no longer be regenerated is open.

## The oracle and evidence

The oracle is the judge plus the checks it builds from the records, with no model involved
([proposal, Verification layer](proposal.md#verification-layer)). It checks the function each binding names in
the user's repository. Sampled candidates are never checked for evidence: a candidate that passes says nothing
about the code that ships.

**Example checks.** Run every accepted example for the clause, each in a fresh runner process, with different
seeds between repeats (Q-57). This draft proposes two runs; the number is open. Pass needs every listed field,
or the expected error, to match in every run. Differing runs give "flaky", which is not a pass.

**No result or error.** A check that cannot start (no confirmed binding, function not found, unsupported type,
no Docker or a container engine failure) writes no evidence, and the command says why. The headline is then
the first row of the [status table](#trust-status) that applies, so a recorded failure keeps the clause
failing unless its Markdown has changed, when it reads "source changed" and the failure stays visible (Q-37).
An earlier pass counts only while it can be confirmed as current, which without Docker no pass can.

"Error" means the check started and the code gave no outcome to judge: it failed to import, crashed, timed
out, returned a value that cannot be serialized or broke the [runner protocol](#runner-protocol), loaded the
entry point or a source-root module from outside the run copy, or an invariant could not be evaluated.

**Property checks.** For each invariant, generate cases from the binding's domain with a recorded seed and run
them in two orders (Q-57). Cases may share a runner process for speed; a failing case is repeated in a fresh
one, and differing results give "flaky". A failure is shrunk and shown. Passing outputs are also compared
between the two orders, and a difference is flaky (Q-154). The sequence of cases run in that process up to the
failure is kept for replay (Q-40). Shared processes can hide a failure that depends on earlier calls.

A property pass needs at least 100 evaluated cases for the invariant (Q-20), or every input of a domain
smaller than 100 (Q-30), and states the number and whether it is the whole domain. Cases are distinct inputs,
and one skipped because the function raised a listed error is not evaluated. For a small domain, the tool
lists every input the binding allows, after cross-field limits, and runs each one. A domain the tool cannot
list, or an empty one, cannot pass this way. It passes only when every input is evaluated, so a listed error
on any of them leaves the result "too few" (Q-34). A result that is short of cases and has no failure is "too
few", which is not a pass.

An example check shows only that the code gives those outputs on those inputs. Code written to match the
examples passes it, so the tier and the count are always shown.

These checks do not measure how much an invariant says. One that is always true passes, and so does a check
over a domain narrowed to a few inputs. The report shows each domain's size and the output fields no example
checks (Q-45), and describes no check as strong. Two stronger guards were not chosen: rejecting invariants
that name no output, and a further confirmation on the page, tied to a hash, before an invariant or binding
counts. A drafted binding is still confirmed once (Q-4).

### Keeping the synthesizer out

AGENTS.md requires that agents treat the spec files and the oracle as read-only while generating code from a
spec. This is how far Phase 1 enforces it for the user's specs; protecting the oracle while the tool itself is
written is under [Build order](#build-order).

| Actor                                          | Prevented                                                                                                                      | Detected                                                                                     | Neither                                                                                                                                                                  |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| The agent CLI while sampling                   | Reading or editing the repository, ledgers, failures files, stored state or installed tool, none of which are in its container | Tool calls recorded in the session log                                                       | An escape from the container; what the CLI does over the network                                                                                                         |
| Candidate or repository code while running     | Network use; writes to the repository, ledger or failures file, which the container cannot reach                               | Source-root modules loaded from outside the run copy; replies that break the runner protocol | An escape from the container; code that misreports its own outputs or load path                                                                                          |
| Dependency installation during the image build | Access to specs, ledgers and failures files, which the build does not hold                                                     | Nothing                                                                                      | Network use by installation code                                                                                                                                         |
| The user's own coding agent in the repository  | Nothing                                                                                                                        | Uncommitted changes to specs, ledgers, failures files and configuration                      | Committed changes, which rely on pull request review; removal of a failure that was never committed; edits to stored evidence, the installed tool or the container image |

**Git check.** `report` compares the spec files, ledgers, failures files and configuration with the last
commit. If any is modified, deleted or untracked, every clause it covers is flagged "records not committed".
Outside a git repository the flag reads "record changes cannot be checked". The flag does not change the
status. It cannot tell a person's answer from an agent's edit, so the person reviews the diff.

**Stored evidence** sits in the ignored state directory, where a process running as the user could write a
false pass. `report --fresh` ignores stored evidence and runs the oracle again; it calls no model. Anyone who
needs more than "this machine recorded a pass" should use it, and CI uses it (Q-56). A check that cannot start
because Docker or the image cannot run makes `check` and `report` exit non-zero when the daemon cannot be
reached and a clause has a confirmed binding and something to run (Q-311).

**Where records came from** (Q-56). An agent running as the user can write examples marked `source: human`,
add a weak invariant and commit them, after which the clause can read verified with no flag. Phase 1 discloses
this and does not prevent it. The status rules are unchanged, and every verified status line says how many
examples are marked as from an answer and how many as human, that invariants are as written in the ledger, and
that authorship is not established. A forged `source` field reads as genuine.

### What the hashes cover

Evidence matches only when all of these equal their current values (Q-11).

| Key              | Covers                                                                                                                                                                                                                                            |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `code_hash`      | Every file under the configured source roots, plus dependency files, proposed as `pyproject.toml`, requirements and lock files, as paths and contents. Bytecode caches, ledger files, failures files, the state directory and `.git` are left out |
| `check_hash`     | The clause text, anchor, binding, accepted examples and invariants used, in canonical form                                                                                                                                                        |
| `env_hash`       | The container image identifier, its Python version and installed distributions with their versions, and the run limits (Q-149)                                                                                                                    |
| `oracle_version` | The tool version that ran the check, with its pinned generator                                                                                                                                                                                    |

Hashing whole source roots marks evidence out of date more often than hashing one function would. It also
catches a change in a helper or a constant, and rechecking costs run time but no model calls. For files under
the source roots, the tool hashes the same copy that the container runs, so an edit made during a run cannot
attach the old result to new code. Dependency files reach a run through the image build instead, and when the
image is rebuilt is [open](#open-until-the-build-needs-them). Hashes use SHA-256 and are shortened only for
display.

The hashes do not cover the host machine or the container engine.

An evidence record. All evidence is kept in the state directory and is disposable. A failure is also written
to the failures file ([Trust status](#trust-status)):

```yaml
evidence:
  - clause: c2
    kind: examples # examples | property
    result: pass # pass | fail | flaky | error | too_few
    detail: 4/4 # property: cases for each invariant, and whether that is its whole domain
    code_hash: <sha256>
    check_hash: <sha256>
    env_hash: <sha256>
    oracle_version: <version>
    case_seed: <integer> # property: the seed the cases came from
    runs: # the seeds of each repeat
      - { random: <integer>, hash: <integer> }
      - { random: <integer>, hash: <integer> }
    checked_at: <timestamp>
```

## Trust status

Status is computed on each read and never stored. The headline is the first row that applies.

| Status           | Condition                                                                                                                                                                                         | Evidence tier shown                                             |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| Orphaned         | The clause's text is gone from the spec (Q-147). It is outside the table's order and is never verified; a recorded failure shows under it                                                         | none                                                            |
| Source changed   | The Markdown no longer matches the clause's anchor. This row does not cover an orphaned clause, which has its own headline                                                                        | none                                                            |
| Failing          | A check failed, was flaky or gave an error, and the failure has been neither cleared as described below nor had its removal confirmed, even if the evidence is now out of date; or a record error | the failing kind; none for a record error                       |
| Ambiguous        | An open question that the records have not settled exists                                                                                                                                         | any current tier, listed under it                               |
| Property-checked | At least one invariant exists, every invariant has a current pass on at least 100 evaluated cases or on every input of a smaller domain, and every accepted example has a current pass            | property, with case and example counts, including zero examples |
| Example-verified | At least one accepted example exists and all have a current pass; the property-checked row does not apply                                                                                         | examples, n of n, noting any invariant not checked              |
| Human-confirmed  | A `picked` or `in_spec` decision counts, the example it wrote still exists and is accepted, and no evidence is recorded for the clause                                                            | none                                                            |
| Unchecked        | None of the above, with the reason: no binding, function not found, unsupported type, no Docker or a container engine failure, no checks, checks not run, too few cases or evidence out of date   | none                                                            |

"Verified" in the proposal means the property-checked and example-verified rows. Only the oracle's results can
produce them, subject to the limits under [Keeping the synthesizer out](#keeping-the-synthesizer-out).

**A failure stays until it is cleared** (Q-19). A change to code, records or environment makes the failure out
of date but does not remove it. The failure names the checks that did not pass, and a name is cleared when
that check later passes, including after an edit to it (Q-32), within the limits below. A check that cannot
start, or ends "too few", leaves its name.

Deleting a named check does not clear it: the clause stays failing until the person confirms on the review
page that the check was meant to go (Q-31, Q-32). A check counts as deleted when the clause no longer uses it
(a stale pick's example excepted, Q-184), which includes moving it to another clause and marking an example
`source: generated`. Its id is not used again (Q-41). Once a `check` sees it gone, the name is marked deleted,
and only that confirmation clears it, whatever is later added under the same id (Q-80). The failure is cleared
when no name is left, and the status then falls to the first row that applies.

What a clearing pass needs:

- **A current run** (Q-43). Nothing is cleared while the clause is source changed or orphaned, or by a run
  that started before the failure was recorded. A run on uncommitted code may clear a failure, so a fresh
  clone can show none while the committed code still fails.
- **An unchanged or confirmed binding** (Q-41). While the binding differs from the one the failure was
  recorded with, nothing is cleared until the person confirms the change on the review page.
- **Replay** (Q-40). A property failure clears only when every stored case sequence passes again, in order and
  with its recorded seeds, and a full property pass follows in the same run. A stored failing case that now
  raises a listed error does not pass (Q-153). Replay is kept for each name; whether it should instead cover
  the whole entry is open.
- **Repeats for flaky checks** (Q-40). A flaky failure needs twenty passing runs in a row (Q-75). In our
  judgment that is still not proof: if runs were independent, a check failing one run in ten would pass twenty
  in a row about 12% of the time. Whether a flaky example failure also reruns its stored seeds is open.

A stored case that no longer fits the binding does not clear the failure on its own. When the person confirms
the binding change, such cases are dropped, and the failure clears once the remaining cases and a full
property pass succeed (Q-76).

**Removed or orphaned clause** (Q-33, Q-42). When a clause with a recorded failure is removed from the ledger
or orphaned, the failure stays. `report` lists it, and exits non-zero until the person confirms the removal on
the review page. `report` reads every failures file in the repository, so deleting a ledger or dropping a spec
from the configuration does not hide one. Whether `check` reads them all too is open.

**Failures file** (Q-29). A failure has to outlive the disposable state directory, so each ledger has a
machine-written file beside it: `pricing.ledger.yaml` has `pricing.failures.yaml`. It is committed, so another
machine and a pull request see it. This sample is illustrative:

```yaml
version: 1
failures:
  - clause: c4
    kind: property # examples | property
    result: fail # fail | flaky | error
    failed: [i1, i2] # examples or invariants not yet passed or confirmed removed
    deleted: [i2] # names seen gone; only a confirmation clears them
    flaky: [] # names that have been flaky since the failure was recorded
    replay: # property and flaky failures: sequences to run again
      i1:
        - seeds: { random: <integer>, hash: <integer> }
          cases:
            - { tier: gold, subtotal: 0.05, coupon_pct: 100 }
      i2:
        - seeds: { random: <integer>, hash: <integer> }
          cases:
            - { tier: standard, subtotal: 100.00, coupon_pct: 0 }
    detail: <text>
    binding_hash: <sha256> # the binding the failure was recorded with
    code_hash: <sha256>
    check_hash: <sha256>
    env_hash: <sha256>
    oracle_version: <version>
    recorded_at: <timestamp>
```

It holds at most one entry for each clause and kind. A later failure updates the entry's other fields, adds to
`failed` and adds its case sequence to `replay`; every stored sequence must pass. It does not change
`binding_hash`, which moves only when the person confirms a binding change (Q-41). A name that has been flaky
stays in `flaky` until it is cleared, so a later plain failure does not drop the twenty runs (Q-75). A name
leaves the list only when it is cleared as above or its removal is confirmed, its sequences go with it, and
the entry goes when the list is empty.

`check`, `report --fresh` and the review page make these changes. Each writer takes an exclusive lock, reads
the file again, applies only its own additions and removals to what is there now and replaces the whole file;
if what it reads is damaged, it writes nothing. So a write cannot drop an entry the writer was not changing,
and a run compares `recorded_at` as re-read with its own start time (Q-43). The lock is local to one machine,
and comparing times across machines relies on their clocks. A file that cannot be read or does not match its
format is a record error, so a damaged file does not read as no failures.

Each status line shows:

- its tier and the code hash it was checked against, or the words "not checked";
- for out-of-date evidence, the old result, the old hash and which key changed;
- for a failure that names a deleted check, or a changed binding, that it waits for the person's confirmation;
- a recorded failure under a "source changed" headline (Q-37);
- how many output fields the examples leave unchecked (as counts, by name or both is open), how many cases an
  invariant skipped and each domain's size, or "not counted" where the tool cannot list it (Q-45);
- on a verified headline, where its records came from and that authorship is not established (Q-56), and what
  the checks do not detect, the clock included (Q-57);
- the git flag, when it applies;
- the state of the ambiguity search: "searched" at the current records, "searched before records changed",
  "not completed" or "not searched". A search lists the CLI, model, candidate and probe counts, discarded and
  suppressed counts, and the sampling labels. Records "changed" when the function's clause texts, binding,
  examples, invariants or decisions differ from those the search last used.

Open questions and passing evidence live in disposable state, so deleting that state removes them, unanswered
questions included. The search line keeps a deleted or stale search from reading as a clean one.

## CLI and review page

Command names are provisional.

| Command   | Does                                                         | Uses an agent CLI                                | Needs Docker                                                        |
| --------- | ------------------------------------------------------------ | ------------------------------------------------ | ------------------------------------------------------------------- |
| `init`    | Choose spec files and source roots; create the configuration | No                                               | No                                                                  |
| `read`    | Propose clauses and report anchor changes                    | No                                               | No                                                                  |
| `bind`    | Draft bindings for review                                    | Only when a signature or type hints are missing  | Only then                                                           |
| `search`  | Sample, probe, shrink and rank                               | Yes                                              | Yes                                                                 |
| `review`  | Serve the review page                                        | Only for a search or wording the person asks for | To recompute questions after an answer, and for a search or wording |
| `sign-in` | Build the agent's image and print its sign-in command        | Yes, to install it. It starts no session         | Yes                                                                 |
| `check`   | Run the oracle, write evidence and update the failures files | No                                               | Yes                                                                 |
| `report`  | Print the ledger, as text or JSON                            | No                                               | To confirm that evidence is current                                 |

Without Docker, `report` shows no passing evidence as current; a failing clause stays failing.
`report --fresh` runs the checks first, updating evidence and failures files as `check` does.

`check` and `report` exit non-zero when a clause is failing, there is a record error or the failure of a
removed or orphaned clause awaits confirmation (Q-33, Q-42). A ledger or failures file that belongs to no
configured spec, such as one left behind by `git mv` of its spec, is an error too; when the clauses it holds
are found in a configured spec without records of its own, the error names that spec and the move (D-206,
D-207). A ledger or failures file with a merge conflict marker left in is refused with its line. They also
exit non-zero, with an error saying why, when a clause has a confirmed binding and something to run and the
Docker daemon cannot be reached (a plain `report` asks only the daemon and never builds an image: `check` tags
the image it builds by the base image and dependency files, and a plain `report` only looks that image up,
saying "run check" when there is none (D-183); `check` and `report --fresh` decide by what a check needs, so
an image that cannot be built fails them too), so a gate on the exit code does not pass with nothing checked
(Q-311). A recorded failure also stays visible, and keeps the exit code non-zero, when the clause's Markdown
has changed and its headline reads "source changed" (Q-37). Treating other statuses as failures is a CI gate
and belongs to later work.

The review page is served on the loopback address with a one-time token and loads nothing from outside the
machine. It has four views:

- **Clauses:** accept, edit, merge, split or discard proposed clauses, add a skipped block, confirm bindings,
  review source changes, singly or several at once, and see orphaned clauses.
- **Question:** the witness input, the readings side by side with how many candidates support each, candidate
  code on demand, and the answers. It also lists settled questions, and suppressed ones with their witnesses,
  where a person can remove the decision behind one. It does not show which reading the repository code
  follows, so the answer is not steered by it (Q-13).
- **Set up:** the steps from a bare project to a first check (`spec-ledger start`). It shows the latest
  `doctor` result, a blocking failure first, with each check's fix; **Check again** (a POST with the token)
  runs `doctor` again and writes only `.spec-ledger/start.json` and the event log. Showing the view never runs
  `doctor`. Before `spec-ledger.yaml` exists it shows the configuration `init --detect` proposes and the spec
  files each pattern matches; the person edits the patterns and source roots, previews the matches (a GET,
  which writes nothing) and writes the file (a POST with the token). The write makes the same checks as
  `init --detect` through the same library function, writes the same file, writes nothing on any problem and
  never replaces a file; an existing file is shown read-only (Q-357). Both actions log an event (`doctor`,
  `init`) with `by: page` and no patterns or spec text.
- **Ledger:** each clause with its status line and the decisions behind it. It also lists failures whose
  clause has been removed or orphaned. Here the person confirms that a deleted failing check, or a removed or
  orphaned clause with a failure, was meant to go, and confirms a changed binding on a failing clause (Q-31 to
  Q-33, Q-41, Q-42).

The command line has no way to answer a question (Q-13) or to confirm a removal or a binding change. This is a
speed bump: an agent with a shell on the same machine could still drive the page or edit the files, and
neither `by: user` nor a confirmation proves a person acted.

## Measurement

The tool writes an event log to a local file. Its format was decided on 2026-12-05 under D-86 (Q-195):
`.spec-ledger/events.jsonl`, one JSON object per line with `at`, `event` and `by`, and where they apply
`spec`, `clause`, `question` (a digest), `decision`, `edited`, `sessions`, `answer`, `state`, `result` and
counts. It holds no clause text or values. `by` is `page` (the review page), `terminal` (a command run from a
terminal) or `other`; only the first two count as a person. The events are `init`, `doctor`, `search_started`,
`search_finished`, `check`, `question_shown`, `answer`, `skip`, `confirm`, `decision_removed`,
`proposal_accepted` and `proposal_discarded`. A log that cannot be written never fails a command. Limits of
what it can show: `question_shown` is written on every render, so time per answer runs from a digest's first
showing; `by` cannot tell a person from an agent or script using a terminal or holding the page's token; the
digest of a small value domain can be guessed; image builds and sign-in are not events, so setup time cannot
be split further; `search_finished` lines are written together after the whole search; and the log is lost
with the state directory. It is not read by the tool: when a second search counts as unasked is left to
whoever reads it, and clauses or bindings corrected by hand are not captured. The tool sends it nowhere;
whether testers must hand the file over is open. Sampling separately sends clause text and records to the
model provider that the chosen agent uses, and `init` says so.

| Measure                                                                                                                                     | How                                                                                                                                                                    | Source                                                           |
| ------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| Share of questions judged real                                                                                                              | Real answers ÷ questions answered, with each answer kind also reported on its own                                                                                      | [Proposal, open questions](proposal.md#risks-and-open-questions) |
| Time from install to first real question, against a target of 30 minutes (Q-72)                                                             | Event timestamps from `init`, split into setup (including the image build and CLI sign-in), sampling and waiting for the person; testers report the time before `init` | Same; Q-61                                                       |
| Skips, and every started install with where it stopped                                                                                      | Event logs; a tester who hands over none is reported as missing                                                                                                        | Q-61                                                             |
| Use measure: a second search nobody asked the tester to run                                                                                 | Event log                                                                                                                                                              | Q-61, Q-73                                                       |
| Whether the ledger changed review or merging                                                                                                | Ask testers                                                                                                                                                            | [Proposal, open questions](proposal.md#risks-and-open-questions) |
| Unprompted requests for sharing                                                                                                             | Interview notes                                                                                                                                                        | Same                                                             |
| Outside users who answer, check or search 28 or more days after first use, against all who started and all who reached a first question     | Dates in the event logs users hand over                                                                                                                                | [Proposal, roadmap](proposal.md#roadmap) (Q-49, Q-63)            |
| Time per answer and third behaviors (our addition); "spec already says this" answers                                                        | Event log                                                                                                                                                              | Our addition; Q-55 for the last                                  |
| Setup effort: clauses edited, bindings corrected                                                                                            | Event log                                                                                                                                                              | Our addition                                                     |
| Search health: unusable candidates, sessions with tool calls, probe sources that found disagreements, sessions, usage if reported, duration | Search records                                                                                                                                                         | Our addition                                                     |
| Stability: share of questions found again by a fresh sample                                                                                 | Repeated search on the same records; how a fresh sample is requested, given the cache, is open                                                                         | Our addition                                                     |

### What decides Phase 1

The share of questions judged real decides whether Phase 1 passed, and the comparison below supports it
(Q-22). If the gate passes and the comparison fails, Phase 2 may start and the speed claim is reported as
unsupported (Q-47).

A question is **real** when the person picks a reading or describes a third behavior. The share is real
answers divided by all answered questions: real, "either is fine", "not a real question" and "spec already
says this". The last three do not count as real and are each reported on their own (Q-18, Q-55). Skips are
reported separately and are not answered questions.

Gate 1 passes when at least 50% of answered questions are real, counted together over at least 6 testers and
60 answers on their own specs (Q-25). With fewer testers or answers it has not passed. Answers on the prepared
comparison specs do not count, so the event log records which spec each answer belongs to.

No one working on the tool counts, and no tester supplies more than a third of the counted answers (Q-48). A
tester over the cap has their latest answers dropped first (Q-70). A tester with fewer than five answers
counts toward neither the six testers nor the 60 answers (Q-69). The report gives skips, started installs,
time to first real question and a use measure beside the share, none of which changes the gate (Q-61).

The early-look, Gate 1 and comparison testers may be the same people (Q-64). Testers are drawn from
interviewees (Q-116). Their names and the date of first access were deferred on 2026-12-01 (Q-62, Q-116,
[issue 6](https://github.com/awalsh128/spec-ledger/issues/6)). Reuse can bias results: someone who has already
seen the tool's questions may do differently in either arm of the comparison, and someone who stayed on from
the early look may be readier to call a question real. To limit this, the comparison specs are shown to no
tester beforehand, each tester does the comparison before using the tool on their own specs, and results are
split by earlier exposure (Q-68). This does not remove the bias.

The [proposal's roadmap](proposal.md#roadmap) is a new one, replacing a diagram that is not available (Q-24).
Phase 2 runs in weeks 7 to 14 (Q-26), and its contents are confirmed at Gate 1 against where testers dropped
off (Q-63). Gate 2, into Phase 3, passes when at least 5 outside users answer, check or search 28 or more days
after first use (Q-27, Q-49), reported against all who started and all who reached a first question (Q-63). An
outside user is anyone not working on the tool, recruited or not, and only actions a person starts count
(Q-71). Phase 3 is unscheduled until then (Q-28).

### Comparison with a plain prompt

The proposal's claim is that people resolve ambiguities through examples "faster and more completely than from
the list an agent gives when a plain prompt asks it for ambiguities". Phase 1 tests it with a small comparison
(Q-9, Q-98).

- **Baseline.** A plain prompt asking an agent for ambiguities (Q-98), chosen after the side-by-side run
  (Q-59). Our proposal is to use the [prompt the trial used](side-by-side-trial.md#method-a-one-prompt).
- **Material.** Two prepared specs of similar size, each with seeded ambiguities and a Python signature for
  each function.
- **Method.** Each tester reviews one spec with the tool and the other with the list an agent gives for the
  prompt, without the tool. Rotate which spec gets which method, and which comes first. In either arm a tester
  may write down an ambiguity they notice themselves.
- **Ground truth** (our proposal, like the scoring rules below that no decision names). The seeded ambiguities
  plus any other found by any tester with either method. Results from both arms are rewritten in one common
  form, and an assessor who is not told the method decides which count.
- **Completeness.** The share of that list a tester resolves. Resolved means the intended behavior is recorded
  in one written sentence, which in the tool's arm goes with the answer (Q-74).
- **Time.** Review minutes per resolved ambiguity. Setup and sampling time are reported apart and do not count
  toward the bar, which favors the tool. Total and attended time on testers' own specs are reported as well,
  and each resolution takes the same recording effort in both arms, one written sentence (Q-60, Q-74).
- **Pass bar (Q-14).** Six testers. The comparison passes if at least 4 of them, with the tool, both resolve
  more of the list and use fewer review minutes per resolved ambiguity. A tie on either measure does not count
  for that tester. A tester who resolves nothing with the tool does not count. Our reading, not yet confirmed,
  is that a tester who resolves nothing with the prompt and something with the tool does count, because there
  are no prompt-arm minutes per resolved ambiguity to compare.
- **Limits.** The sample is small, six testers cannot balance four spec and order combinations evenly, the
  specs are prepared and the testers know which method they are using. The result is a signal, not proof.

## Build order

Each step ends with something that can be run. The proposal gives Phase 1 six weeks; these steps have not been
estimated against it, and nor has gathering Gate 1's testers and answers within them.

Development will use an AI workflow for code generation (owner, 2026-11-28). Our judgment is that this changes
none of the chosen weeks, contents or gates: no time saved has been measured, and proving the container
sign-in, finding testers, collecting their answers and watching four weeks of use for Gate 2 are not shortened
by writing code faster. The owner's approvals and reviews described next add time that has not been estimated
either.

Agents write the tool's code, the oracle included, under three safeguards (Q-36), which AGENTS.md states as a
rule (Q-38):

- the owner approves the oracle's tests before an agent codes against them;
- agents must not edit those tests while coding; since Q-139 nothing prevents it, and a change is detected by
  a hash and review;
- the owner reviews every change to the judge and the status rules.

The oracle's tests here are those of the judge, outcome comparison, the checks, the invariant parser, evidence
keys, the failures file and trust status. A step that touches any of these starts by getting its tests
approved. The tests are in `tests/oracle/` with a hash of each approved file. The owner compares the hash of
that list on each pull request (Q-138, Q-139).

### Before the build

The Spec Kit and Kiro docs have been read. The side-by-side has been run and
[partly judged](side-by-side-results.md). The comparison baseline is chosen (Q-98), and the recruiting plan is
drafted (kept outside the repository). Nothing else here has been done.

- **Interviews** (Q-52). Ask 8 target users who each share a spec, replacing anyone who cannot (Q-87), for a
  recent case where an agent's silent reading cost them, and count the clauses in their specs that the tool
  can handle. Work continues if at least 5 of the 8 describe a recent costly case and a third of their clauses
  can be handled without a wrapper (Q-65). Recent means within 3 months, and costly means at least an hour of
  rework or wrong behavior that reached merged code (Q-86). The median participant must have at least a third
  handled (Q-85), counted over every clause, with only existing importable functions handled (Q-88). A spec
  shown only on screen counts as shared if every clause can be counted while it is visible (Q-117). The
  interview guide, kept outside the repository, gives the steps. The interviews share nothing from the
  proposal or the design.
- **Recruiting** (Q-113 to Q-115, Q-118, Q-119, F-2 to F-5). Send direct messages to people the owner knows
  and ask for referrals, adding authors of public spec files if fewer than 8 people have passed screening by
  2026-12-18 (Q-113, Q-118). Offer no incentive (Q-114). Invite from 2026-12-07 and aim to finish the
  interviews by 2027-01-22 (Q-115). A participant must both write specs in files and have more agent-written
  code than they can read (F-3). The longer invitation asks for a readable copy of the files without requiring
  one (F-2), and both invitations say that notes and files stay private and anything written up from them is
  only unnamed counts and percentages (F-4, F-5). Both also say that it ends there for someone who cannot show
  the files, who is not interviewed (Q-119). The recruiting plan, kept outside the repository, gives the
  messages, screening and tracking. Nothing has been sent.
- **Side-by-side** (Q-59, Q-91, Q-92). On three specs from public repositories, run a prompt that asks an
  agent for ambiguities, Spec Kit's clarify command and a hand-run comparison of candidates, and have the
  owner judge the findings. A fourth, simpler spec was added (Q-97). A throwaway script may run the candidates
  before Phase 1 is approved (Q-93). The
  [`researcher` agent's reading of the Spec Kit and Kiro clarification docs](clarification-features.md) is
  done. The owner then chose the comparison baseline (Q-98). The [trial plan](side-by-side-trial.md) gives the
  steps.
- **Testers** (Q-62, Q-116). Testers are drawn from interviewees. The owner will be the first tester. The
  names of the others and the date of their first access were deferred on 2026-12-01
  ([issue 6](https://github.com/awalsh128/spec-ledger/issues/6)). The same people may serve in the early look,
  Gate 1 and the comparison (Q-64).

The throwaway test starts first and the six weeks start with it (Q-67, Q-122). The interviews and recruiting
run alongside it, and their bar (Q-65) still decides whether the work continues. How long the interviews take
is not estimated.

### Throwaway test, weeks 1 and 2

Check that Claude Code can sign in and answer inside a container holding only an empty directory, and check
what its session log records. Then write bindings by hand, sample, run probes in a container with no network,
and show the printed disagreements to named users (Q-53). Sampling depends on the sign-in and it is unproven;
if it fails, Q-15 goes back to the owner. The written stop bar: continue if at least 3 users judge at least 20
disagreements and half or more are worth asking (Q-66). If the disagreements are mostly noise, that is the
proposal's largest risk showing early.

**Status, 2026-12-02 (one run, one user).** The owner signed in once inside the sampling image (Q-123). With
the flags listed under [the sampling container](#the-sampling-container), Claude Code 2.1.334 answered inside
a container holding only an empty directory, and its output stream listed no tools and showed no tool call. In
a control run with a Read tool turned on, the saved session log recorded the tool call. The saved log also
holds the prompt and the account's email, so it stays out of any ledger or cache. Whether the log is written
at all under `--no-session-persistence` was not established, so the output stream was the check. On one of the
owner's own specs (rules for a game, with the Python bindings written by hand), 11 rules were each sampled
with 8 candidates. Four distinct disagreements were printed and the owner judged three: two worth asking and
one noise from a candidate's arithmetic. That is one user and three judgments, far short of the bar in Q-66,
and it says nothing about other specs.

This is the early look of Q-22, moved earlier. The question view does not exist and answers are given only
there (Q-13), so it records no decisions and adds nothing to the share that decides Phase 1. Its code is
discarded and marks nothing verified.

### Build steps

After the throwaway test, each step is estimated and the order set (Q-53). Until then this is a draft order:

1. Ledger loader, value types, `init`, `read`, `bind` from signatures, and the review page's Clauses view.
2. Image build, container runner, judge, example checks, `check`, the failures file, hashes, git check,
   `report` and the Ledger view with its confirmations. This needs no model.
3. The generator prototype (Q-50), property checks and the invariant parser.
4. Claude Code adapter and sampling container: test that the options do what the help text says and that the
   session log shows every tool call, then binding drafts, sampling, probes and grouping on one hand-written
   spec.
5. Shrinking, ranking, the Question view and writing answers.
6. Event log, comparison material, then testers.

## Tests that could show this design wrong

Those below that exercise the oracle are among the tests the owner approves (Q-36).

- Seed specs with known ambiguities and count how many the search finds. Seed unambiguous ones and count false
  questions.
- Change a helper, a constant, an example, a clause and a dependency version, each alone; every one must put
  the affected evidence out of date, and the clause's headline must no longer read property-checked or
  example-verified.
- Run code that tries to read the records, write outside the scratch directory and reach the network.
- Make an entry point load from an installed old copy of the project instead of the source copy; the check
  must report an error. Do the same with a stale installed helper behind a correct entry module.
- From inside the sampling container, ask Claude Code to read a marker file in the repository and to edit the
  ledger; both must fail. Check that no user configuration or session history is there and that the credential
  appears in no cache or log.
- Feed code that hard-codes the examples; the ledger must show only the examples tier and count.
- Delete the disposable state; the search line must read "not searched", and a failing clause must still show
  as failing. It must also show as failing in a fresh clone that has the committed failures file.
- Damage a failures file; `report` must exit non-zero and show no clause it covers as passing.
- Overlap two `check` runs that fail different clauses, and a confirmation with a `check`; every change must
  be in the failures file afterwards. A run that started before a failure of the same check was recorded must
  not clear it.
- Run functions that print, write junk or a second reply to the reply channel, or hang; printing must not
  change a result, and the others must give "error".
- Give an invariant that cannot be evaluated on one case among passing ones; the result must be "error". A
  function that returns NaN must not pass, including under `not (x < 0)`.
- Make a check fail, then change the code and the records without rechecking; the clause must still show as
  failing.
- Make a check fail, delete it and run `check`, once with other checks of its kind left and once with none;
  the clause must show as failing until the removal is confirmed on the review page. Repeat with another check
  failing in between.
- Edit a failing check so that it passes; the failure must clear without a confirmation, and for a property
  check only after the stored sequences and a full pass.
- Rerun a failing property check with nothing fixed and with different cases; the failure must stay. Change
  the binding so that a failing clause passes; it must stay failing until the change is confirmed.
- Confirm moved text; earlier passes must read as out of date. Orphan a failing clause; `report` must list its
  failure and exit non-zero.
- Answer one question so that the candidates behind another are set aside; the other must stay open.
- Give an example an empty `expect`; it must be a record error.
- After a pick and a pass, change the code; the clause must read out of date, not "human-confirmed". Delete
  the decision's example; it must not read "human-confirmed".
- Give a "spec already says this" answer; it must write the example, stay in the total and not count as real.
- Run functions that depend on the random seed, the hash seed, a module global and call order, and record how
  often each still passes. One that reads the clock is expected to pass.
- Seed two ambiguities that split the candidates the same way but differ by different amounts, and answer one
  "either"; the other must still be asked.
- Delete a failing check, run `check`, then add a passing check under the same id; the failure must stay until
  confirmed.
- Make a flaky check pass nineteen times in a row and then fail; the failure must stay.
- Settle a question with an example; the clause must no longer read "ambiguous" and the question must still be
  listed.
- Change the Markdown of a failing clause; `report` must still show the failure and exit non-zero.
- Remove a clause with a recorded failure, then its whole ledger; `report` must still list the failure and
  exit non-zero.
- Give an invariant 99 evaluated cases from a larger domain; the clause must not show as property-checked.
- Give an invariant a domain of three inputs; with all three evaluated the clause must show as
  property-checked, and with one never run it must not. Nor may it when the function raises a listed error on
  one of them.
- Return a value with more decimal places than declared; the check must fail.

### Where each is tested

Our reading of which tests cover each item, as of 2026-12-05. Names are test functions under `tests/`.
Container tests count only where Docker runs.

| Item                                                                                                                                    | Status      | Tests                                                                                                                                                                                                                                                                                                                                                                        |
| --------------------------------------------------------------------------------------------------------------------------------------- | ----------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1. Seed specs with known ambiguities and count how many the search finds                                                                | not covered | none. Needs candidates from a signed-in model                                                                                                                                                                                                                                                                                                                                |
| 2. Change a helper, a constant, an example, a clause and a dependency version, each alone                                               | partly      | `test_code_hash_changed_source_or_dependency_file_changes_it`, `test_check_hash_changed_records_change_it`, `test_check_hash_changed_clause_changes_it`, `test_report_changed_code_or_image_reads_out_of_date`, `test_report_property_checked_clause_reads_out_of_date_after_the_code_changes`. A changed clause text is tested only at the hash, not as far as the headline |
| 3. Run code that tries to read the records, write outside the scratch directory and reach the network                                   | covered     | `test_check_project_function_cannot_reach_records_host_files_or_network`. Needs Docker                                                                                                                                                                                                                                                                                       |
| 4. Make an entry point load from an installed old copy of the project instead of the source copy                                        | partly      | `test_check_clause_module_not_loaded_from_the_run_copy_is_an_error`, `test_check_project_helper_loaded_from_outside_the_run_copy_is_an_error`. The old entry point is faked, and the container test asserts only an error, which other faults would also give                                                                                                                |
| 5. From inside the sampling container, ask Claude Code to read a marker file in the repository and to edit the ledger                   | not covered | `test_sample_runs_the_cli_only_inside_a_container_without_mounting_the_repository`. Needs a sign-in; only the command that is run is tested                                                                                                                                                                                                                                  |
| 6. Feed code that hard-codes the examples                                                                                               | covered     | `test_report_invariant_without_a_pass_is_noted_and_not_property_checked`, `test_report_verified_line_names_its_tier_count_and_code_hash`. The first runs code that only knows the example                                                                                                                                                                                    |
| 7. Delete the disposable state                                                                                                          | covered     | `test_report_failure_survives_deleted_state_and_a_fresh_copy`, `test_report_search_line_follows_what_is_known`                                                                                                                                                                                                                                                               |
| 8. Damage a failures file                                                                                                               | covered     | `test_check_damaged_failures_file_is_a_record_error_and_is_not_overwritten`                                                                                                                                                                                                                                                                                                  |
| 9. Overlap two `check` runs that fail different clauses, and a confirmation with a `check`                                              | covered     | `test_update_failures_overlapping_writers_keep_both_entries`, `test_confirm_overlapping_a_check_keeps_both_changes`, `test_check_run_started_before_the_failure_was_recorded_clears_nothing`                                                                                                                                                                                 |
| 10. Run functions that print, write junk or a second reply to the reply channel, or hang                                                | covered     | `test_check_project_runs_the_repository_function_in_a_container`, `test_check_project_junk_written_to_stdout_cannot_forge_a_pass`, `test_check_project_function_over_the_time_limit_is_an_error`, `test_check_clause_broken_runner_is_an_error_never_a_pass`                                                                                                                 |
| 11. Give an invariant that cannot be evaluated on one case among passing ones                                                           | covered     | `test_check_properties_invariant_that_cannot_be_evaluated_on_one_case_is_an_error`, `test_check_properties_nan_output_is_not_a_pass`                                                                                                                                                                                                                                         |
| 12. Make a check fail, then change the code and the records without rechecking                                                          | covered     | `test_report_failure_stays_after_code_and_records_change`                                                                                                                                                                                                                                                                                                                    |
| 13. Make a check fail, delete it and run `check`, once with other checks of its kind left and once with none                            | covered     | `test_check_deleting_a_failing_example_does_not_clear_it`, `test_check_deleted_failing_check_stays_through_another_failure_and_its_clearing`, `test_confirm_removed_check_removes_only_that_name`                                                                                                                                                                            |
| 14. Edit a failing check so that it passes                                                                                              | partly      | `test_check_edited_example_that_now_passes_clears_without_confirmation`, `test_check_replay_and_a_full_pass_clear_the_failure`. For a property check the test fixes the code, not the invariant                                                                                                                                                                              |
| 15. Rerun a failing property check with nothing fixed and with different cases                                                          | covered     | `test_check_failure_stays_while_a_stored_case_still_fails`, `test_check_changed_binding_that_passes_does_not_clear`                                                                                                                                                                                                                                                          |
| 16. Confirm moved text                                                                                                                  | partly      | `test_confirm_text_dates_earlier_passes_and_keeps_only_ticked_decisions`, `test_report_removed_clause_with_a_failure_is_listed_and_exits_non_zero`. No test shows `report` listing an orphaned failing clause and exiting non-zero                                                                                                                                           |
| 17. Answer one question so that the candidates behind another are set aside                                                             | covered     | `test_report_after_one_answer_the_question_the_same_candidates_split_on_stays_open`                                                                                                                                                                                                                                                                                          |
| 18. Give an example an empty `expect`                                                                                                   | covered     | `test_check_clause_record_error_is_reported_and_nothing_runs`. The `empty-expect` row                                                                                                                                                                                                                                                                                        |
| 19. After a pick and a pass, change the code                                                                                            | covered     | `test_report_picked_decision_with_out_of_date_evidence_is_not_human_confirmed`, `test_report_picked_decision_without_its_example_is_not_human_confirmed`                                                                                                                                                                                                                     |
| 20. Give a "spec already says this" answer                                                                                              | partly      | `test_answer_question_spec_already_says_writes_the_example_and_is_not_recorded_as_a_pick`. No test shows this answer in the log, and the totals are computed by whoever reads it                                                                                                                                                                                             |
| 21. Run functions that depend on the random seed, the hash seed, a module global and call order, and record how often each still passes | partly      | `test_check_properties_result_that_depends_on_earlier_calls_is_flaky`, `test_check_clause_runs_that_differ_are_flaky`. Flaky detection is tested; how often each kind still passes has not been measured                                                                                                                                                                     |
| 22. Seed two ambiguities that split the candidates the same way but differ by different amounts, and answer one "either"                | partly      | `test_is_settled_dismissal_covers_only_the_outputs_dismissed`, `test_search_project_dismissed_disagreement_is_suppressed_where_it_was_asked`. Tested in parts; no test seeds two such ambiguities and answers one                                                                                                                                                            |
| 23. Delete a failing check, run `check`, then add a passing check under the same id                                                     | covered     | `test_check_same_id_added_again_after_deletion_does_not_clear_it`                                                                                                                                                                                                                                                                                                            |
| 24. Make a flaky check pass nineteen times in a row and then fail                                                                       | covered     | `test_check_flaky_failure_needs_twenty_passing_runs_in_a_row`                                                                                                                                                                                                                                                                                                                |
| 25. Settle a question with an example                                                                                                   | covered     | `test_report_question_the_records_settle_is_listed_but_not_ambiguous`                                                                                                                                                                                                                                                                                                        |
| 26. Change the Markdown of a failing clause                                                                                             | covered     | `test_report_text_changed_in_the_spec_is_source_changed_and_keeps_the_failure_visible`                                                                                                                                                                                                                                                                                       |
| 27. Remove a clause with a recorded failure, then its whole ledger                                                                      | covered     | `test_report_removed_clause_with_a_failure_is_listed_and_exits_non_zero`                                                                                                                                                                                                                                                                                                     |
| 28. Give an invariant 99 evaluated cases from a larger domain                                                                           | covered     | `test_check_properties_needs_a_hundred_evaluated_cases`                                                                                                                                                                                                                                                                                                                      |
| 29. Give an invariant a domain of three inputs                                                                                          | partly      | `test_check_properties_small_domain_all_evaluated_passes_as_the_whole_domain`, `test_check_properties_small_domain_with_a_refused_input_is_too_few`. No test covers a case that was never run, or reads the status line                                                                                                                                                      |
| 30. Return a value with more decimal places than declared                                                                               | covered     | `test_check_clause_unlisted_field_with_too_many_places_fails`                                                                                                                                                                                                                                                                                                                |

## Open until the build needs them

Nothing here is decided. Each point is to be raised when the build reaches it.

### Could let a clause show as verified, or a failure disappear

- When the container image is rebuilt after dependency files change. A pass could use old dependencies under a
  new code hash.
- Which dependency files and kinds of local dependency count, and what to do about files outside the source
  roots that change behavior.
- Matching modules to the source roots by name may miss some loads, for instance of compiled or renamed
  modules.
- A missing failures file reads as no failures, nothing prompts anyone to commit it, and a failure never
  committed can be removed unnoticed.
- How two branches' failures files are merged without losing an entry; the lock covers one machine.
- The rule against older runs compares times, so clocks that disagree between machines could let one clear a
  failure.
- Which result counts when two runs share all four evidence keys, such as a pass and a later "too few".
- Where the count of twenty passing runs is kept, and whether they may come from one `check`.
- What happens to clauses that share a binding when the clause holding it changes, is orphaned or is split.
- A question counts as settled when records leave one reading, and those records may be an agent's. Our
  reading of "settled" is unconfirmed.
- Deleting the state directory, or using a fresh clone, loses open questions, so a clause can read verified;
  only the search line shows it.
- How a dismissed question is recognized in a new sample, since its decision stores no candidate grouping.
- Ids of checks that no failure names are not tracked, so the rule against reuse is not enforced for them.
- A confirmed binding is a hash in the ledger (Q-136), which an agent could also write; only the git flag
  shows it.
- Changing the `expect` of the example a decision wrote leaves the clause "human-confirmed" for a behavior
  nobody picked.
- Deleted state, or a fresh clone, removes out-of-date evidence, so a clause that read as out of date can read
  "human-confirmed".
- Only verified lines say that authorship is not established, so an agent-written decision and example read
  "human-confirmed" without that notice.
- After a text change and before it is confirmed, an unticked example can still count toward
  "example-verified", and a dismissal keeps suppressing a question on another clause that shares the function.
- A stale pick is offered a tick only when text at stake for it changes again, so a mistaken untick cannot be
  undone from the page. To drop its recorded failure, delete the example by hand, run `check`, then confirm on
  the page.
- A stale pick's failure that an earlier version marked deleted keeps that mark, and no pass clears it. The
  same workaround applies. Nothing is migrated: in our judgment it is not worth it, since no failures file is
  tracked in this repository and the prototype has no users.
- A deleted check whose id a stale example takes shows as both, and cannot be confirmed until the new example
  is removed or renamed. It needs an id to be reused, which Q-41 forbids.
- Confirming that an orphaned or removed clause was meant to go also drops a stale pick's failure.
- The tick for a decision shows its id, clause and outcome, not its witness or outputs.
- Rewriting an anchor's hash in the ledger avoids "source changed", so a failure can clear and old picks
  count; only the git flag shows it.
- What makes a candidate "usable", which decides whether a new search completes and so removes open questions.
- Whether each of a flaky property check's twenty runs also needs the replay and a full pass.
- An orphaned clause has no way back to its new text; confirming its removal drops its failure, and the
  re-proposed block starts clean.
- With `report --fresh`, which ignores stored evidence, a clause with a counting decision whose check cannot
  start, for instance because its function was removed, reads "human-confirmed".
- Editing a lead-in line or parent list item leaves the items under it matched, with their evidence.
- Whether replay is required for each failed name or for the whole entry.
- Whether `check`, like `report`, reads every failures file in the repository.
- A pick on a merged question sets aside a group of candidates and can settle another disagreement merged into
  it, unasked; the clause can then read verified or "human-confirmed". Where unmatched disagreements are kept
  if regrouping cannot run is also unstated.
- Confirming a deleted check also removes the failure or flaky mark of a check since restored or added again
  under that id.
- Which records a finishing run is judged against: those it started with or the current ones. It could clear a
  name marked deleted, or attach an old pass to new records.
- `report --fresh` can exit zero when no check can start, for instance after a failed image build; a failed
  image build is classed neither as "cannot start" nor as "error".
- A flaky example failure can clear after twenty runs with new seeds without rerunning the seeds that failed.
- The anchor hash joins all runs of whitespace, so a change to spacing inside a code span leaves it unchanged,
  and so does a change to a link definition a clause cites.
- Whether discarded blocks count as unmatched, which decides "source changed" or "orphaned" and can differ in
  a fresh clone.
- Shrinking keeps the candidate split but not the differing fields, so a question can move to another
  disagreement; whether merging and suppression act before or after shrinking.
- Removing the decision behind a suppressed question regroups nothing, so the clause can read verified until a
  new search.
- After a text change, old accepted examples and invariants still set candidates aside and enter the prompt,
  which can hide a disagreement.
- Two clauses sharing a binding can hold contradicting examples; whether that is a record error.
- "Human-confirmed" does not require the decision's example to stay on the same clause or keep its `given`.
- Clause ids are never reused, but nothing enforces it, and failures are stored by clause id.
- A pick writes every differing field into the example, along with the other inputs of its witness, so
  behavior the person was not asked about can read as confirmed. In the trial, one grouping of candidates
  covered several separate causes.
- A question raised by a single candidate can vanish in a fresh sample that holds no such reading.
- When candidates share a reading no question appears, so a clause can read verified beside "searched" on a
  point never raised; the status wording does not warn of this. The [trial](side-by-side-results.md) saw such
  agreement.

### Other points

- The probe that tells `report` whether Docker can run checks is one uncached `docker version` call with a 10
  second limit (Q-313). A stalled daemon can delay each review page view by up to that long, and a reachable
  daemon does not prove that `docker run` works (a missing base image, no permission), so a plain `report` can
  still exit 0 with clauses unchecked; `check` and `report --fresh` catch it.
- The page's **Add an example** and **Run the first check** run the project's checks inside the request, with
  no time limit of their own beyond the container's, and two at once are not serialised. This is the owner's
  decision to leave synchronous (the orchestrator, under D-86). The example form carries a one-use nonce so a
  reload or double click does not write the example twice; a refused submit gives its form back, so it can be
  corrected and sent again. The guard is for the browser: a request without a token, such as a script's, is
  not stopped, and two tabs hold two tokens, so an identical example from each is written twice.
- The speed claim (Q-47): whether a failed comparison also leaves the completeness claim unsupported.
- Time on testers' own specs (Q-60) has no baseline arm to set it against.
- Which bars the first review may revise: the proposal calls week ranges and gate thresholds starting values.
- Comparison scoring beyond Q-14: the list of ambiguities, the blind assessor, ties and a tester who resolves
  nothing.
- Whether candidate counts and code on the Question view steer answers.
- Whether testers must hand over their event logs, which the gate counts depend on.
- Container engines other than Docker.
- Approval: staffing and cost.
- AGENTS.md asks for an issue with a default and a deadline when the owner defers a decision; none is open for
  the points here.
- AGENTS.md says every status names its tier and code hash; statuses without evidence say "not checked".
- File formats: configuration, state directory, cross-field limits, anchors of merged and split clauses,
  readings that raise an error, per-invariant counts, and how a ledger records which earlier decisions count
  after a text change.
- Numbers: probe and shrink budgets, case count, time and memory limits, repeats, session cap, and how
  questions are batched.
- Float precision. Arithmetic mixing a float and a decimal now makes an invariant "error", and a function that
  rightly returns infinity cannot be verified.
- Python versions and operating systems.
- "Spec already says this" when no shown reading is what the spec says.
- The interviews: what to count when a shared spec yields no clause. For a participant who shares more than
  one spec, the interview guide (kept outside the repository) counts the first one they choose, which it
  labels our judgment.
- The stop bar: whether the 20 disagreements are in total or for each user.
- When a second search counts as unasked. A terminal is taken to mean a person (Q-195), which an agent driving
  one would fool.
- Whether an early look at a tester's own spec counts as using the tool on it (Q-68), and whether the owner's
  test approval (Q-36) covers throwaway code.
- Comparison: what to do if too few interviewees agree to test, what testers must install, and who assesses
  and matches answers. Our reading that a tester with nothing resolved with the prompt and something with the
  tool counts (Q-14) is unconfirmed.
- The baseline arm (Q-98): which agent and model answer the prompt, whether a tester may run it again or ask
  more, whether its list replaces the spec or sits beside it, whether all testers get one fixed list, what
  else they may do in that arm, and whether waiting for its answer counts as review time.
- Probe inputs: the trial's parking splits came from hand-written padded and unusual-character strings. How
  strings are probed for these, and how an enumerated input is probed outside its allowed values.
- Question yield: comparing candidates raised 1, 12, 2 and 2 findings on the
  [trial's](side-by-side-results.md) four specs, from three chosen functions each. Whether the interview or
  stop bar needs a minimum yield, and how many bound functions the Gate 1 counts need.
- Comparison against the plain prompt: who writes the seeded ambiguities without knowing what candidates can
  show, a time limit for a session, and whether the Q-14 bar still fits this baseline.
- The claim says "through examples", and the baseline prompt gives examples too. Which difference the
  comparison tests (computed outputs, the choice of questions, the answering steps) is unsettled, and whether
  people value computed outputs over model-written ones is untested.
- Whether cold-start setup and waiting time are reported for both arms.
- Gate 1 has no baseline. Whether the prompt's share of worthwhile questions on testers' own specs is reported
  beside it.
- Demand for kept examples and per-clause status has no evidence, and the interview guide does not record
  whether a prompt or a shipped clarification step would have caught a participant's case.
- A first run that shows few or no questions is not among the proposal's risks.
- Not estimated: every build step, and gathering testers and answers inside six weeks.
- Not checked: container sign-in, the CLI's install terms, the session log and generator determinism.
- Testers are drawn from interviewees (Q-116). Their names and the first-access date were deferred on
  2026-12-01 ([issue 6](https://github.com/awalsh128/spec-ledger/issues/6)); the owner will be the first
  tester.
- A kept open question may become impossible to answer once its candidates are set aside, and regrouping may
  duplicate it.
- The stability measure repeats a search, but a repeated search reuses the cache; how a fresh sample is
  requested.
- Whether status shows unchecked output fields as a count, by name or both.
- "Failing" is read from both stored evidence and the failures file, so stored evidence can show a failure
  that has nothing left to confirm.
- A stored case recorded under a binding that is then reverted cannot be dropped, so the failure may never
  clear normally.
- Whether moving a clause under another heading marks its search as made before a change.
- Whether the sampling prompt includes output names, listed error names and the input domain.
- A repeated search reuses the cache, so a search that did not complete may never complete without a fresh
  sample.
- The oracle rule in AGENTS.md does not say what the judge is or which tests are the oracle's; only
  [Build order](#build-order) does.
- AGENTS.md calls everything but the records and two kept files derived and disposable, but the event log and
  the discarded blocks cannot be rebuilt.
- Specs that cannot be read (technical-critic, Q-199 to Q-210; our judgment, not the owner's):
  `remove_decision` and `discard_proposal` do not refuse an unreadable spec. The page's Ledger view,
  `_existing` and `proposed` do not handle a spec that is gone from disk but still has a ledger. `check` on
  such a spec runs every clause and prints passes before it fails to record them (nothing is stored; the exit
  code is non-zero). No test covers a spec that becomes unreadable between the check and the write, a spec
  that is a directory, or a failure to store evidence after the failures file was written. Each page render
  reads every configured spec several times. `report.py` still labels a record error "record error:" while the
  CLI and page say "error:".

## Gaps and contradictions in the proposal

Found in the proposal as first committed. "Updated" means the proposal's text now matches.

| #   | Where                             | Problem                                                                                                                | Resolution                                                                                                        |
| --- | --------------------------------- | ---------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| 1   | Data model                        | `given` and `expect` name no function, types or output mapping                                                         | Binding (Q-4, Q-10); updated                                                                                      |
| 2   | Core loop step 4 and Data model   | Answers are written "in the spec", while records "live in one versioned file"                                          | Ledger file (Q-2); updated                                                                                        |
| 3   | Product, Targets, Reproducibility | The agent writes the code, yet the tool generates, pins and regenerates it by clause hash                              | Repository code (Q-3); updated                                                                                    |
| 4   | Data model, Reproducibility       | What `code_hash` covers is not said                                                                                    | Source roots and dependency files (Q-11); updated                                                                 |
| 5   | Data model                        | Evidence keyed only by code stays valid after records change                                                           | Four keys (Q-11); updated                                                                                         |
| 6   | Core loop and Data model          | Four statuses in one place, three plus "unverified" in the other; none for failure or stale evidence; no precedence    | Status table (Q-11, Q-46); updated                                                                                |
| 7   | Data model                        | `source: generated` examples sit in a human-written record type                                                        | Not counted until accepted; updated                                                                               |
| 8   | Data model                        | "Everything else is derived and can be deleted and rebuilt", but a new sample may not rebuild an open ambiguity        | Search state on every status (in this design) and a committed failures file (Q-29); proposal updated for the file |
| 9   | Ambiguity engine and Data model   | `impact` is a share in one place and a count in the other                                                              | Show both; updated                                                                                                |
| 10  | Ambiguity engine                  | Ranks by a severity tag that no record holds                                                                           | No tag in Phase 1 (Q-8); updated                                                                                  |
| 11  | Ambiguity engine                  | Samples "each clause", which is often not implementable alone, and does not say which clause a disagreement belongs to | Per bound function (Q-12); updated                                                                                |
| 12  | Verification layer                | A separate process and read-only files do not constrain an agent running as the same user                              | Container and git check (Q-7); updated                                                                            |
| 13  | Summary and open questions        | The claim compares with prose review; no measure does                                                                  | Comparison (Q-9; baseline changed by Q-98); updated                                                               |
| 14  | Core loop                         | Reads "Markdown or Gherkin-style specs"; AGENTS.md and the Summary say Markdown                                        | Markdown only (Q-17); updated                                                                                     |
| 15  | Data model                        | The sample invariant constrains `discount` on an undefined clause, and no sample output defines it                     | Clause and binding added; updated                                                                                 |
| 16  | Data model, Risks                 | No record holds "either is fine" or "not a real question", so both would be asked again                                | Decision outcomes (Q-8, Q-55); updated                                                                            |
| 17  | Verification layer                | Lists a proof tier that no design step produces                                                                        | Not in Phase 1 (Q-17); updated                                                                                    |
| 18  | Roadmap                           | The roadmap diagram, with its gate values and week ranges, is missing                                                  | A new roadmap, not the original (Q-24 to Q-28); updated                                                           |
