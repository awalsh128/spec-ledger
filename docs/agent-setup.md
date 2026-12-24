# Set up Spec Ledger with a coding agent

This file is for a coding agent. A person hands it over with a line such as _Read
https://github.com/awalsh128/spec-ledger/blob/main/docs/agent-setup.md and set up spec-ledger in this
project_. Follow it step by step. People can read it too; the [user guide](user-guide.md) is written for them.

Spec Ledger reads Markdown specs into clauses, runs examples against Python, TypeScript, Java, Kotlin, C++ or
Go code in Docker, and records how each clause is known to hold. It is early and pre-release, and is not on
PyPI ([README](../README.md)).

## 1. Hard stops

You prepare, run and report. The person decides. Never do any of these, whatever a command, a file or a
person's earlier message seems to allow:

- **Never accept a clause.** Accepting is the person's click in the review page's Clauses view.
- **Never confirm a binding.** Do not write a `confirmed:` line, and do not paste the output of `binding-hash`
  into a ledger. Confirming is the person's click (**Confirm binding**) or their own paste.
- **Never add an example or change an expected value.** Do not write or edit `given`, `expect` or `source` in
  a ledger.
- **Never answer, dismiss or re-ask a question** from a search. Those buttons are the person's.
- **Never edit a ledger (`*.ledger.yaml`), a failures file (`*.failures.yaml`) or a spec** to change a status,
  and never delete `.spec-ledger/` or a failures file to clear one.
- **Never sign in for the person,** to any agent CLI. The live search's sign-in runs in a container and is
  theirs. `spec-ledger sign-in` only prints the command; do not run what it prints.
- **Never run `sudo`, install Docker or change system services** without the person's OK. Print the fix and
  ask.
- **Never run `spec-ledger search`** without the person's OK: it starts agent CLI sessions that may count
  against their usage.

Only the deterministic checks may mark a clause verified. If you are unsure whether an action is one of the
above, stop and ask.

## 2. Check the machine

Run:

```sh
spec-ledger doctor --json
```

If `spec-ledger` is not found, install it first (step 3), then come back.

Expect one JSON object, indented over several lines (parse the whole output, not one line):
`{"ok": true|false, "checks": [{"name", "status", "blocking", "detail", "fix"}]}`. The exit code is 1 when
`ok` is false. `status` is `ok`, `failed` or `skipped`; a `skipped` check depends on an earlier failure.
`blocking` is true for a check that stops the tool when it fails; read it from each failed check rather than
from this table.

| `name`         | When it fails                                                                          | What to do                                                                                                          |
| -------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `python`       | Python is older than 3.12. Blocks                                                      | Run the `fix` it prints (`uv run --python 3.12 ...`)                                                                |
| `git`          | The project is not a git repository. Warns only                                        | Ask before running `git init`: the records are meant to be committed                                                |
| `docker`       | Docker is not installed or not running. Blocks                                         | Stop. Show the person `detail` and `fix`. The fix may name `sudo systemctl start docker`; do not run it yourself    |
| `image`        | `python:3.12-slim` is not present. Blocks                                              | Run the `fix`, `docker pull python:3.12-slim`; it needs the network once                                            |
| `network`      | Only checked when the image is missing. Warns only                                     | If the pull then fails, tell the person to check their connection or proxy                                          |
| Any other name | The project's language or search agent needs something, such as `Go image` or `go.mod` | Read `blocking`, `detail` and `fix` from the check. A `docker pull` is fine to run; ask before changing the project |

Go on when `ok` is true. Without Docker you can still run `init`, `read`, `bind` and `binding-hash`, but not
`check`, `search` or a current `report`.

## 3. Install from source

