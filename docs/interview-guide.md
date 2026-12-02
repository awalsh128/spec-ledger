# Interview guide: before Phase 1

Status: draft. No interview has been arranged or held.

This guide serves the interviews that run alongside the throwaway test ([design, Before the build](design.md#before-the-build)). Target users are asked for a recent case where an agent's silent reading cost them, and the clauses in their specs that the tool can handle are counted (Q-52). The wording, order and timings below are our judgment and have not been tried.

## The bar

Fixed before the first interview (Q-52). Work continues only if both hold (Q-65):

1. **Cases.** At least 5 of the 8 participants describe a silent reading that is recent and costly. Recent means within the 3 months before the interview. Costly means at least an hour of rework, or the wrong behavior reached merged code (Q-86).
2. **Fit.** The median participant has at least a third of their clauses handled without a wrapper (Q-85). With eight shares, the median is the average of the fourth and fifth when sorted. Every clause is in the total, and only existing importable functions count as handled (Q-88).

Interview until 8 people have each taken part and shared a spec. Replace anyone who cannot share one; they count toward neither measure (Q-87). A spec shown only on screen counts as shared if every clause can be counted while it is visible (Q-117). Do not change the bar after the first interview.

## Rules for every contact

- **Share nothing from the proposal or the design** ([AGENTS.md, Confidentiality](../AGENTS.md#confidentiality)). Do not name the project, describe a tool, or reuse an example from our documents. If asked why, say: "I'm studying how people work from written specs with coding agents. I can't share more yet."
- **Keep people and their files out of this repository.** Use P1, P2 and so on. Keep names, notes and any files they share outside the repository.
- **Send none of their files to a model or any outside service** unless they agree in writing and it is needed for a later step.
- **Ask about what happened,** not about what they would do. Do not pitch, and do not suggest an example before they have given their own.

## Who to ask

An engineer or tech lead who already runs a spec-driven workflow with a coding agent and reviews more generated code than they can read ([proposal, Product](proposal.md#product)). Our judgment: leave out anyone working on this project.

Screening questions:

1. Do you write specs or instructions in files that a coding agent works from? Roughly how often?
2. Which language is most of the code the agent writes for you?
3. In the last few weeks, has there been more agent-written code than you could read closely?
4. Can you let me look at one spec file and the code it describes? I won't share them.

Question 4 decides whether someone can be one of the 8 (Q-87). Record the answer to question 2 even when it is not Python: the clause count depends on it. The [recruiting plan](recruiting.md#screening) adds a role question first and says who goes ahead (F-3); its questions 2 to 5 are 1 to 4 here.

## Invitation

This is the short direct message, for someone who knows you. The [recruiting plan](recruiting.md#messages) repeats it and adds a longer one for referrals and people who don't know you.

> Hi [name], I'm researching how people work from written specs with coding agents. Could I have 30 minutes to hear about your recent experience? There's nothing to buy or install. I'd also need to look at one spec file and the code it describes. If you can't show those, that's completely fine and we'll leave it there. Just let me know. My notes and your files stay private, and anything I write up from them is only counts and percentages, under a number instead of your name.

## Interview (30 minutes)

**Opening (3 minutes).** Ask permission to take notes. Say they can skip any question.

**How they work (5 minutes)**

- Walk me through the last change you had an agent make from a written spec.
- How did you decide the result was right?

**A case (15 minutes)**

- Tell me about the last time an agent built something that was not what you meant.

Then, for that case, and without supplying answers:

- When was it?
- What had you written or told it? Can you show me?
- What did it do, and what had you meant?
- Did it ask you anything before choosing?
- How and when did you find out?
- What did it cost: time, rework, anything that reached other people?
- What did you change afterwards?
- Has something like it happened since?

If their first case is a plain bug or a broken instruction, record it and ask once: "Any time where what you wrote could fairly be read two ways?" If nothing comes to mind, write "none" and move on. A missing case is a result.

**Today's habits (5 minutes)**

- What do you do now to catch this kind of thing?
- Have you tried anything else for it? What happened?

**Close (2 minutes).** Ask for the spec file and code if not yet shared (one file; our judgment is to count the first one they choose), whether you may contact them again, and who else works this way.

## Judging the case

Do this after the call, from the notes.

| Field | Record |
| --- | --- |
| When | Date or age of the case |
| Instruction | What was written, quoted if shown |
| Other reading | What the agent took it to mean, and what was meant |
| Silent | Did the agent choose without asking? yes / no |
| Cost | In their words, with any figure they gave |
| Evidence | Shown to us / recalled only |

A case is a **silent reading** when the instruction allowed more than one reading and the agent picked one without asking (our wording of the proposal's [first gap](proposal.md#problem)). A bug against a clear instruction is not one. A participant counts under the first measure when at least one of their cases is a silent reading, happened within 3 months, and cost at least an hour of rework or reached merged code (Q-86). Take their account of the date and cost, and record whether it was shown or recalled.

## Counting clauses

Count by hand, privately, after the call. If the spec is only shown on screen, count it while it is visible, during the call or in a second sitting (Q-117). Do not tell the participant the criteria.

1. Split the spec as the [reader would](design.md#reading-a-spec-into-clauses): each list item and each paragraph is one clause. Skip headings, code blocks, tables, block quotes and front matter, and note how much was skipped.
2. Give each clause one class:

| Class | Meaning |
| --- | --- |
| Handled | Describes the behavior of an existing, importable Python function that takes keyword inputs and returns outputs of the [supported types](design.md#binding), with no other objects, stored state or outside services |
| Planned | The same, but the function does not exist yet |
| Wrapper | Testable behavior in Python that needs a wrapper function first |
| Other language | Testable behavior in code that is not Python |
| Not behavior | Anything an input and an output cannot show, such as performance or how a screen feels |
| Unsure | Cannot tell without their help; say why |

A participant's share is **Handled ÷ all clauses** (Q-88). Every other class stays in the total and does not count as handled. Try to settle each "Unsure" clause with the participant; one that stays unsure does not count. Record every class, so the reasons for a low share are visible.

## Record for each participant

```text
Participant: P_
Screening: role fits (y/n) | specs in files (y/n, how often) | main language | more code than read (y/n)
Case: when | silent (y/n) | cost | evidence | counts (y/n)
Spec shared: y/n
Clauses: total | handled | planned | wrapper | other language | not behavior | unsure
Share handled: handled / total
Notes:
```

## Result

| Measure | Value |
| --- | --- |
| Participants who shared a spec (needed: 8) | |
| People replaced because they shared none | |
| Participants with a case that counts (needed: at least 5) | |
| Median share of clauses handled (needed: at least a third) | |
| Bar met? (both measures) | |

Report each participant's counts and share beside the result, and the cases of replaced people separately, as counts only.
