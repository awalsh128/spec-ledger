# Side-by-side trial: three ways to find ambiguity

Status: the methods have been run, on a fourth spec as well. The owner has judged the fourth spec's sample
and, with low confidence, part of the loan findings. The owner then chose the plain prompt as the comparison
baseline (Q-98). The [results](side-by-side-results.md) give what happened.

Before the build, three methods are tried on three real specs: a prompt that asks an agent for ambiguities,
Spec Kit's clarify command and a hand-run comparison of candidate implementations. The Spec Kit and Kiro
clarification docs [have been read](clarification-features.md), after which the owner chooses the baseline for
the later comparison (Q-59, [design, Before the build](design.md#before-the-build)). The owner chose the plain
prompt (Q-98). This work was done before the throwaway test started (Q-67, Q-122). The steps below are our
proposal and judgment; only what cites a Q number is decided.

## What the trial should tell us

Whether comparing candidate implementations finds questions worth asking that a prompt or a shipped
clarification step misses, and at what cost in time and effort. Three specs cannot show that any method is
better in general.

## Decided

| Point           | Decision                                                                                                                                                                                 |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Methods         | The prompt and the candidate comparison (Q-59), plus Spec Kit's clarify command (Q-91). Kiro is not run                                                                                  |
| Specs           | Three from public repositories (Q-92)                                                                                                                                                    |
| Judge           | The owner (Q-92)                                                                                                                                                                         |
| Author consent  | Public specs went to a model without asking their authors. Allowed for this trial only (Q-104)                                                                                           |
| Findings judged | A sample of 59: every finding that method B or C reached and 10 random others from each spec (Q-95)                                                                                      |
| Easier spec     | A fourth, simpler spec related to the United States is added for judging (Q-97). The earlier loan marks are kept, flagged as low confidence                                              |
| Script          | A throwaway script may run the candidates before Phase 1 is approved, in a container with no network and no access to the repository. It is discarded and is not part of the tool (Q-93) |

## Choosing the specs

Each spec should:

- be one someone plausibly gave a coding agent;
- be short enough to review in an hour (our judgment);
- describe at least a few existing or planned Python functions with [supported types](design.md#binding), so
  that candidates can be run;
- come from a different repository and author from the other two;
- be under a permissive license, recorded with a link to a fixed commit;
- show no earlier clarification session or ambiguity analysis, which would favor or handicap a method;
- not be one of the prepared specs of the later comparison, which testers must not see (Q-68).

The three below are the [candidate search](trial-specs.md)'s recommendations. All are under the MIT license,
Kiro-style or free-form (no Spec Kit spec passed), and no clarification session showed in the parts given to
the methods or in a search of each file.

| Spec, at a fixed commit                                                                                                                                                       | Part every method is given  | Functions for method B                                | Main doubt                                        |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------- | ----------------------------------------------------- | ------------------------------------------------- |
| [Sanctioned](https://github.com/Devanshjoshi2804/Sanctioned/blob/9c39ad2e59189c6cbafe2a900b5e3fb2e7e3912a/docs/SPEC.md): home-loan eligibility                                | Sections 4 and 5, 177 lines | `assessed_income`, `ltv_bound`, `max_sanction`        | A portfolio project                               |
| [Invoice extractor](https://github.com/Ibrahim-alHindi/smart-downloads-organizer/blob/86b3291ccf227b04892480f10c6094488cf7a295/.kiro/specs/invoice-extractor/requirements.md) | Whole file, 133 lines       | `detect_invoice`, `extract_date`, `extract_amount`    | Spec and code may have been generated together    |
| [MemeScope](https://github.com/gaplek15/memescope/blob/2af69ed576fa35f2df25fe34a7115eef022b96d4/.kiro/specs/memescope/requirements.md): token screening                       | Whole file, 202 lines       | `gate_sell_path`, `gate_lp_lock`, `score_and_verdict` | A hackathon entry that may describe existing code |

Method B covers only the three functions picked for each spec, while methods A and C see the whole part. The
picks are ours. Its signatures are ours too: candidates implement them from the spec text and no repository
code is used, so `gate_lp_lock` takes the days to expiry as an input instead of reading a clock. The search
linked earlier commits of the three specs above; each file is identical at both (compared 2026-11-30).

### The fourth spec

Added at the owner's request (Q-97):
[parking permits](https://github.com/jlhpacheco/kiroween-skeleton-crew/blob/0cd5462963e792ab304b128717540c69a024e008/.kiro/specs/app2-parking-permits/requirements.md),
MIT license. Every method is given the file through Requirement 5 plus its out-of-scope list, 114 lines.
Method B's functions are `clean_plate`, `check_rules` and `fee_and_payment`. The
[search](trial-specs.md#a-simpler-us-spec) ranked another candidate first. We picked this one for its plainer
subject, although its only tie to the United States is fees in dollars, its functions had to be shaped by us,
and it describes existing demo code.

## Handling the material

- Only public specs were sent to a model, and only to the agent's own provider; their authors were not asked.
  The owner allows that for this trial only, so ask the authors before any further use (Q-104). Private specs
  would need their owner's written agreement.
- Keep copies of the specs, the raw outputs and the notes outside this repository's history. The report links
  each spec and quotes only short passages.
- Treat spec text and candidate code as untrusted. Run candidate code only in a container with no network and
  no access to this repository or the user's files (Q-7, Q-93).

## Common settings

Use the same model for all three methods, so the difference is the method. Each agent session starts in a new
empty directory, with the user's own instruction files, memory, plugins and connected services switched off.
Record the model, agent version, time taken, usage as the agent reports it and the full answer.

## Method A: one prompt

For each spec, start one session with no tools. Send this text followed by the spec:

> List every place where this specification can reasonably be read in more than one way. For each, quote the
> text, give one concrete example input, and give the different outputs each reading would produce. Do not
> choose between them. If there are none, say so.

Run it once, as a user would.

## Method B: candidate comparison by hand

1. Pick the functions the spec describes and write each function's inputs, outputs, domain and valid errors by
   hand.
2. For each function, ask for 8 implementations, each in a new session with no tools, given the signature and
   the spec text. Eight is the [design's starting count](design.md#candidate-sampling).
3. Write probe inputs by hand and with simple generation: boundary values, numbers named in the spec and
   random values from the domain.
4. Run every candidate on every probe in the container. Discard candidates that fail to load or give different
   results on repeat, and record why.
5. Group candidates by output. For each distinct split, keep the smallest input found.
6. Record setup time, run time, sessions, usage and how many candidates were usable.

The hand work in steps 1 and 3 can steer what is found. Write both before reading the output of methods A and
C, and keep what was written.

## Method C: Spec Kit clarify

1. Install a pinned Spec Kit release in a new scratch project and copy the spec in as the feature's `spec.md`.
2. Run the clarify command once in a new session, with only the tools it needs to read and edit that project.
3. Answer every question by accepting the recommended or suggested answer, so that the session goes on without
   a person's judgment entering it.
4. Record each question as asked, whether the limit of 5 was reached, and anything the closing report lists as
   deferred or outstanding.

Each question asked is a finding. Deferred items are listed in the report and not judged. The limit of 5 caps
this method's count, so say so beside any comparison of counts.

## Judging

1. Rewrite every finding from the three methods in one form: the spec text concerned (or "the spec says
   nothing") and the competing readings in a sentence each. Leave out inputs, outputs, option letters and
   anything else showing which method found it. Keep those privately, noting which findings came with a
   literal input and computed outputs.
2. Merge findings that are the same question, keeping a private note of which methods found it.
3. Shuffle the findings within each spec.
4. The owner marks each finding in the sample (Q-95): worth asking / the spec already answers it / not a real
   question. The [results](side-by-side-results.md#judging) say how the rest are estimated.
5. Only then reveal the methods.

## Limits

- The owner judges without knowing what the spec's author meant (Q-92).
- Public specs and their code may be in the model's training data, which could help any method resolve a gap
  the way the author did.
- Whoever runs the methods also rewrites the findings. Say who did.
- A judge who also ran a method may recognise its findings. Say so in the report if that happens.

## Report

For each spec and each method:

| Measure                                            | A: prompt | B: comparison | C: clarify |
| -------------------------------------------------- | --------- | ------------- | ---------- |
| Findings                                           |           |               |            |
| Worth asking                                       |           |               |            |
| Already answered by the spec                       |           |               |            |
| Not real                                           |           |               |            |
| Worth asking and found by this method only         |           |               |            |
| Findings with a literal input and computed outputs |           |               |            |
| Person's attended time                             |           |               |            |
| Waiting time                                       |           |               |            |
| Sessions and usage                                 |           |               |            |

Add what each method missed, the effort method B needed that a tool would have to remove, and any spec where a
method could not run and why. If an agent runs the trial, attended time is not a person's time; say so.

## Then: the baseline

The owner chose the plain prompt as the comparison baseline, in place of prose review (Q-59, Q-98,
[comparison](design.md#comparison-with-a-plain-prompt)). No bar is set for this trial, and its result does not
by itself stop or start the build.