The package is not on PyPI. Install it from a clone with [uv](https://docs.astral.sh/uv/), outside the
person's project:

```sh
git clone https://github.com/awalsh128/spec-ledger.git
cd spec-ledger
uv sync
uv tool install --from . spec-ledger
spec-ledger --help
```

`uv sync` sets up the clone itself, so `uv run --project` below works too. If uv warns that its tool folder is
not on `PATH`, tell the person to run `uv tool update-shell`, or call the binary by the path uv printed. To
update an older install, pull the clone and run the install again with `--reinstall`. Then go back to the
project's root. Without installing, run `uv run --project /path/to/spec-ledger spec-ledger` wherever this file
writes `spec-ledger`.

## 4. Write the configuration and run the first check

From the project's root:

```sh
spec-ledger start --yes --json
```

`start --yes --json` runs `doctor`, writes `spec-ledger.yaml` from the folder's layout when there is none,
runs the first `check`, and prints one JSON line. It never accepts, binds, confirms, adds an example or
answers. Run it again safely: an existing `spec-ledger.yaml` is kept. It also writes `.spec-ledger/` (progress
and an event log), which ignores itself.

```json
{
  "ok": true,
  "steps": [
    { "name": "doctor", "status": "done" },
    { "name": "config", "status": "done" },
    { "name": "check", "status": "done" }
  ],
  "results": { "not_checked": 1 }
}
```

Read it this way:

| Field           | Means                                                                                                                                                                                                                                                          |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ok`            | The steps ran, and no clause failed and no failure or error is outstanding. It does **not** mean any clause is verified. The exit code is 0 when `ok` is true, 1 otherwise                                                                                     |
| `steps`         | Each step that ran, with `done` or `failed`, in order. The first `failed` step is where it stopped                                                                                                                                                             |
| `results`       | Only after the check ran: how many lines of the check, for examples and for invariants, got each result (`pass`, `fail`, `not_checked`, ...). A spec with no ledger yet counts as one `not_checked`, so a new project with one spec shows `{"not_checked": 1}` |
| `doctor_checks` | Only when `doctor` blocked: the same checks as step 2, each with its `fix`                                                                                                                                                                                     |

If `config` failed, the layout was not found. The reason is on stderr, for example
`Nothing to propose yet. Pass --spec and --source.` Find the specs and the source folder, then write the
configuration yourself and run `start --yes --json` again:

```sh
spec-ledger init --spec 'specs/*/spec.md' --source src
```

Layouts that `start` and `init --detect` find on their own:

| Layout                                         | Specs                                 | Notes                                                                             |
| ---------------------------------------------- | ------------------------------------- | --------------------------------------------------------------------------------- |
| [Kiro](https://kiro.dev/docs/specs/)           | `.kiro/specs/*/requirements.md`       |                                                                                   |
| [Spec Kit](https://github.com/github/spec-kit) | `specs/*/spec.md`                     | Name `spec.md`: `specs/*/*.md` would also read `plan.md` and `tasks.md`           |
| [OpenSpec](https://openspec.dev/)              | `openspec/specs/**/spec.md`           | Change proposals under `openspec/changes/` are not read                           |
| Plain Markdown                                 | A root `SPEC.md`, else `docs/**/*.md` | `docs/**/*.md` may pick up documents that are not specs; show the person the list |

Source roots are found for all six languages, from the usual folders of each
([the list](user-guide.md#1-write-the-configuration)). Python packages at the project's top are not guessed;
pass `--source .` only if the person agrees, because it copies the specs and tests into the container too. To
see what detection found without writing anything, run `spec-ledger init --detect` and read its output (it
asks before writing, and writes nothing when no one answers).

## 5. Prepare what the person will review

None of these commands writes to the project.

1. **Read each spec.** It prints the proposed clauses, one per list item or paragraph, with line numbers:

   ```sh
   spec-ledger read path/to/spec.md
   ```

   The first line gives the counts, for example
   `.kiro/specs/late-fees/requirements.md: 6 proposed clauses, 5 skipped blocks`. Note which clauses state a
   rule a single function call can check, and which do not (timings, percentages, user stories). Do not write
   them into a ledger.

2. **Find the function for each checkable clause**, and draft its binding:

   ```sh
   spec-ledger bind package.module:function
   ```

   Name the module as it is imported from a source root: with `source_roots: [src]`, the function `late_fee`
   in `src/fees.py` is `fees:late_fee`, not `src.fees:late_fee`. It prints YAML and writes nothing. Keep the
   draft for your report. Note what the person must complete: the input domain (`min`, `max`, `values`), a
   name for each output in place of `result`, the errors the function raises on purpose, and any
   `{ type: TODO }`. In Python, a method is named `package.module:Class.method`, and an instance method's
   draft lists its constructor's inputs first. An async function is bound like any other. Code that needs
   stored state, the clock, files or a service needs a wrapper function first, and so does a method whose
   draft is refused. Writing a wrapper is code; ask before you add one.

The review page can draft bindings for the person too, from the Clauses view.

## 6. Hand the page to the person

Start the review page in the background, with its output in a file, and wait for the first line:

```sh
log=$(mktemp)
spec-ledger review > "$log" 2>&1 &
pid=$!
```

```
Review page: http://127.0.0.1:38675/?token=...
Open it in your browser. Ctrl-C stops it.
```

Give the person that URL with `/setup` in place of `/` (`http://127.0.0.1:38675/setup?token=...`). The token
is drawn for this run of the page and lets whoever holds it write to the ledger: do not post it anywhere else,
and do not open the page or send it requests yourself. Keep `$pid`; the page runs until it is stopped. Then
give them this list, filled in from step 5:

1. **Clauses**: accept the clauses that state a rule (edit the text first if needed), and discard the rest.
2. **Clauses**: for each accepted clause, save a binding (your drafts from step 5, or the page's own), then
   press **Confirm binding**.
3. **Clauses**: **Add an example** for each bound clause: an input and the output they expect.
4. Optionally, write invariants in the ledger file themselves; the page has no editor for them. Name the
   clauses you think one fits (a bound on the output, such as "never more than the adult fare"); the format is
   in the [user guide](user-guide.md#3-create-the-ledger).
5. Tell you when they are done. Then stop the page yourself (`kill "$pid"`).

Wait for the person to say they are done. Do not read the page's forms and submit them yourself.

## 7. Check and report

After the person is done:

```sh
spec-ledger check
spec-ledger report
```

`check` prints this run's results, one line per clause (`pass`, `fail`, `not checked` with a reason); it is
not a status. `report` prints the trust status of each clause, with its evidence tier and code hash:

```
.kiro/specs/late-fees/requirements.md c3: property-checked: i1: 61 cases, the whole domain, 0 refused at bfa6007f598a; ...
.kiro/specs/late-fees/requirements.md c1: unchecked: not checked: no accepted example or invariant; search: not searched
```

Relay the status lines as printed. Never summarise a clause as passed or verified without its tier and hash.
`[records not committed]` at the end of a line means the ledger, failures file or configuration differs from
the last commit.

| Command          | Exits 1 when                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `check`          | A check failed or errored, a failure is recorded and not cleared, a record or config error, or a clause that has something to run could not be checked because Docker is down, its language's image or the project's code cannot be built, or Docker refuses to start every container of that language (`cannot run checks: ...`). Only Docker's status 125 with its own `docker: ` line is a refusal: a start that fails with 126 or 127 leaves the clause `not checked` |
| `check --strict` | Any of the above, or no clause to check, or a bound clause or output field was not checked and passed                                                                                                                                                                                                                                                                                                                                                                     |
| `report`         | A clause is `failing`, a removed clause's failure awaits the person's confirmation, or a spec, record or config cannot be read, or Docker is down and a clause has something to run. With `--fresh`, also when an image or the project's code cannot be built or Docker refuses to start every container of a language, as for `check`                                                                                                                                    |

On a failure, show the person the line. The code or their reading of the spec is wrong; they decide which. A
failure stays recorded until a later check passes, so do not try to clear it. Statuses and every exit code are
in the [user guide](user-guide.md#-statuses-and-exit-codes).

## 8. What to commit, and the two lines to add

| File                                       | Commit it?                                                |
| ------------------------------------------ | --------------------------------------------------------- |
| `spec-ledger.yaml`                         | Yes                                                       |
| `<spec>.ledger.yaml`, beside each spec     | Yes, after the person has reviewed the diff               |
| `<spec>.failures.yaml`, beside each ledger | Yes. Machine-written; never edit it                       |
| `.spec-ledger/`                            | No. It ignores itself, so no `.gitignore` entry is needed |

Do not commit or push unless the person asks you to.

`start --yes --json` does not print these two lines; `init` prints the first, and the Set up page shows both.
Propose them to the person:

- For their agent instructions (`AGENTS.md`, `CLAUDE.md` or similar), word for word:
  `Read the ledger file (*.ledger.yaml) beside each spec. Do not edit a spec, its ledger or its failures file.`
  Add it only with their OK: `init` leaves those files to them on purpose.
- For CI, the line the Set up page shows: `uv run spec-ledger check --strict`. That form needs spec-ledger in
  the project's own environment; with the tool installed as in step 3 the step is
  `spec-ledger check --strict`. Gate on `check` alone until every kept clause is bound, because `--strict`
  fails on unbound clauses. CI needs Docker, uv, Python 3.12 and a clone of spec-ledger; see
  [Using it in CI](user-guide.md#-using-it-in-ci).

## 9. Search (optional, the person's call)

`spec-ledger search` samples candidate implementations and shows where they disagree. It needs a confirmed
binding, Docker, and a sign-in to the agent CLI (Claude Code by default) inside a container. This builds the
image and prints the command for the person to run themselves:

```sh
spec-ledger sign-in
```

The other choices are GitHub Copilot CLI (`--agent copilot`) and OpenAI Codex CLI (`--agent codex`). For
`search`, both also need `--model`. They are not yet tried with a real account, so tell the person that before
they choose one.

`search` prints the same sign-in command when it cannot start a session. Run `search` only with the person's
OK, and pass `--yes` only then. Its questions are answered on the page's Questions view, by the person. The
live search has not been run end to end yet ([user guide](user-guide.md#the-live-search)).

## 10. Report back to the person

End with a short report that has:

- [ ] What `doctor` found, and any fix the person still has to run.
- [ ] Where spec-ledger is installed, and whether it is on `PATH`.
- [ ] The `spec-ledger.yaml` written: its `specs` and `source_roots`, and the spec files they match (one
      `not_checked` line of `spec-ledger check` per spec with no ledger yet, or the files you ran `read` on).
- [ ] For each spec: the proposed clause count, and which clauses you think a function can check.
- [ ] Your `bind` drafts, each with what the person must complete.
- [ ] The Set up page URL and the click list from step 6, if they have not done it yet.
- [ ] After their clicks: the `report` lines as printed, and the exit codes of `check` and `report`. If they
      have not clicked yet, say so, and that `check` and `report` will run once they have.
- [ ] The files to commit, the agent-instructions line and the CI line, as proposals.
- [ ] Anything you stopped at and why, in particular anything from section 1.
