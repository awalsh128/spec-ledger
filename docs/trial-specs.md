# Trial specs: public Markdown specs written for a coding agent

Research date and access date for every link outside [A simpler US spec](#a-simpler-us-spec): 2026-11-28.
Track: technical.

Grades: **[V]** opened the owning page or file, **[S]** seen only in search results, **[M]** from memory,
**[I]** inference, **[R]** recommendation.

## Limits on how files were read

- Pages and raw files were opened with a fetch tool that passes them through a small model. For the specs it
  returned headings, header metadata and paraphrases, not the full text. **[V]** below means read this way. At
  the time of the search nobody had read these specs line by line. Before the trial ran, the agent read the
  parts of the three recommended specs that were given to the methods.
- Total line counts come from GitHub's file header. Line ranges inside a file come from the fetch tool's own
  count, which differed from GitHub's total by up to 7 lines. They are marked **[I]**; use the headings to
  find the part.
- Licence notes are background for a conversation with an adviser, not legal advice. A licence on a repository
  is not the author's agreement to the use planned for these specs, and the
  [side-by-side plan](side-by-side-trial.md#handling-the-material), as first drafted, proposed written
  agreement before a spec goes to a model. The trial sent the public specs it used to a model without asking.
  The owner allows that for this trial only, and authors are to be asked before any further use (Q-104).
  Reading them for this research already passed their text through the fetch tool's model, and no author was
  asked.

## Result

Six candidates met the criteria, each with at least one doubt. All have 0 to 2 stars. Four are Kiro-style
specs. No Spec Kit spec passed.

| Pick      | Repository                                | Subject                    | Spec size | Part to review                      |
| --------- | ----------------------------------------- | -------------------------- | --------- | ----------------------------------- |
| **[R]** 1 | Devanshjoshi2804/Sanctioned               | Home-loan eligibility      | 388 lines | Sections 4 and 5, about 180 lines   |
| **[R]** 2 | Ibrahim-alHindi/smart-downloads-organizer | Invoice text extraction    | 133 lines | Whole file                          |
| **[R]** 3 | gaplek15/memescope                        | Token screening rules      | 202 lines | Whole file                          |
| Reserve 1 | DmitriyTopka/tombstone                    | Agent cost caps            | 351 lines | Requirements 1 to 4, about 90 lines |
| Reserve 2 | mutaher2022skipq/ghosttalk                | Radio link recovery        | 178 lines | Whole file                          |
| Reserve 3 | nanpuhaha/board-games                     | Card game actions (Korean) | 88 lines  | Whole file                          |

**[R]** The three picks differ in subject and author, and each has several functions that compute a value from
values. Picks 1 and 3 are both pass/fail rules about money. If subject spread matters more than clean
functions, swap pick 3 for reserve 2, accepting that most of its code does not exist.

## What cuts against the plan

- Specs with no ambiguity check at all are harder to find than specs with no `## Clarifications` section. Spec
  Kit's current `specify` command validates each draft against a checklist that includes whether requirements
  are "testable and unambiguous"
  ([template](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md)) **[V]**. The cc-sdd
  requirements skill, which writes Kiro-style files, runs a review gate with an ambiguity check before saving
  ([copy in fitdocs](https://github.com/joshua-stauffer/fitdocs/blob/c905f94189aa33d822220831ca51cbdb1987c2c5/.claude/skills/kiro-spec-requirements/SKILL.md))
  **[V]**.
- Kiro also offers a requirements analysis, chosen by the person
  ([research already in this repository](clarification-features.md)). For the Kiro candidates, finding no
  trace of it does not prove it was not run **[I]**.
- These are small hobby, hackathon or portfolio repositories. In several the spec may have been written by an
  agent, or alongside existing code. They may not resemble the specs of the proposal's target user **[I]**.

## How the criteria were checked

| #   | Criterion                        | Check                                                                                                                            |
| --- | -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Given to an agent                | Agent instruction files, `.kiro/` folders, task lists, logs or commit history                                                    |
| 2   | Pure Python functions            | Opened source files and listed signatures and side effects                                                                       |
| 3   | Reviewable length                | GitHub's line count, plus the part named                                                                                         |
| 4   | Permissive licence               | Opened the licence file                                                                                                          |
| 5   | No clarification or analysis     | Looked in the spec for clarification headings, written answers and amendments; looked at the history or logs named per candidate |
| 6   | Not a tool demo or widely copied | Repository owner and star count. Copies elsewhere were not searched for                                                          |

## Recommended

### 1. Devanshjoshi2804/Sanctioned [R]

- File: `docs/SPEC.md`,
  [permalink](https://github.com/Devanshjoshi2804/Sanctioned/blob/8716e6202079a18d5da124a543f3072e2748bbf0/docs/SPEC.md)
  **[V]**
- Commit date: 2026-06-24 (created 07:29 UTC as `CLAUDE.md`, renamed 13:36 UTC)
  ([history](https://api.github.com/repos/Devanshjoshi2804/Sanctioned/commits?path=CLAUDE.md)) **[V]**
- Licence: "MIT License", copyright Dev Joshi
  ([LICENSE](https://github.com/Devanshjoshi2804/Sanctioned/blob/9c39ad2e59189c6cbafe2a900b5e3fb2e7e3912a/LICENSE))
  **[V]**
- Length: 388 lines **[V]**. Review from heading "4. Core data models" up to "6. Validation layer", about
  lines 85 to 270 **[I]**.

| Criterion | Evidence                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1         | The file was `CLAUDE.md` and its removed introduction told Claude Code to study it before coding ([rename commit](https://github.com/Devanshjoshi2804/Sanctioned/commit/8716e6202079a18d5da124a543f3072e2748bbf0)) **[V]**. Later phase commits follow its phase plan ([commits](https://api.github.com/repos/Devanshjoshi2804/Sanctioned/commits?per_page=30)) **[V]**                                                                                                                                                                                                                                                                                                                                                 |
| 2         | `monthly_rate`, `emi`, `max_principal`, `round_rupees` in [emi.py](https://raw.githubusercontent.com/Devanshjoshi2804/Sanctioned/9c39ad2e59189c6cbafe2a900b5e3fb2e7e3912a/packages/engine/sanctioned/emi.py); `select_cap_pct`, `foir_bound` in [rules/foir.py](https://raw.githubusercontent.com/Devanshjoshi2804/Sanctioned/9c39ad2e59189c6cbafe2a900b5e3fb2e7e3912a/packages/engine/sanctioned/rules/foir.py); `effective_tenure` in [rules/age_tenure.py](https://raw.githubusercontent.com/Devanshjoshi2804/Sanctioned/9c39ad2e59189c6cbafe2a900b5e3fb2e7e3912a/packages/engine/sanctioned/rules/age_tenure.py). Inputs are decimals, integers and typed records; the fetch tool found no I/O or clock use **[V]** |
| 5         | No clarification, ambiguity or open-question wording, written answers or change log in the file. `CLAUDE.md` has two commits, creation and rename; the rename changed the title, introduction and one tree entry **[V]**. None of the 19 commit messages read mentions a clarification **[V]**                                                                                                                                                                                                                                                                                                                                                                                                                          |
| 6         | 2 stars, 0 forks ([API](https://api.github.com/repos/Devanshjoshi2804/Sanctioned)) **[V]**. Not from a spec tool **[I]**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |

Doubts: the spec calls the project a hiring demonstrator for a named company **[V]**, so it is a portfolio
piece. Section 5 is only about 40 lines and needs section 4 for its types **[I]**. Policy inputs are large
nested records. The licence file was added the same day, after the spec
([commits](https://api.github.com/repos/Devanshjoshi2804/Sanctioned/commits?per_page=30)) **[V]**.

### 2. Ibrahim-alHindi/smart-downloads-organizer [R]

- File: `.kiro/specs/invoice-extractor/requirements.md`,
  [permalink](https://github.com/Ibrahim-alHindi/smart-downloads-organizer/blob/8cb61503173ae937a6832b19b8aaecbc19832993/.kiro/specs/invoice-extractor/requirements.md)
  **[V]**
- Commit date: 2025-12-04
  ([history](https://api.github.com/repos/Ibrahim-alHindi/smart-downloads-organizer/commits?path=.kiro/specs/invoice-extractor/requirements.md))
  **[V]**
- Licence: "MIT License"
  ([LICENSE](https://github.com/Ibrahim-alHindi/smart-downloads-organizer/blob/8cb61503173ae937a6832b19b8aaecbc19832993/LICENSE))
  **[V]**
- Length: 133 lines **[V]**. The rules on plain values are Requirements 1 to 4, about lines 23 to 67 **[I]**;
  the rest is file handling and reporting.

| Criterion | Evidence                                                                                                                                                                                                                                                                                                                                                        |
| --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1         | Kiro layout with a [task list](https://github.com/Ibrahim-alHindi/smart-downloads-organizer/blob/86b3291ccf227b04892480f10c6094488cf7a295/.kiro/specs/invoice-extractor/tasks.md) that cites requirement numbers, and `.kiro/agents/` files ([tree](https://api.github.com/repos/Ibrahim-alHindi/smart-downloads-organizer/git/trees/HEAD?recursive=1)) **[V]** |
| 2         | `DataNormalizer.normalize_date`, `normalize_amount`, `normalize_vendor` and `InvoiceExtractor.extract_vendor`, `extract_date`, `extract_amount` in [core/invoice_extract.py](https://raw.githubusercontent.com/Ibrahim-alHindi/smart-downloads-organizer/HEAD/core/invoice_extract.py): string in, string or decimal out; they only log **[V]**                 |
| 5         | No clarification, ambiguity or open-question wording, answers or amendments in the file; one commit touches it. The task list mentions no analysis; its closest line is a general prompt to ask the user **[V]**                                                                                                                                                |
| 6         | 0 stars, 0 forks ([repository](https://github.com/Ibrahim-alHindi/smart-downloads-organizer)) **[V]**                                                                                                                                                                                                                                                           |

Doubts: the weakest evidence of the three on criterion 1. The spec arrived in the first scaffold commit, all
five commits fall within about 20 minutes
([commits](https://api.github.com/repos/Ibrahim-alHindi/smart-downloads-organizer/commits?per_page=30))
**[V]**, the agent file opened does not cite the spec **[V]**, and the README does not say how the specs were
used **[V]**. Spec and code may have been generated together **[I]**. `normalize_date` fills missing date
parts from the current date **[V]**, so it depends on the clock for partial dates. The functions are methods,
so they need a wrapper. `design.md` was not opened.

### 3. gaplek15/memescope [R]

- File: `.kiro/specs/memescope/requirements.md`,
  [permalink](https://github.com/gaplek15/memescope/blob/3734b00897c5f9c3cb6af5f31ddfdbb4acd5e75f/.kiro/specs/memescope/requirements.md)
  **[V]**
- Commit date: 2026-11-22
  ([commit](https://github.com/gaplek15/memescope/commit/3734b00897c5f9c3cb6af5f31ddfdbb4acd5e75f)) **[V]**.
  One paginated commit listing reported a different SHA for the commit adding this file; the path history and
  the commit page agree on this one.
- Licence: "MIT License"
  ([LICENSE](https://github.com/gaplek15/memescope/blob/2af69ed576fa35f2df25fe34a7115eef022b96d4/LICENSE))
  **[V]**
- Length: 202 lines **[V]**. The scoring rules are REQ-07 to REQ-17, about lines 55 to 122 **[I]**.

| Criterion | Evidence                                                                                                                                                                                                                                                                                                                                                                                      |
| --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1         | The author's [account of using Kiro](https://raw.githubusercontent.com/gaplek15/memescope/2af69ed576fa35f2df25fe34a7115eef022b96d4/docs/how-kiro-was-used.md) says the requirements were written by a person before the code and that Kiro implemented them task by task **[V]**                                                                                                              |
| 2         | `gate_market`, `gate_goplus`, `gate_owner_renounced`, `gate_holder_concentration`, `gate_reputation`, `gate_sell_path`, `gate_survival`, `compute_score`, `compute_verdict` in [src/screener.py](https://raw.githubusercontent.com/gaplek15/memescope/2af69ed576fa35f2df25fe34a7115eef022b96d4/src/screener.py): dictionaries in, results out, no I/O. `gate_lp_lock` reads the clock **[V]** |
| 5         | No clarification, ambiguity or open-question wording, answers or amendments in the file; one commit touches it. The Kiro account records no analysis or questions **[V]**                                                                                                                                                                                                                     |
| 6         | 0 stars, 0 forks ([API](https://api.github.com/repos/gaplek15/memescope)) **[V]**                                                                                                                                                                                                                                                                                                             |

Doubts: a hackathon entry ([API](https://api.github.com/repos/gaplek15/memescope)) **[V]** whose files were
added one by one in a few minutes
([commits](https://api.github.com/repos/gaplek15/memescope/commits?per_page=40)) **[V]**, so history cannot
show the order of work **[I]**. The spec notes that the gate logic came from an earlier script **[V]**, so it
may describe code more than direct it **[I]**. Inputs are loose dictionaries, so types must be written by
hand.

## Reserves

### Reserve 1. DmitriyTopka/tombstone

- File: `.kiro/specs/tombstone/requirements.md`,
  [permalink](https://github.com/DmitriyTopka/tombstone/blob/5d09ed860582e7fd23562d9adb081e725e7c4b4c/.kiro/specs/tombstone/requirements.md),
  commit date 2026-11-28
  ([history](https://api.github.com/repos/DmitriyTopka/tombstone/commits?path=.kiro/specs/tombstone/requirements.md&per_page=30))
  **[V]**
- Licence: "MIT License"
  ([LICENSE](https://github.com/DmitriyTopka/tombstone/blob/5d09ed860582e7fd23562d9adb081e725e7c4b4c/LICENSE))
  **[V]**
- Length: 351 lines **[V]**. Part: Requirements 1 to 4, about lines 28 to 91 **[I]**, with the introduction
  and glossary above them.
- Criterion 1: the [Kiro log](https://raw.githubusercontent.com/DmitriyTopka/tombstone/main/KIRO_LOG.md) says
  Kiro produced the design and tasks from the requirements, and commits are named after tasks **[V]**.
- Criterion 2: `task_type`, `keywords`, `similar`, `median_similar`, `spec_spent`, `check_task_start`,
  `parse_usage` in
  [caps.py](https://raw.githubusercontent.com/DmitriyTopka/tombstone/main/src/tombstone/caps.py) (read on
  `main`) **[V]**.
- Criterion 5: no clarification or ambiguity wording in the file, and the log records no requirements analysis
  or ambiguity check **[V]**.
- Criterion 6: 1 star, 0 forks ([API](https://api.github.com/repos/DmitriyTopka/tombstone)) **[V]**.
- Doubts: the log records repeated review rounds that changed the requirements, including Requirements 1, 2
  and 4, with edits by Claude approved by the author, and a dated addition sits in the part to review **[V]**.
  Whether that counts as an ambiguity analysis is a judgement; it is why this is a reserve **[I]**.
  Requirement 2 mixes in page layout. The repository was still changing on the access date.

### Reserve 2. mutaher2022skipq/ghosttalk

- File: `.kiro/specs/channel-recovery/requirements.md`,
  [permalink](https://github.com/mutaher2022skipq/ghosttalk/blob/4fe107a9000bb8db5c3dba7813bfa99b510c60c3/.kiro/specs/channel-recovery/requirements.md),
  commit date 2026-11-26
  ([history](https://api.github.com/repos/mutaher2022skipq/ghosttalk/commits?path=.kiro/specs/channel-recovery))
  **[V]**
- Licence: "MIT License" ([LICENSE](https://github.com/mutaher2022skipq/ghosttalk/blob/main/LICENSE)) **[V]**
- Length: 178 lines **[V]**.
- Criterion 1: the [README](https://github.com/mutaher2022skipq/ghosttalk) says Kiro wrote the spec; task 1 of
  16 is done and the feature is not implemented **[V]**.
- Criterion 2: the spec describes stepping between transmit modes (R2), choosing a fallback channel (R3) and
  splitting a payload into chunks (R5) **[V]**; each can be written as a function of values **[I]**. The
  [task list](https://github.com/mutaher2022skipq/ghosttalk/blob/main/.kiro/specs/channel-recovery/tasks.md)
  names planned functions such as `split_payload` and `more_robust` **[V]**. Existing pure functions in
  [fec.py](https://raw.githubusercontent.com/mutaher2022skipq/ghosttalk/4fe107a9000bb8db5c3dba7813bfa99b510c60c3/core/error_correction/fec.py)
  are separate from this spec and mostly take bytes **[V]**.
- Criterion 5: no clarification section; three open questions are listed with no answer written in **[V]**.
- Criterion 6: 0 stars, 0 forks **[V]**.
- Doubts: much of the spec depends on timers and stored state, so criterion 2 is met narrowly. Single commit.
  An open-questions list means some ambiguity was already surfaced by whoever wrote it **[I]**.

### Reserve 3. nanpuhaha/board-games

- File: `games/splendor/spec/05-actions.md`,
  [permalink](https://github.com/nanpuhaha/board-games/blob/45afd510e2a7b2f65844248712f119757d771e58/games/splendor/spec/05-actions.md),
  commit date 2026-11-21 ([commits](https://api.github.com/repos/nanpuhaha/board-games/commits?per_page=30))
  **[V]**
- Licence: "MIT License", copyright Seo, Jang-won
  ([LICENSE](https://github.com/nanpuhaha/board-games/blob/45afd510e2a7b2f65844248712f119757d771e58/LICENSE))
  **[V]**
- Length: 88 lines **[V]**.
- Criterion 1: [AGENTS.md](https://raw.githubusercontent.com/nanpuhaha/board-games/HEAD/AGENTS.md) tells
  agents to read the spec files in order and pass the test vectors; the commit is authored as "Antigravity"
  **[V]**.
- Criterion 2: the file states checks and effects for taking tokens, reserving, buying and discarding **[V]**.
  [engine.py](https://raw.githubusercontent.com/nanpuhaha/board-games/45afd510e2a7b2f65844248712f119757d771e58/games/splendor/reference/engine.py)
  has `_compute_payment`, `_can_afford`, `_compute_outcome` and `apply_action` **[V]**.
- Criterion 5: no clarification section, written answers or amendments; commit messages mention no spec review
  **[V]**.
- Criterion 6: 0 stars, 0 forks ([API](https://api.github.com/repos/nanpuhaha/board-games)) **[V]**. The rules
  restate a published game, though this wording is the repository's own **[I]**.
- Doubts: written mainly in Korean. Functions are engine methods over a large state record and card data
  loaded from files, so criterion 2 needs wrappers. Spec and engine arrived in one commit and may both be
  agent-written **[I]**.

## Dropped candidates

### Otherwise good, dropped under criterion 5

| Repository and file                                                                                                                             | Licence    | What shows prior clarification or analysis                                                                                                                                                                                                                                                      |
| ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [bhargavchintam/aureproof](https://github.com/bhargavchintam/aureproof/blob/main/specs/scoring/scoring.md), scoring spec, 291 lines             | Apache-2.0 | A closing section of review questions, each marked resolved **[V]**                                                                                                                                                                                                                             |
| [sanilrocks/aduku](https://github.com/sanilrocks/aduku/blob/main/specs/001-core-ledger-merge-engine/spec.md), 471 lines                         | MIT        | `## Clarifications` with two sessions **[V]**                                                                                                                                                                                                                                                   |
| [SeannyQuest/tonemaker](https://github.com/SeannyQuest/tonemaker/blob/main/specs/001-podgo-tone-builder/spec.md), 220 lines                     | MIT        | No clarification section, but an [analyze pass](https://github.com/SeannyQuest/tonemaker/commit/84df4dbab6c408cf0975a061147588241dec76dd) is recorded **[V]**                                                                                                                                   |
| [joshua-stauffer/fitdocs](https://github.com/joshua-stauffer/fitdocs/blob/main/.kiro/specs/effort-tags/requirements.md), effort-tags, 187 lines | MIT        | No clarification section, but generated by a cc-sdd batch command ([history](https://api.github.com/repos/joshua-stauffer/fitdocs/commits?path=.kiro/specs/effort-tags/requirements.md)) whose requirements skill includes an ambiguity check **[V]**; that the batch ran that skill is **[I]** |

### Dropped for other reasons

| Repository                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | Reason                                                                                     |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| [Zhiyilang/punchcard](https://github.com/Zhiyilang/punchcard/blob/main/.kiro/specs/punchcard/requirements.md)                                                                                                                                                                                                                                                                                                                                                                | MIT, but the requirements are 28 lines **[V]**                                             |
| [KanadeK/rainreserve](https://github.com/KanadeK/rainreserve)                                                                                                                                                                                                                                                                                                                                                                                                                | MIT; no agent instruction file seen and its three commits name no agent **[V]**            |
| [rojajoshi/gst-rules-engine](https://github.com/rojajoshi/gst-rules-engine/blob/main/docs/rules_spec.md)                                                                                                                                                                                                                                                                                                                                                                     | 642 lines, has resolved and open questions, no sign of agent use **[V]**                   |
| [varya/jira2md](https://api.github.com/repos/varya/jira2md/git/trees/main?recursive=1)                                                                                                                                                                                                                                                                                                                                                                                       | The spec folder the README links to is not committed **[V]**                               |
| [Varshil25/spec-driven-development-study](https://github.com/Varshil25/spec-driven-development-study), [RahulNAImp/assignment1_expense_split](https://github.com/RahulNAImp/assignment1_expense_split), [chrisxrobinson/gaffer](https://github.com/chrisxrobinson/gaffer), [95DDB/feecalc](https://github.com/95DDB/feecalc), [esofl/currency_converter](https://github.com/esofl/currency_converter), [lemuel-manske/timesheet](https://github.com/lemuel-manske/timesheet) | No licence seen on the repository page **[V]**; the second also has clarification sections |
| [mottore/chordprox](https://github.com/mottore/chordprox)                                                                                                                                                                                                                                                                                                                                                                                                                    | JavaScript **[V]**                                                                         |
| [dbreunig/whenwords](https://github.com/dbreunig/whenwords)                                                                                                                                                                                                                                                                                                                                                                                                                  | A widely discussed spec with no code **[S]**                                               |

## A simpler US spec

Research date and access date for every link in this section: 2026-11-30, two days later than the rest of this
file. Track: technical. Grades and the [limits on how files were read](#limits-on-how-files-were-read) apply
here too. At the time of the search nobody had read these three specs line by line. The agent then read
candidates 1 and 3 as raw text.

The aim was a spec in an everyday domain that someone living in the United States understands without
specialist knowledge.

### Result

**One candidate met all seven criteria on the evidence seen, and its fit to "everyday" is only moderate.** No
spec about sales tax, tips, overtime, shipping fees, late fees, postal codes or phone numbers met all seven in
this search **[I]**. The two others below are the closest, with what is weak or fails.

| Rank      | Repository                               | Subject                              | Spec size | Part to review                                   | Criteria                                 |
| --------- | ---------------------------------------- | ------------------------------------ | --------- | ------------------------------------------------ | ---------------------------------------- |
| **[R]** 1 | alihumaira951-cmd/BenefitChainAI         | Michigan public assistance screening | 168 lines | Glossary and Requirements 2 to 4, about 70 lines | All met; doubts on fit and order of work |
| 2         | jlhpacheco/kiroween-skeleton-crew, app 1 | California unemployment benefit      | 165 lines | Glossary and Requirements 1 to 3, about 75 lines | Doubts on 1 and 6                        |
| 3         | jlhpacheco/kiroween-skeleton-crew, app 2 | Parking permits                      | 133 lines | Whole file                                       | 3 not met by the existing code; 4 weak   |

**[R]** Take candidate 1. If the program names are too unfamiliar for the person judging, candidate 3 has the
plainest subject, but accepting it means relaxing criterion 3. Candidates 2 and 3 share a repository and
author, so they are not independent choices.

**Used in the trial:** candidate 3 (Q-97). The agent picked it over the recommendation because the owner asked
for a simpler subject. This relaxes criterion 3, as the [trial plan](side-by-side-trial.md#the-fourth-spec)
notes.

### How the seven criteria were checked

| #   | Criterion                                                | Check                                                                                                                              |
| --- | -------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Given to an agent                                        | README, `.kiro/` task lists and commit history                                                                                     |
| 2   | Reviewable length (ideally 60 to 150 lines, at most 200) | GitHub's file header, plus the part named                                                                                          |
| 3   | Three or more pure Python functions                      | Opened source files and listed signatures and side effects                                                                         |
| 4   | English, with the US visible in the spec                 | Dollar amounts, states, laws and formats in the spec                                                                               |
| 5   | Permissive licence                                       | Opened the licence file                                                                                                            |
| 6   | No clarification or analysis                             | Looked in the spec for clarification headings, written answers and amendments; read the history and side files named per candidate |
| 7   | New repository and author, not a tool demo               | Compared with the repositories above; star count. Copies elsewhere were not searched for                                           |

These numbers differ from the earlier [criteria table](#how-the-criteria-were-checked). For each candidate,
criteria 2, 4 and 5 are covered by the length, US connection and licence lines where the table below it does
not repeat them. All three specs are in English **[V]**.

### 1. alihumaira951-cmd/BenefitChainAI [R]

- Raw file:
  [requirements.md](https://raw.githubusercontent.com/alihumaira951-cmd/BenefitChainAI/b6e396a050e935d7f30b0bf41669a82818ce8bc9/.kiro/specs/benefitchain/requirements.md)
  (`.kiro/specs/benefitchain/requirements.md`) **[V]**
- Commit: `b6e396a050e935d7f30b0bf41669a82818ce8bc9`, 2026-11-26. The spec has one commit of its own,
  `e98a62c46143200bfaf2c5de09fb1d73bdbf4754`, 2026-11-22
  ([history](https://api.github.com/repos/alihumaira951-cmd/BenefitChainAI/commits?path=.kiro/specs/benefitchain/requirements.md))
  **[V]**
- Licence: "MIT License", "Copyright (c) 2026 alihumaira951-cmd"
  ([LICENSE](https://raw.githubusercontent.com/alihumaira951-cmd/BenefitChainAI/b6e396a050e935d7f30b0bf41669a82818ce8bc9/LICENSE))
  **[V]**
- Length: 168 lines
  ([file page](https://github.com/alihumaira951-cmd/BenefitChainAI/blob/b6e396a050e935d7f30b0bf41669a82818ce8bc9/.kiro/specs/benefitchain/requirements.md))
  **[V]**. Part: the Glossary (about lines 7 to 26) and Requirements 2 to 4 (about lines 46 to 94) **[I]**.
- What it is for: a person enters a Michigan household's size, yearly income and current assistance programs,
  and the tool says whether the household may qualify for Lifeline, a phone and internet discount. It also
  says when to refer the household for food assistance or emergency help, as screening and not as an official
  decision **[I]**.
- US connection: Michigan, dollar income thresholds, SNAP and other US programs
  ([spec](https://raw.githubusercontent.com/alihumaira951-cmd/BenefitChainAI/b6e396a050e935d7f30b0bf41669a82818ce8bc9/.kiro/specs/benefitchain/requirements.md))
  **[V]**.

| Criterion | Evidence                                                                                                                                                                                                                                                                                                                                                                                                                        |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1         | The [README](https://raw.githubusercontent.com/alihumaira951-cmd/BenefitChainAI/HEAD/README.md) says development followed a specification-driven process with Kiro; the [task list](https://raw.githubusercontent.com/alihumaira951-cmd/BenefitChainAI/b6e396a050e935d7f30b0bf41669a82818ce8bc9/.kiro/specs/benefitchain/tasks.md) cites requirement numbers and marks tasks 1 to 9, apart from optional subtasks, done **[V]** |
| 2         | 168 lines, under the limit and above the ideal; the part named is within it **[I]**                                                                                                                                                                                                                                                                                                                                             |
| 3         | `lifeline_income_limit`, `screen_lifeline`, `screen_snap`, `screen_ser`, `screen` and `validate_household` in [engine.py](https://raw.githubusercontent.com/alihumaira951-cmd/BenefitChainAI/HEAD/engine.py): an integer or a small frozen record in, a value or record out; no I/O or clock use **[V]**                                                                                                                        |
| 6         | No clarification section, open questions, change log or dated amendment in the spec; one commit touches it. The [design file](https://raw.githubusercontent.com/alihumaira951-cmd/BenefitChainAI/b6e396a050e935d7f30b0bf41669a82818ce8bc9/.kiro/specs/benefitchain/design.md) records no analysis, clarification or requirement change. The task list's closest line is a general prompt to ask the user **[V]**                |
| 7         | 0 stars, 0 forks ([API](https://api.github.com/repos/alihumaira951-cmd/BenefitChainAI)) **[V]**                                                                                                                                                                                                                                                                                                                                 |

Main doubt (fit): the subject is public benefit programs, and some program names will be unfamiliar to many
residents **[I]**. Also: `engine.py` was first uploaded on 2026-11-22 at 20:05 UTC
([history](https://api.github.com/repos/alihumaira951-cmd/BenefitChainAI/commits?path=engine.py)), 16 minutes
before the spec was committed **[V]**, and changed again on 2026-11-26, so history does not show that the spec
came before the code. The README says Kiro "Generated and refined project requirements" **[V]**, so the text
may be largely agent-written and revised before it was committed **[I]**. It is a hackathon entry **[V]**.

### 2. jlhpacheco/kiroween-skeleton-crew, unemployment claims

- Raw file:
  [requirements.md](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app1-unemployment-claims/requirements.md)
  (`.kiro/specs/app1-unemployment-claims/requirements.md`) **[V]**
- Commit: `0cd5462963e792ab304b128717540c69a024e008`, 2026-10-30. The spec has one commit of its own,
  `d672630fd223aa35254903a45465a0aeb33588a2`
  ([history](https://api.github.com/repos/jlhpacheco/kiroween-skeleton-crew/commits?path=.kiro/specs/app1-unemployment-claims/requirements.md))
  **[V]**
- Licence: "MIT License", "Copyright (c) 2026 Jose Luis Pacheco"
  ([LICENSE](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/LICENSE))
  **[V]**
- Length: 165 lines
  ([file page](https://github.com/jlhpacheco/kiroween-skeleton-crew/blob/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app1-unemployment-claims/requirements.md))
  **[V]**. Part: from the Glossary through Requirement 3, about lines 20 to 93 **[I]**.
- What it is for: a demonstration that decides from a worker's past wages whether they qualify for California
  unemployment pay and how much they get each week. It then takes the claim through weekly payments, with no
  link to the state agency and no real money **[I]**.
- US connection: California, its Unemployment Insurance Code and dollar amounts
  ([spec](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app1-unemployment-claims/requirements.md))
  **[V]**.

| Criterion | Evidence                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1         | The [README](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/README.md) says an agent swarm wrote the first build from a design pack and the specs, and that no Kiro IDE coding session had been run **[V]**                                                                                                                                                                                                                                                      |
| 3         | `weekly_benefit_amount`, `monetarily_qualifies`, `max_benefit_amount` in [wba.py](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/app1_unemployment/wba.py); `standard_base_period`, `alternate_base_period`, `highest_quarter` in [base_period.py](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/app1_unemployment/base_period.py): numbers and dates in, values out; no I/O or clock use **[V]** |
| 6         | No clarification section, open questions, change log or dated amendment; the [task list](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app1-unemployment-claims/tasks.md) records no requirements analysis **[V]**. See the doubt below                                                                                                                                                                                                             |
| 7         | 0 stars, 0 forks ([API](https://api.github.com/repos/jlhpacheco/kiroween-skeleton-crew)) **[V]**                                                                                                                                                                                                                                                                                                                                                                                                                               |

Main doubt (provenance): the spec's header says it describes code that already existed **[V]**, while the
README says specs were written before code **[V]**. This file was committed two minutes after the first build,
replacing shorter spec files
([merge commit](https://api.github.com/repos/jlhpacheco/kiroween-skeleton-crew/commits/d672630fd223aa35254903a45465a0aeb33588a2),
[history](https://api.github.com/repos/jlhpacheco/kiroween-skeleton-crew/commits?per_page=40)) **[V]**, so it
may not be the text an agent built from **[I]**. A later commit by an author named "Helmholtz swarm" changed
this app's code and task list
([commit](https://api.github.com/repos/jlhpacheco/kiroween-skeleton-crew/commits/d519d0b5c342e587bd4fc0003a70a7aa50ea7706))
**[V]**. The spec refers to a numbered note in an earlier draft, and a commit message mentions an "independent
audit" (of a README) **[V]**, so an earlier review of the drafts cannot be ruled out **[I]**. Second doubt
(fit): it uses benefit and legal terms that need the glossary **[I]**.

### 3. jlhpacheco/kiroween-skeleton-crew, parking permits

- Raw file:
  [requirements.md](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app2-parking-permits/requirements.md)
  (`.kiro/specs/app2-parking-permits/requirements.md`) **[V]**
- Commit: `0cd5462963e792ab304b128717540c69a024e008`; the spec was added in `d672630` and changed in `d519d0b`
  ([history](https://api.github.com/repos/jlhpacheco/kiroween-skeleton-crew/commits?path=.kiro/specs/app2-parking-permits/requirements.md))
  **[V]**
- Licence: as for candidate 2 **[V]**.
- Length: 133 lines
  ([file page](https://github.com/jlhpacheco/kiroween-skeleton-crew/blob/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app2-parking-permits/requirements.md))
  **[V]**. Part: whole file.
- What it is for: a driver applies for a parking permit with a plate number, address, zone and permit type,
  and the program approves or denies it with plain reasons. An approved permit that has a fee is charged once,
  in a pretend ledger **[I]**.
- US connection: fees in dollars only; no state or city is named, and the spec calls its rules demo rules
  ([spec](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app2-parking-permits/requirements.md))
  **[V]**.
- Functions:
  [parking.py](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/app2_parking/parking.py)
  has one plain pure function, `clean_plate`. `check_rules`, `submit`, `pay` and `status_timeline` are methods
  of an object that holds state **[V]**. Plate cleaning, the rule check and the fee lookup could be written as
  functions of values **[I]**.
- Criterion 1: as for candidate 2, and the commit by "Helmholtz swarm" changed this spec and its code **[V]**.
- Criterion 6: no clarification section, written answers or amendment section in the spec **[V]**. The
  [task list](https://raw.githubusercontent.com/jlhpacheco/kiroween-skeleton-crew/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app2-parking-permits/tasks.md)
  records no requirements analysis or ambiguity check, but does record one question about code reuse as
  decided **[V]**.
- Criterion 7: same repository as candidate 2 **[V]**.
- Main doubt (fit): criterion 3 fails for the code as it stands, so a person would have to define the function
  signatures **[I]**. The status header was seen to say that this spec, too, describes existing code **[V]**.

### Closest candidates set aside

| Repository                                                                                                                                                                                                                                                                                                                                                                                | Why                                                                                                                                         |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| [SauloCruz/TipPool](https://github.com/SauloCruz/TipPool)                                                                                                                                                                                                                                                                                                                                 | Restaurant tips, but the Elastic License 2.0 is not permissive **[V]**                                                                      |
| [GIK94/tip-and-bill-splitter](https://github.com/GIK94/tip-and-bill-splitter), [afreravi/paycheck](https://github.com/afreravi/paycheck)                                                                                                                                                                                                                                                  | No licence seen on the repository page **[V]**; code is TypeScript or JavaScript **[I]**                                                    |
| [pooja-bhavani/Tip-Bill-Split-Calculator](https://api.github.com/search/repositories?q=kiro+tip+calculator&per_page=30), [RodrigoCollins/maestro-calc](https://api.github.com/repos/RodrigoCollins/maestro-calc)                                                                                                                                                                          | No licence reported by GitHub **[V]**                                                                                                       |
| [alessandrocruz5/invoice-generator](https://raw.githubusercontent.com/alessandrocruz5/invoice-generator/HEAD/docs/SPEC.md)                                                                                                                                                                                                                                                                | Default currency is the Philippine peso and the code is JavaScript **[V]**; about 500 lines by the fetch tool's estimate **[I]**            |
| [ejosterberg/open-sales-tax](https://raw.githubusercontent.com/ejosterberg/open-sales-tax/HEAD/specs/phase-1-foundation/spec.md), phase 1 spec                                                                                                                                                                                                                                            | US sales tax, but a spec for building a service, without three pure functions **[V]**; about 300 lines by the fetch tool's estimate **[I]** |
| [akve9979/rentroll-tools](https://github.com/akve9979/rentroll-tools/blob/HEAD/docs/policies.md)                                                                                                                                                                                                                                                                                          | Late fees, but the policy file is 10 lines **[V]**                                                                                          |
| [gamai-io/one-skeleton-two-apps](https://api.github.com/repos/gamai-io/one-skeleton-two-apps/git/trees/HEAD?recursive=1)                                                                                                                                                                                                                                                                  | Requirements files under 1 KB **[V]**                                                                                                       |
| [GregorBiswanger/featherspec](https://github.com/GregorBiswanger/featherspec)                                                                                                                                                                                                                                                                                                             | The bill-splitting spec is an illustration, not a file in the repository, and the example uses Node.js **[V]**                              |
| [Hugoer/sdd-agent-sandbox](https://api.github.com/repos/Hugoer/sdd-agent-sandbox/git/trees/HEAD?recursive=1)                                                                                                                                                                                                                                                                              | TypeScript project, judging by its file list **[I]**                                                                                        |
| [ayondey47/payroll-overtime-flsa](https://api.github.com/repos/ayondey47/payroll-overtime-flsa/git/trees/HEAD?recursive=1), [JacobDemory/bill-split-calculator](https://github.com/JacobDemory/bill-split-calculator), [kleogeos/freelance-late-fee-cli](https://github.com/kleogeos/freelance-late-fee-cli), [HankHop/Payment_calculator](https://github.com/HankHop/Payment_calculator) | US-related or everyday Python code, but no spec or agent instruction file in the listing **[V]**                                            |

### Sources for this section

All accessed 2026-11-30. Each claim above links its source. The owning sources are the repositories, files,
commit histories and GitHub API responses of
[BenefitChainAI](https://github.com/alihumaira951-cmd/BenefitChainAI),
[kiroween-skeleton-crew](https://github.com/jlhpacheco/kiroween-skeleton-crew) and the repositories in the
table.

### Not verified or not researched in this section

- The search read specs through the fetch tool's model, not as raw text. No code was downloaded, imported or
  run. Line ranges are the tool's estimates.
- README files and `engine.py` for candidate 1 were read at the latest commit at the time (`HEAD`), not by
  SHA. Helper modules and the skeleton engine imported by `parking.py` were not opened.
- How closely any candidate's code matches its spec was not checked. Pull requests, issues and deleted files
  were not checked. For candidates 2 and 3, the removed earlier spec files, the draft task lists they came
  from and the design files were not opened.
- Whether any author agrees to the use of their spec was not asked.
- The search was not exhaustive. GitHub code search needs sign-in and was not used; GitHub's repository search
  refused several requests, one code search site refused its only request, and Sourcegraph returned partial or
  timed-out results. Spec Kit and `CLAUDE.md` candidates on these subjects may exist.

## Sources

All accessed 2026-11-28. Each claim above links its source. The owning sources are:

- The repositories, files, commit histories and GitHub API responses of
  [Sanctioned](https://github.com/Devanshjoshi2804/Sanctioned),
  [smart-downloads-organizer](https://github.com/Ibrahim-alHindi/smart-downloads-organizer),
  [memescope](https://github.com/gaplek15/memescope), [tombstone](https://github.com/DmitriyTopka/tombstone),
  [ghosttalk](https://github.com/mutaher2022skipq/ghosttalk),
  [board-games](https://github.com/nanpuhaha/board-games) and
  [fitdocs](https://github.com/joshua-stauffer/fitdocs)
- [Spec Kit `specify` command template](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md)
- [Clarification features research](clarification-features.md), in this repository

## Not verified or not researched

- The search read no spec in full as raw text. No code was downloaded, imported or run, so "pure" rests on the
  fetch tool's reading of source files. Helper functions imported by `foir_bound` were not opened.
- How closely each candidate's code matches its spec was not checked.
- Repository histories and side files were read only as listed per candidate. Pull requests, issues and
  deleted files were not checked. For tombstone, the older part of the file's history was not read.
- Whether any spec was copied from or into another repository was not searched.
- Whether any author agrees to the use of their spec was not asked.
- The search was not exhaustive. GitHub code search needs sign-in and was not used; several commit searches
  were refused.
