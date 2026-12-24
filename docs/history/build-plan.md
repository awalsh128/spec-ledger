# Build plan: the spec-ledger prototype

> [!NOTE] A finished plan: M0 to M8 are built. The [developer guide](../dev-guide.md) says how the code works
> today.

Status: approved by the owner on 2026-12-04 (Q-134 to Q-137), with the recommended options. Later on
2026-12-04 the owner dropped the settings block (Q-139), which replaces Q-135's prevention: edits to approved
tests are detected, not blocked.

This plans a prototype of the [Phase 1 design](../design.md). Phase 1's gates need users and the owner
deferred that work on 2026-12-03, so nothing built from this plan counts as Phase 1 passed or approved.
Choices below are our proposals. Statements about third-party tools are from memory and unchecked unless
marked otherwise.

## Milestones

The order differs from the design's draft [build steps](../design.md#build-steps), which that section calls a
draft: the command line comes first and the review page comes later, so a check on real code runs at M2. Until
M7 a person writes ledger files by hand. Steps are not estimated.

| M   | Delivers                                                                                                                                                             | Tested by                                                                                                                    | Done when                                                                                                          | Oracle        |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ | ------------- |
| M0  | `pyproject.toml`, package layout, test runner, the public spec fixtures, the oracle-test protection, and the 2026-12-03 deferral recorded in the proposal and design | Fixture provenance test (every fixture has license, source commit and matching hash); an attempted write to a protected test | `pytest` passes offline (the write-refusal check was dropped by Q-139)                                             | No            |
| M1  | `spec-ledger read`: Markdown to proposed clauses with anchors; ledger loader for well-formed files; value types                                                      | Unit tests over the fixtures and small hand-written cases: block rules, skipped blocks, stable anchors, scalars read as text | `read` on each fixture prints the same clauses twice and lists what it skipped                                     | No            |
| M2  | `spec-ledger check` for examples: image build, container runner, runner protocol, judge, outcome comparison, record errors                                           | Oracle tests O2 with a faked runner, plus container tests                                                                    | On a demo project a right function passes and a wrong one fails, with no network                                   | Yes           |
| M3  | Evidence keys, failures file, trust status, git check, `report`, `report --fresh`                                                                                    | Oracle tests O3; temp git repositories                                                                                       | The demo reads example-verified, then out of date after a helper edit, then failing after a bug, and stays failing | Yes           |
| M4  | Generator prototype (Q-50), invariant parser, property checks, shrinking of property failures, replay                                                                | Oracle tests O4; a two-process determinism test for the generator                                                            | A wrong invariant case is found and replayed; a right one reads property-checked with its count                    | Yes           |
| M5  | `search`: sampler boundary, Claude Code adapter and sampling image, probes, grouping                                                                                 | Fake sampler returning fixed candidates; adapter tests over recorded, redacted output streams                                | With the fake sampler, `search` prints disagreements for the demo                                                  | No            |
| M6  | Shrinking, merging, suppression, ranking, open questions, clause "ambiguous"                                                                                         | Unit tests on fixed candidate sets; the status part is oracle test O6                                                        | Same inputs give the same ranked questions                                                                         | Status only   |
| M7  | Review page (Clauses, Question, Ledger), writing answers and confirmations; `bind` and `init`                                                                        | Writer tests (one atomic replace, order and comments kept); HTTP tests on loopback; oracle tests O7                          | A person answers a question on the page and `check` then runs the new example                                      | Confirmations |
| M8  | Event log, and the design's remaining ["could show this design wrong"](../design.md#tests-that-could-show-this-design-wrong) tests                                   | Those tests                                                                                                                  | Each test in that list is mapped to a passing test or named as not covered                                         | Some          |

M5 is built: `search` samples through a container with a pinned Claude Code, and the adapter is untried
against a real session. To try it, run `spec-ledger search`; it builds the sampling image and, without a
sign-in, prints the command for you to run once.

M5 builds and tests without a model. One real sampling run needs the owner to sign in once inside the sampling
image (Q-123); until then the real adapter is reported as untried. The comparison material in the design's
step 6 is interview-and-tester work and is left out.

