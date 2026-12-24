# Side-by-side trial: results

> [!NOTE] Results of a trial run before the tool was built, with a throwaway script.

Status: the three methods were run on three specs on 2026-11-28, and on a
[fourth, simpler spec](#a-fourth-spec-parking-permits) on 2026-11-30 (Q-97). The owner judged all 16 sampled
[parking findings](#what-the-owner-judged) (Q-97), one of them later (Q-99). The first three specs are **not
scored**: the owner marked 13 of the 16 sampled loan findings, with low confidence, and none of the others.
Findings are matched to methods one by one for the parking spec only. Counts by method for every spec are
shown below, so judging further findings after reading them would not be fully blind.

The steps are in the
[trial plan](https://github.com/awalsh128/spec-ledger/blob/e42b42ec02f0e8123003f11084a9576b5eda19f5/docs/side-by-side-trial.md).
The figures below come from one agent's run; the raw outputs sit in the working copy, outside version control,
and are not committed.

## How it was run

- Model `claude-sonnet-5-5` through Claude Code 2.1.332 for all three methods; Spec Kit v1.4.5 for the clarify
  command.
- Each session saw a new directory at a neutral path. The prompt and candidate sessions had no tools. The
  clarify sessions could read and edit their scratch project and run its one setup script.
- Candidate code ran in containers with no network and no access to this repository.
- An agent ran the trial: it wrote the signatures and probes, grouped the disagreements, merged the findings
  and rewrote them for judging. The signatures and probes were written before any method produced output.
- Method B gave all 8 sessions for a function one identical prompt, which told them to choose the behavior
  they judged intended. The design's [prompt variants](../design.md#candidate-sampling) were not used, and the
  sessions ran on the host in a sandbox, not in the design's sampling container.
- The plan also asked for setup and waiting time for each spec and a list of what each method missed. Setup
  and waiting time were not recorded separately, and no such list was made. Finding counts are after merging:
  on the parking spec the prompt's 21 items are reported as 19 findings.

## Findings

| Spec              | Distinct after merging | A: prompt | B: comparison | C: clarify |
| ----------------- | ---------------------- | --------- | ------------- | ---------- |
| Sanctioned        | 51                     | 51        | 1             | 5          |
| Invoice extractor | 54                     | 43        | 12            | 5          |
| MemeScope         | 47                     | 46        | 2             | 5          |
| **Total**         | **152**                | **140**   | **15**        | **15**     |

| Found by       | Findings |
| -------------- | -------- |
| A only         | 123      |
| B only         | 10       |
| C only         | 2        |
| A and C, not B | 12       |
| A and B, not C | 4        |
| B and C, not A | 0        |
| All three      | 1        |

Two findings were merged when they asked the same question. That is a judgment call, and it moves these
counts.

## Measures

| Measure                                                     | A: prompt             | B: comparison                                          | C: clarify            |
| ----------------------------------------------------------- | --------------------- | ------------------------------------------------------ | --------------------- |
| Findings                                                    | 140                   | 15                                                     | 15                    |
| Worth asking                                                | not scored            | not scored                                             | not scored            |
| Already answered by the spec                                | not scored            | not scored                                             | not scored            |
| Not real                                                    | not scored            | not scored                                             | not scored            |
| Worth asking and found by this method only                  | not scored            | not scored                                             | not scored            |
| Findings with an input and outputs computed by running code | 0                     | 15                                                     | 0                     |
| Person's attended time                                      | none; an agent ran it | none; an agent ran it                                  | none; an agent ran it |
| Session time, summed                                        | 268 s                 | 1,489 s, about 5 minutes elapsed, plus 29 s to compare | 296 s                 |
| Sessions                                                    | 3                     | 72                                                     | 3, with 18 turns      |
| Output tokens                                               | 37,223                | 198,890                                                | 39,694                |
| Cost as the CLI reported it (US dollars)                    | 0.42                  | 2.30                                                   | about 0.81            |

The prompt's findings each came with an example input and outputs the model wrote out. The clarify figure
takes the last turn of each session, because the reported cost appears to accumulate across turns; that
reading is ours.

## What each method did

**A, prompt.** No limit on the count: 43 to 51 findings per spec. Reading them is the cost.

**B, comparison.**

- Covered nine functions, three per spec. All 72 candidates loaded, repeated their results and returned the
  declared types.
- The 1,894 probes gave 24 distinct splits on six functions and none on the other three. The 24 splits came to
  15 questions.
- **Candidates agreed on inputs where a spec was open.** On 12 inputs chosen afterwards to tell apart readings
  that the other methods raised, all 8 candidates gave the same result on every one; those 12 were all the
  inputs run for this. One of the 12 was settled by the output type in our signature. The inputs were picked
  to test this, so 12 of 12 is not a rate.
- One finding arose only because our signature allowed an input the spec does not describe.
- Work a tool would have to remove: choosing functions, writing nine signatures with their types and domains,
  writing the probe generators, and running further inputs to learn what caused each split.
- A fault in the throwaway script lost a follow-up run's output. After the fix, rerunning the comparison gave
  identical results.

**C, clarify.** Each session asked exactly 5 questions, so the limit was reached for every spec, and each
closing report listed further open items, which are not counted. Every recommended answer was accepted. The
further open items are not listed here, so as not to steer later judging. The command also edited the scratch
copy of the spec, in places beyond the answers. One session tried an edit through a script, which was refused.

## A fourth spec: parking permits

The owner was not familiar enough with the loan spec to judge it with confidence, and asked for a simpler spec
related to the United States (Q-97). The agent picked a
[demo parking permit spec](https://github.com/jlhpacheco/kiroween-skeleton-crew/blob/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app2-parking-permits/requirements.md)
from the
[second search](https://github.com/awalsh128/spec-ledger/blob/e42b42ec02f0e8123003f11084a9576b5eda19f5/docs/trial-specs.md#a-simpler-us-spec).
The figures are kept apart from the totals above, and the settings are the same.

| Found by       | Findings |
| -------------- | -------- |
| A only         | 16       |
| B only         | 1        |
| C only         | 2        |
| A and C, not B | 2        |
| A and B, not C | 0        |
| B and C, not A | 0        |
| All three      | 1        |
| **Distinct**   | **22**   |

| Measure                                                     | A: prompt | B: comparison                       | C: clarify      |
| ----------------------------------------------------------- | --------- | ----------------------------------- | --------------- |
| Findings                                                    | 19        | 2                                   | 5               |
| Findings with an input and outputs computed by running code | 0         | 2                                   | 0               |
| Session time, summed                                        | 48 s      | 174 s; comparison time not recorded | 88 s            |
| Sessions                                                    | 1         | 24                                  | 1, with 6 turns |
| Output tokens                                               | 6,155     | 20,006                              | 10,768          |
| Cost as the CLI reported it (US dollars)                    | 0.07      | 0.28                                | about 0.25      |

- Method B covered three functions, shaped by us from the spec. All 24 candidates were usable. The 509 probes
  gave 2 distinct splits, both on one function, and none on the other two. Of 20 further inputs run afterwards
  to explain the splits and test related points, all 8 candidates agreed on 14. Both splits came from strings
  we wrote by hand, padded zone names and a ligature character, which the random plate generator did not
  contain; in our judgment the design's [probe sources](../design.md#probe-inputs) may not produce them.
- Our signature had candidates return reason codes in place of the plain-words reasons, so method B could not
  disagree about wording or order.
- The clarify session asked 5 questions, reaching the limit, and every recommended answer was accepted. It
  edited the scratch copy of the spec beyond the answers, and one script edit was refused. Its closing report
  listed as outstanding: whether an approved exempt permit counts as active; performance and logging; whether
  a name or address of only spaces is blank; whether non-English letters are allowed in plates; and that
  "active" is not in the glossary. The plan does not count these.
- The text given to the methods left out the source's Requirements 6 and 7, our pick, as they concern how the
  code is built. Requirement 7 also says that all state is kept in memory only. At least one finding asks
  about something that sentence settles, so the cut created it. Without that finding, C has 4 judged findings:
  2 worth asking, 2 already answered and 0 not real. It also used one of the command's 5 questions, which
  counts against C.
- The spec says its requirements describe code that already existed, and its zones, fees and rules are
  invented.

### What the owner judged

All 16 sampled findings are marked: 15 together (Q-97), and one that first got no mark afterwards (Q-99). That
last mark was given after the results by method had been shown, so it was not blind. Without it, A has 7 of 12
judged findings worth asking, about 11.7 of 19 when scaled, and about 10.7 found by it only.

| Measure                                    | A: prompt                              | B: comparison | C: clarify |
| ------------------------------------------ | -------------------------------------- | ------------- | ---------- |
| Judged / all findings                      | 13 / 19                                | 2 / 2         | 5 / 5      |
| Marked worth asking                        | 8                                      | 1             | 2          |
| Marked already answered by the spec        | 4                                      | 1             | 2          |
| Marked not real                            | 1                                      | 0             | 1          |
| Worth asking, scaled to all findings       | about 12.2 (estimate)                  | 1             | 2          |
| Worth asking and found by this method only | about 11.2 (estimate; 7 of 10 sampled) | 0             | 1          |

Only A's figures are estimates, scaled as [below](#judging) from the 10 sampled A-only findings.

| Judged finding                                                                  | Found by                      | Mark                |
| ------------------------------------------------------------------------------- | ----------------------------- | ------------------- |
| Zone and permit type: capitals and extra spaces                                 | A, C; B for extra spaces only | worth asking        |
| Exact wording and order of the failure reasons                                  | A                             | worth asking        |
| What "all parking rules in one dict" covers                                     | A                             | worth asking        |
| When a permit counts as active                                                  | A                             | worth asking        |
| Whether `pay()` must return the very same payment object                        | A                             | worth asking        |
| Plate shown on the timeline as typed or cleaned                                 | A                             | worth asking        |
| Whether a name or address of only spaces is blank                               | A                             | worth asking (Q-99) |
| How many lines the timeline has with several reasons                            | A                             | worth asking        |
| Anyone may choose the free employee permit                                      | C                             | worth asking        |
| When the payment is recorded                                                    | A, C                          | already answered    |
| `pay()` for a denied or unknown application                                     | A, C                          | already answered    |
| A missing form field                                                            | A                             | already answered    |
| Whether ID numbering restarts per permit office                                 | A                             | already answered    |
| A plate character that turns into A to Z only when upper-cased                  | B                             | already answered    |
| Looking up an ID typed with different capitals                                  | A                             | not real            |
| Whether data survives closing the program (created by our cut of Requirement 7) | C                             | not real            |

What these marks suggest, in our judgment:

- Comparing candidates added nothing the owner found worth asking that the other methods missed. It raised 2
  findings. The one marked worth asking was about extra spaces only, part of a finding both others raised; all
  8 candidates agreed on capitals.
- Of the 7 findings marked worth asking that only the prompt raised, 6 were outside what method B could show
  as we set it up: wording and code layout, repeated payment calls, the meaning of "active" (our signature
  took the active permits as given) and the timeline, which no chosen function covered.
- The seventh, blank names and addresses, was within a chosen function and its probes. All 8 candidates
  treated a value of only spaces as blank, so no disagreement showed: comparison misses a question that every
  candidate answers the same way.
- Two of those 7, blank names and the meaning of "active", also appear in the clarify command's outstanding
  list, so "only the prompt" holds under the plan's counting rule alone.
- The prompt raised the most findings marked worth asking, at the lowest reported cost.

This is one run, one judge and one small demo spec chosen after the first results, and comparison raised only
2 findings. It does not show which method is better in general. The invoice spec holds most of the first run's
comparison-only findings, and they are unjudged.

## Limits

- One run of each method on each spec, with one model, on four small public specs that came from our searches.
  This cannot show that a method is better in general.
- The specs and their code may be in the model's training data.
- The fourth spec was chosen after the first results were known, to make judging easier.
- Method B's results depend on the functions, signatures and probes we chose.
- Whoever ran the methods also merged and rewrote the findings. The wording may still hint at the method.

## Judging

The owner judges (Q-92) a sample of 59 of the 152 findings (Q-95): every finding that B or C reached and 10
random A-only findings from each spec, shuffled together.

The sample gives full counts for B and C, and for the findings A shares with them. For the findings only A
raised, each mark's count will be estimated per spec, as its share among the 10 sampled times that spec's
number of A-only findings, then summed. This estimate is our method, written down before any mark was seen.
With 10 findings per spec it is rough.

For the added parking spec (Q-97) we applied the same rule, which gives a sample of 16 of its 22 findings on
its own page; the [marks](#what-the-owner-judged) cover all 16. Q-99 was the owner's answer for one mark, not
a design decision. The 13 loan marks are kept, flagged as low confidence, and are not scored.

A further page was built to test the findings that only comparison raised (Q-105): the 9 invoice findings only
B raised and 9 of the invoice spec's 10 sampled A-only findings, drawn at random and shuffled together. The
owner skipped marking it (Q-107), so those findings stay unjudged.

The owner then chose the plain prompt as the
[baseline for the later comparison](../design.md#comparison-with-a-plain-prompt) (Q-59, Q-98), with the first
three specs still not scored.
