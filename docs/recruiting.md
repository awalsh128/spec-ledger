# Recruiting the interviews

Status: draft. Nothing has been sent or posted. The owner chose the channels, incentive, dates, source of testers, screening and counting rules and the invitation wording changes on 2026-11-30 ([decisions](#decisions), also in the [design's table](design.md#owner-decisions)). The owner will be the first tester. Names of other testers and the first-access date were deferred on 2026-12-01 ([issue 6](https://github.com/awalsh128/spec-ledger/issues/6)).

This draft helps line up the 8 target-user interviews in the [interview guide](interview-guide.md). Interview until 8 people have each taken part and shared a spec, replacing anyone who cannot (Q-87, in the guide), so expect to invite more than 8. How many more, and how long it takes, is not estimated.

The wording, channel notes, effort levels and tracking layout are our judgment and have not been tried, unless a source or a decision is named. No venue's rules have been checked.

## Plan

| What | Choice |
| --- | --- |
| Channels | Direct messages to people you know, and their referrals (Q-113) |
| Wider channel | Authors of public spec files, added only if fewer than 8 people have passed screening by the check date (Q-113, Q-118) |
| Incentive | None (Q-114) |
| Start inviting | 2026-12-07 (Q-115) |
| Check how many have passed screening | 2026-12-18 (Q-115, Q-118) |
| Aim to finish interviews | 2027-01-22 (Q-115) |
| Testers | Drawn from interviewees (Q-116) |

The dates are targets, since recruiting time is not estimated.

## Before sending anything

The guide's [rules for every contact](interview-guide.md#rules-for-every-contact) apply to invitations, posts, replies and profile links.

| Risk | Keep out |
| --- | --- |
| Names or links the project | The project name, a repository link, a file or screenshot from it |
| Describes the tool | "I'm building", "tool", "open source", "ledger", "verify" |
| Names the problem being tested | "ambiguity", "misread", "two readings", "silent choice". It would also draw people who already have such a story and inflate the case count |
| Hints at scope or the bar | "Python", "functions", "8 people", "3 months", "an hour of rework", how clauses are counted |
| Hints at testing | "try", "beta", "early access" (Q-116) |
| Reuses our material | Any example from the proposal, design or trial documents |

The table covers what you write to people. Ask the interview questions as the guide words them.

If asked why, use the guide's line: "I'm studying how people work from written specs with coding agents. I can't share more yet."

## Messages

Send these from your own account. Fill in the brackets. Add no link. The short one is also the [invitation in the guide](interview-guide.md#invitation); change both together.

### Short direct message

For someone who knows you.

> Hi [name], I'm researching how people work from written specs with coding agents. Could I have 30 minutes to hear about your recent experience? There's nothing to buy or install. I'd also need to look at one spec file and the code it describes. If you can't show those, that's completely fine and we'll leave it there. Just let me know. My notes and your files stay private, and anything I write up from them is only counts and percentages, under a number instead of your name.

### Longer message

For a referral, or someone who doesn't know you.

> Hi [name],
>
> I'm Andrew Walsh. [One sentence on how you found them or who referred you.] I'm researching how people work from written specs with coding agents, and I'd like 30 minutes to hear about your recent experience.
>
> I'd ask how you work today, starting with a recent change you had an agent make from a written spec. I'll ask before taking notes, and you can skip any question. There's nothing to buy or install.
>
> I'd also need to see one spec file and the code it describes. Could you send me a copy I can read after the call? If you'd rather show them on screen, that works too. Please only send or show files you're allowed to share. If you can't share any, that's completely fine and we'll leave it there. Just let me know.
>
> My notes and your files stay private. Anything I write up from them is only counts and percentages, under a number instead of your name. I also won't send your files to an AI model or any other outside service unless you agree in writing.
>
> If you can take part, what time would work? I'm hoping to finish by January 22.

### Keeping the promise

Both messages bind you and the agents you work with. On sending files to a model or outside service, the guide is stricter than the longer message: it also requires that this be needed for a later step.

| What you write up | Allowed |
| --- | --- |
| The guide's [result table](interview-guide.md#result) | Yes. It holds totals, the median and whether the bar was met |
| Each participant's clause counts and share, under P1, P2 and so on | Yes |
| Cases of replaced people, which the guide reports separately | As counts only |
| The [totals by channel](#totals) | Yes |
| Names, quotes, case descriptions, file names, links, or a participant's language, role or channel | No. These stay with your private notes |

The guide's [case table](interview-guide.md#judging-the-case) quotes instructions, so it stays with the notes too.

## Screening

Send these only in a direct reply, after someone shows interest. They follow the guide's definition of a [target user](interview-guide.md#who-to-ask), which comes from the proposal, so do not put them or that definition in a public post, a sign-up form or a recruiting service. Asking them in a direct reply is the guide's own step.

> Thanks, [name]. A few quick questions first:
>
> 1. What's your role?
> 2. Do you write specs or instructions in files that a coding agent works from? Roughly how often?
> 3. Which language is most of the code the agent writes for you?
> 4. In the last few weeks, has there been more agent-written code than you could read closely?
> 5. Can you let me look at one spec file and the code it describes? I won't share them.

Questions 2 to 5 are the guide's questions 1 to 4. Question 1 is added to check the role in the definition. Besides the other checks below, someone needs a yes to both question 2 (specs in files) and question 4 (more code than they can read) (F-3).

| Check | Goes ahead if | Notes |
| --- | --- | --- |
| 1. Role | Engineer or tech lead | |
| 2. Specs in files | Yes | Record how often. No minimum is set |
| 3. Language | Any answer | Record it. It never screens anyone out, since the clause count depends on it |
| 4. More code than read | Yes | |
| 5. Can share | Yes, on screen or as a copy | Needed to be one of the 8 (Q-87). A "no" is not scheduled (Q-119) |
| Works on this project | No | Our judgment, from the guide. Check it yourself; asking would reveal a project |

Where you recruit affects the result. Only existing importable Python functions count as handled (Q-88, in the guide), so a Python-heavy group of contacts is likely to raise the share and a mixed one to lower it. Choose people by whether they fit the target user.

## Channel options

"Reveals" assumes the messages above, with nothing added.

| Channel | Use | Effort | Who it reaches | What it reveals, and risks |
| --- | --- | --- | --- | --- |
| A. Direct messages to people you know | First | Low | Colleagues and peers, past or present, who use coding agents. Limited by your network, and they may answer more kindly than strangers | Your interest in the topic, to each recipient. Any message can be forwarded |
| B. Referrals from contacts and interviewees | First | Low. The guide already asks "who else works this way" | One step beyond your network, probably with similar habits | The same, to more people. The referrer may add their own guess about why |
| C. Direct messages to authors of public repositories with spec files | Only if fewer than 8 have passed screening by 2026-12-18 | Medium to high: find, check and write to each | Strangers with at least one visible spec. Likely to lean to public and personal projects | Your name and interest, to a stranger who may post the message. Do not open an issue or comment in their repository, which is public. Check the host's rules on unsolicited contact first |
| D. A post from your own social account | Not chosen | Low to post, medium to screen replies | Your followers and whoever they pass it to. May not match the target user | Public, tied to your name and date, and may be copied even if deleted. Comments will ask what it is for |
| E. A post in a coding-agent forum or chat community | Not chosen | Medium: find one, read its rules, join if needed | Strangers who use agents | Public to members, possibly searchable. A community for one spec tool or one language shows which area you are looking at and narrows who answers |
| F. Local meetup or event, in person | Not chosen | Medium to high | Few people, limited to who attends | What you say aloud. Follow-up questions are harder to deflect |
| G. Paid recruiting service | Not chosen | Medium, plus a fee and an account | People the service has on file. Fit is unknown | Your screening criteria go to an outside service, and they come from the proposal. That conflicts with the [confidentiality rule](../AGENTS.md#confidentiality) as written |

If you use C, leave out the authors of the specs used in the [side-by-side trial](side-by-side-trial.md): their specs are our examples, which are not to be reused. Agreement to send public specs to a model covered that trial only, and authors are asked before any further use ([design](design.md#owner-decisions), Q-104). Pick people by reading their repositories yourself.

## Testers

Testers are drawn from interviewees (Q-116):

- Invitations and screening say nothing about testing.
- At the close of the interview, about later contact or testing, ask only whether you may contact them again, as the guide already does.
- The owner will be the first tester. The names of other testers and the date of first access were deferred on 2026-12-01 ([issue 6](https://github.com/awalsh128/spec-ledger/issues/6)); neither is supplied yet (Q-62, Q-64).

## Tracking

Keep names, contact details, messages, notes and files outside this repository ([guide](interview-guide.md#rules-for-every-contact)).

### Private tracker

Copy this blank table to a place outside any repository and fill it in there. Keep the list that matches each ID to a person outside too. Give a participant number (P1, P2 and so on) once someone takes part.

| ID | Channel | Invited (week) | Status | Role fits | Specs in files, how often | Main language | More code than read | Can share | Interview date | Participant | Spec shared | May contact again | Next step |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | | | | | | | | | | | | | |

Status is one of: invited, no reply, declined, screening, screened out, scheduled, interviewed, counted (took part and shared a spec), replaced (took part and shared none).

Record each interview in the guide's [participant record](interview-guide.md#record-for-each-participant), also outside the repository.

Someone who only shows the files on screen counts toward the 8 if every clause can be counted while the files are visible, during the call or in a second sitting (Q-117). The share needs every clause (Q-88, in the guide).

### Totals

Only counts go here: no IDs, dates for one person, languages, quotes or links.

| Channel | Invited | Replied | Passed screening | Interviewed | Counted toward the 8 | Replaced |
| --- | --- | --- | --- | --- | --- | --- |
| A. People you know | | | | | | |
| B. Referrals | | | | | | |
| C. Public spec authors | | | | | | |
| Total | | | | | | |

## Decisions

Made by the owner on 2026-11-30.

| Question | Decision |
| --- | --- |
| Q-113: which channels? | Contacts and referrals first; authors of public spec files if too few qualify by the check date (see Q-118) |
| Q-114: any incentive? | None |
| Q-115: when? | Invite from 2026-12-07, check on 2026-12-18, aim to finish by 2027-01-22 |
| Q-116: where do testers come from? | Interviewees. About later contact or testing, ask only whether you may contact them again; the others' names and first-access date were deferred on 2026-12-01 |
| F-2: should the longer invitation ask for a copy? | Ask for a readable copy without requiring it; showing on screen is still possible |
| F-3: who passes screening? | Only those who both write specs in files and have more agent-written code than they can read, with the added role question |
| F-4: what do invitations say about privacy? | Notes and files stay private, and anything written up from them is only unnamed counts and percentages |
| F-5: keep "only counts and percentages" in that line? | Yes |
| Q-117: does someone who only shows the files on screen count toward the 8? | Yes, if every clause can be counted while the files are visible |
| Q-118: what on 2026-12-18 adds authors of public spec files? | Fewer than 8 people have passed screening |
| Q-119: do invitations say it ends there for someone who cannot show the files? | Yes, both add "and we'll leave it there" |