The suite needs no live model and no network. Container tests need Docker and the local `python:3.12-slim`
image; they are part of the full suite and are reported as not run, never as passed, where Docker is missing.

## Oracle tests

### How approval and protection work

1. The owner approves the lists below, with this plan or per milestone.
2. At the start of M2, M3, M4, M6 and M7 an agent writes that milestone's test files under `tests/oracle/`,
   with no product code. They fail. The owner approves the files themselves (D-13).
3. A manifest, `tests/oracle/APPROVED.sha256`, records the approved hashes. Nothing blocks edits (Q-139); the
   owner compares the hash of this file on each pull request (Q-138).
4. A test that proves wrong while coding stops the work and goes back to the owner.
5. Every pull request lists changes to the judge, the status rules and `tests/oracle/`.

Items marked † rest on a proposed default under [Open items](#open-items-the-first-milestones-need).

### O2: judge, comparison, example checks, record errors (M2)

Demo function: `price(tier, subtotal, coupon_pct)` returning `total` and `discount`, both decimals with 2
places, error `InvalidCoupon`.

| Id    | Input                                                                                                                                                                                                           | Expected                                                 |
| ----- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| O2.1  | expect `total: 144.00`; reply `144.0`                                                                                                                                                                           | pass                                                     |
| O2.2  | expect `144.00`; reply `144.004`                                                                                                                                                                                | fail                                                     |
| O2.3  | output declared 2 places; reply `1.005`, the field not listed in `expect`                                                                                                                                       | fail                                                     |
| O2.4  | declared decimal; reply float `144.0`, int `144`, or string `"144.00"`                                                                                                                                          | fail, each                                               |
| O2.5  | declared int; reply bool `true`                                                                                                                                                                                 | fail                                                     |
| O2.6  | float with precision 2: expect `0.12`, reply `0.125` (exactly representable case, half to even); and expect `0.12`, reply `0.13`                                                                                | pass; fail                                               |
| O2.7  | NaN, Infinity, -Infinity as a float or decimal output                                                                                                                                                           | the case fails before comparison                         |
| O2.8  | record output with keys in another order; list in another order                                                                                                                                                 | equal; not equal                                         |
| O2.9  | date-times for the same instant with different offsets                                                                                                                                                          | not equal                                                |
| O2.10 | expect `raises: InvalidCoupon`; reply that error, another error, a value                                                                                                                                        | pass; fail; fail                                         |
| O2.11 | expect values; reply an unlisted exception                                                                                                                                                                      | error                                                    |
| O2.12 | expect lists `total` only; `discount` differs                                                                                                                                                                   | pass, and the unchecked field is reported                |
| O2.13 | all listed fields match in both runs†; match in one run only                                                                                                                                                    | pass; flaky                                              |
| O2.14 | reply is missing, extra, repeated, out of order, unreadable, or has an unknown id                                                                                                                               | error for every case sent to that process                |
| O2.15 | runner exits early, or a case exceeds the time limit                                                                                                                                                            | error, never pass                                        |
| O2.16 | entry point or a source-root module reported loaded from outside the run copy                                                                                                                                   | error                                                    |
| O2.17 | container: function prints to stdout; writes junk to fd 1                                                                                                                                                       | result unchanged; error or unchanged, never a false pass |
| O2.18 | container: function reads the ledger path, writes outside scratch, opens a socket                                                                                                                               | each fails inside the function                           |
| O2.19 | container: stale installed copy of the entry module, and of a helper                                                                                                                                            | error                                                    |
| O2.20 | no confirmed binding†, function not found, unsupported type, Docker missing                                                                                                                                     | no evidence written; reason named                        |
| O2.21 | only `source: generated` examples                                                                                                                                                                               | no check, no pass                                        |
| O2.22 | empty `expect`; two same-`given` examples with incompatible `expect`; NaN in a record or domain; `raises` not in the binding; output named `raises`; duplicate id; value outside the domain†; unknown `version` | record error; non-zero exit                              |
| O2.23 | request sent to the runner                                                                                                                                                                                      | holds inputs and case id, never an expected value        |

### O3: evidence keys, failures file, trust status (M3)

| Id    | Input                                                                                                                                       | Expected                                                                           |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| O3.1  | change, one at a time: helper file, constant, example, clause text, anchor, binding, invariant, requirements file, image id, oracle version | the matching key changes, evidence reads out of date, headline is not verified     |
| O3.2  | change a ledger, failures file, `__pycache__`, state directory, `.git`                                                                      | `code_hash` unchanged                                                              |
| O3.3  | edit a source file during a run                                                                                                             | evidence carries the hash of the copy that ran                                     |
| O3.4  | each status-table row alone, and each adjacent pair at once                                                                                 | the earlier row is the headline                                                    |
| O3.5  | every status line                                                                                                                           | names its tier and code hash, or says "not checked"                                |
| O3.6  | fail, then change code and records without rechecking                                                                                       | failing                                                                            |
| O3.7  | delete the state directory; fresh clone with the committed failures file                                                                    | failing in both                                                                    |
| O3.8  | damaged or schema-invalid failures file                                                                                                     | record error, no covered clause reads passing, non-zero exit, file not overwritten |
| O3.9  | delete a failing example, with and without others left; re-add the same id and pass                                                         | stays failing until confirmed                                                      |
| O3.10 | edit a failing example so it passes                                                                                                         | clears without confirmation                                                        |
| O3.11 | change the binding on a failing clause so it passes                                                                                         | stays failing                                                                      |
| O3.12 | source changed; a run started before the failure was recorded                                                                               | nothing clears                                                                     |
| O3.13 | flaky failure, 19 passing runs then a fail; 20 in a row                                                                                     | stays; clears†                                                                     |
| O3.14 | two overlapping writers recording different clauses                                                                                         | both entries present                                                               |
| O3.15 | remove a failing clause, then its whole ledger; change its Markdown                                                                         | `report` lists it and exits non-zero                                               |
| O3.16 | check cannot start, or ends too few, on a failing clause                                                                                    | name stays                                                                         |
| O3.17 | picked decision with accepted example and no evidence; example deleted; after pick and pass, code changed                                   | human-confirmed; not human-confirmed; out of date, not human-confirmed             |
| O3.18 | forged evidence file, then `report --fresh`                                                                                                 | the forged pass is ignored                                                         |
| O3.19 | modified, deleted, untracked records; no git repository                                                                                     | "records not committed"; "record changes cannot be checked"; headline unchanged    |
| O3.20 | verified line                                                                                                                               | counts examples by source and says authorship is not established                   |

### O4: invariant parser and property checks (M4)

| Id    | Input                                                                                                   | Expected                                                     |
| ----- | ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| O4.1  | `discount >= 0 and discount <= subtotal`; `abs`, `min`, `max`, `len`; literal `0.1 + 0.2 == 0.3`        | evaluates; literals exact                                    |
| O4.2  | `__import__('os')`, `x.y`, `x := 1`, `lambda`, `open('f')`, subscripts, comprehensions, unknown name    | rejected at load; nothing executes                           |
| O4.3  | output sharing an input name                                                                            | read as `out_<name>`                                         |
| O4.4  | divide by zero, None comparison, decimal plus float, huge power on one case among passing ones          | result error                                                 |
| O4.5  | NaN output under `not (x < 0)`                                                                          | not a pass                                                   |
| O4.6  | listed error on some cases                                                                              | invariant skipped there; skip count shown                    |
| O4.7  | 99, 100, 101 evaluated cases from a large domain                                                        | too few; pass; pass                                          |
| O4.8  | domain of three: all evaluated; one never run; one raises a listed error                                | property-checked; not; not                                   |
| O4.9  | unlistable or empty domain with fewer than 100 cases                                                    | not a pass                                                   |
| O4.10 | same seed in two processes, and after an unrelated source edit                                          | identical cases                                              |
| O4.11 | result depends on call order or a module global that the two orders expose                              | flaky                                                        |
| O4.12 | property failure, nothing fixed, different seed                                                         | stays; replay required                                       |
| O4.13 | fix passes replay but a new full pass fails; both pass                                                  | stays; clears                                                |
| O4.14 | confirmed binding change that makes a stored case invalid                                               | that case dropped; the rest and a full pass clear            |
| O4.15 | one invariant passing, another without a current pass; no accepted examples with all invariants passing | not property-checked; property-checked showing zero examples |

### O6 and O7: ambiguity status and confirmations (M6, M7)

| Id   | Input                                                               | Expected                                                    |
| ---- | ------------------------------------------------------------------- | ----------------------------------------------------------- |
| O6.1 | open unsettled question; passing evidence                           | ambiguous, tier listed under it                             |
| O6.2 | records settle the question                                         | not ambiguous; question still listed                        |
| O6.3 | state directory deleted                                             | search line reads "not searched"                            |
| O7.1 | confirm removal of a deleted check, removed clause, orphaned clause | only that name or entry goes                                |
| O7.2 | confirm a binding change                                            | `binding_hash` moves; failure still needs a pass            |
| O7.3 | confirm moved text                                                  | earlier passes out of date; unticked decisions do not count |
| O7.4 | confirmation overlapping a `check`                                  | both changes present                                        |
| O7.5 | page request without the token, or from the command line            | refused; no command confirms or answers                     |

### What the protection does not stop

Recorded after the M0 review, 2026-12-04. The settings block refused, in a throwaway probe, a Bash redirect,
`touch`, the Write tool, a write from Python and a rename of the parent directory. It has not been tried in
this worktree. It needs every Unix socket open, because the sandbox otherwise fails to start commands on the
owner's machine, so these stay open, none tried:

- a Docker mount of `tests/oracle/`, or driving another terminal through Pane;
- committing different content for an oracle file with git, without touching the file;
- changing a test and `APPROVED.sha256` together by any of the routes above;
- changing what the tests run against (`src/`, the virtual environment);
- another worktree or clone, which the block does not cover.

The oracle tests therefore run with their own config (`tests/oracle/pytest.ini`), and each pull request states
the hash of `APPROVED.sha256` for the owner to compare with the one last approved. The owner accepted this on
2026-12-04 (Q-138) and does not use the settings block (Q-139), so direct writes are open too. The block's
probe results above are kept as a record.

## Public spec fixtures

Under `tests/fixtures/specs/<owner>-<repo>/`: the spec file byte for byte, the repository's `LICENSE`, and
`SOURCE.toml` (URL, commit, path, license, date fetched, SHA-256). One test checks all of that. No repository
code is copied; the functions the tests check are our own and say so.

| Spec                                                                                                                         | Pinned commit                                              | License | Exercises                                                            |
| ---------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- | ------- | -------------------------------------------------------------------- |
| [jlhpacheco/kiroween-skeleton-crew](https://github.com/jlhpacheco/kiroween-skeleton-crew), parking permits                   | `0cd5462`                                                  | MIT     | Kiro layout, glossary, the one judged spec                           |
| [Ibrahim-alHindi/smart-downloads-organizer](https://github.com/Ibrahim-alHindi/smart-downloads-organizer), invoice extractor | `8cb6150`                                                  | MIT     | Dates, amounts, strings                                              |
| [Devanshjoshi2804/Sanctioned](https://github.com/Devanshjoshi2804/Sanctioned), `docs/SPEC.md`                                | a commit holding both spec and license, expected `9c39ad2` | MIT     | Long generic Markdown with code blocks (and tables, to be confirmed) |
| [nanpuhaha/board-games](https://github.com/nanpuhaha/board-games), `05-actions.md`                                           | `45afd51`                                                  | MIT     | Non-English text                                                     |

Commits and licenses come from
[trial-specs.md](https://github.com/awalsh128/spec-ledger/blob/e42b42ec02f0e8123003f11084a9576b5eda19f5/docs/trial-specs.md),
whose reading used a fetch tool that paraphrases; M0 rechecks each license at the pinned commit and reads each
file for personal data. A file that fails either check is left out and reported. A `LICENSE` names its
copyright holder; we keep it because the license requires it.

## Open items the first milestones need

Items from [Open until the build needs them](../design.md#open-until-the-build-needs-them). The first three
are asked on their own (Q-134 to Q-136). The rest are proposed defaults, accepted by approving this plan
(Q-137) along with the milestone order, the oracle test lists and the fixtures.

### Libraries and tooling (Q-134, M0)

| Option                                                                                 | Consequence                                                                                                                             |
| -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| **Recommended:** Python 3.12 or later, `uv`, `pytest`, `ruamel.yaml`, `markdown-it-py` | Two runtime libraries. `ruamel.yaml` is chosen for keeping comments and order on write; M1 tests that scalars can still be read as text |
| Same with `PyYAML`                                                                     | Better known, but it drops comments, so M7 would need its own comment-keeping writer                                                    |
| Hand-written Markdown block splitter, `ruamel.yaml` only                               | One fewer library; we own the Markdown edge cases                                                                                       |

### Keeping agents from editing approved tests (Q-135, M0)

| Option                                                                                                                                                  | Consequence                                                                                                                                                                                          |
| ------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Recommended:** Claude Code deny rules for edit tools and a sandbox deny-write on `tests/oracle/`, set in the owner's settings, plus the hash manifest | Prevents edits if those features work as we recall; M0 tries a write both ways and stops if either succeeds. Covers Claude Code only. You paste one settings block, and lift it to approve new tests |
| You make the directory and its parents' entries root-owned with `sudo` after each approval                                                              | Independent of the agent tool; fiddly with git and worktrees, and one command per approval                                                                                                           |
| Hash manifest and pull request review only                                                                                                              | No setup, but detects instead of preventing, which does not meet Q-36 without changing it                                                                                                            |

### How a confirmed binding is recorded (Q-136, M2)

| Option                                                             | Consequence                                                                                                                                                            |
| ------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Recommended:** `confirmed: <hash of the binding>` in the binding | An edited binding stops counting until reconfirmed. Until M7 a command prints the hash for you to paste. An agent could still write it; the git check shows the change |
| `confirmed: true`                                                  | Simpler; an edited binding still looks confirmed                                                                                                                       |
| No marker until the review page exists                             | Nothing to type; `check` trusts any binding, including an agent's draft                                                                                                |

### Proposed defaults

| Item                                       | Default                                                                                                         | Why                                                    |
| ------------------------------------------ | --------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| Configuration, state                       | `spec-ledger.yaml` at the repository root; `.spec-ledger/`                                                      | One file to find, one directory to ignore              |
| Example runs                               | 2                                                                                                               | The design's draft                                     |
| Limits                                     | 5 s a case, 60 s a process, 512 MB                                                                              | Guesses; configurable                                  |
| Dependency files                           | `pyproject.toml`, `requirements*.txt`, `uv.lock`, `poetry.lock`, `Pipfile.lock`; image rebuilt when any changes | So a pass cannot use old dependencies under a new hash |
| Local dependencies outside source roots    | Not covered; `report` says so                                                                                   | Smallest honest option                                 |
| Example value outside the binding's domain | Record error                                                                                                    | It describes behavior the binding says cannot happen   |
| Two results with the same four keys        | The later one counts                                                                                            | A recorded failure persists anyway                     |
| Twenty flaky passes                        | Counted in the failures file; one `check` runs one                                                              | Survives deleted state                                 |
| Output fields no example checks            | Shown by name                                                                                                   | Names say more than a count                            |
| New libraries or CI beyond the above       | Asked first                                                                                                     | AGENTS.md                                              |

CI is not part of this plan. Later reports will ask, when reached: whether a replayed case that now raises a
listed error passes (M4), an orphaned clause's headline (M3), how a dismissed question is recognized in a new
sample and what "settled" means (M6), and what confirming changed text rewrites (M7).
