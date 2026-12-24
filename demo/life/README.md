# Demo: the life of a clause

The [walkthrough](../README.md) ends when a clause passes. This one starts there, on the same project, and shows what happens next: the ways to answer a question, a wrong example, a code change that breaks a rule, a spec change that makes an answer stale, and a sentence that comes and goes.

CI runs every command below and compares what it prints. Run everything from the repository root.

## 🧰 Needs

Python 3.12+, uv (`uv sync` once), git and Perl (to edit files from the command line). **Docker running**. The first check also needs the network, to build an image.

## 🧪 Walkthrough

Run all of it with `uv run python demo/run.py life`, or step by step as below. The first step copies the project to a new temporary folder and commits it there. To start again, take a new copy.

```sh
D=$(uv run python demo/run.py life --new)
```

In the printed output, `...` stands for text left out. Where a step is a button, the command presses it for you. To press it yourself, start the page with `uv run spec-ledger review "$D"`.

### Set up without questions

`start --yes --json` is the setup for agents and CI: it checks the machine, writes the configuration if there is none, and runs the first check. It accepts and confirms nothing for you, so the clause is not checked yet:

```sh
uv run spec-ledger start --yes --json "$D"
```
```
c1 did not start: the binding is not confirmed as written
{"ok": true, "steps": [{"name": "doctor", "status": "done"}, {"name": "config", "status": "done"}, {"name": "check", "status": "done"}], "results": {"not_checked": 1}}
```

`start` without those options opens a **Set up** page with the same steps. Its **Check again** button checks the machine again:

```sh
uv run python demo/press.py "$D" "Check again"
```
```
Check again: Checked this machine again: all ok.
```

Confirm the binding:

```sh
uv run python demo/press.py "$D" "Confirm binding"
```

### Choose the agent that searches

`search` samples with Claude Code unless you name another agent. It says when nobody has tried that agent with a real account, and asks before it starts anything. Here the answer is no, so nothing runs:

```sh
echo n | uv run spec-ledger search --agent codex --model any "$D" || echo "exit $?"
```
```
Codex CLI is not yet tried with a real account.
A search runs up to 8 sessions of Codex CLI, which may count against your usage.
Start them? [y/N] exit 1
```

The rest of this demo uses scripted candidates. No session starts, and nothing is sent:

```sh
uv run python demo/fake_search.py "$D"
```
```
...
    1 open question(s), showing 1:
      total=100: fee=0 (2); fee=5 (2)  [1 of 200 probes]
```

### Answer a question, and take the answer back

The walkthrough picked a reading. There are other answers. **Either is fine** closes the question without an example, so nothing checks that input:

```sh
uv run python demo/press.py "$D" "Either is fine"
uv run spec-ledger report "$D"
```
```
Either is fine: Written. Review the change and commit it.
shipping.md c1: unchecked: not checked; ...
```

**Ask again** takes that back, and the question is open once more. **Not a real question** works the same way:

```sh
uv run python demo/press.py "$D" "Ask again"
uv run spec-ledger report "$D"
uv run python demo/press.py "$D" "Not a real question"
uv run python demo/press.py "$D" "Ask again"
```
```
Ask again: Written. Review the change and commit it.
shipping.md c1: ambiguous: 1 open question(s); ...
Not a real question: Written. Review the change and commit it.
Ask again: Written. Review the change and commit it.
```

This spec says "100 or more", so the honest answer is **The spec already says reading1** (`fee=0`). It writes an example and a decision. You have answered but no check has run, so the clause reads `human-confirmed`:

```sh
uv run python demo/press.py "$D" "The spec already says reading1"
uv run spec-ledger report "$D"
```
```
The spec already says reading1: Written. Review the change and commit it.
shipping.md c1: human-confirmed: not checked; ...
```

Check it, and commit the records. `--strict` also fails when a clause or an output was not checked:

```sh
uv run spec-ledger check --strict "$D"
uv run spec-ledger report "$D"
git -C "$D" add --all && git -C "$D" commit --quiet --message "Answer the question"
```
```
Results of this run. For the trust status of each clause, run report.
shipping.md c1: pass  2 of 2 examples
shipping.md c1: example-verified: 2 of 2 examples at ...; sources: 1 human, 1 from an answer; ... [records not committed]
```

### Add a wrong example, and remove it

An example added on the page is written first and run second, so your code cannot suggest the answer. This one is wrong: an order of 1000 ships free.

```sh
uv run python demo/press.py "$D" "Write the example, then run it" given.total=1000 expect.fee=5
uv run spec-ledger check "$D" || echo "exit $?"
cat "$D/shipping.failures.yaml"
```
```
Write the example, then run it: Example e3 written as typed; running it once: fail. ...
Results of this run. For the trust status of each clause, run report.
shipping.md c1: fail  e3: fee is 0, expected 5
A failure or error is outstanding: see report.
exit 1
version: 1
failures:
- clause: c1
  kind: examples
  result: fail
  failed:
  - e3
  ...
```

The page cannot change an example, so delete it from the ledger. The other examples pass, but the clause still reads `failing`: deleting a failing check does not clear it.

```sh
perl -0pi -e 's/  - id: e3\n.*?source: human\n//s' "$D/shipping.ledger.yaml"
uv run spec-ledger check "$D" || echo "exit $?"
uv run spec-ledger report "$D" || echo "exit $?"
```
```
Results of this run. For the trust status of each clause, run report.
shipping.md c1: pass  2 of 2 examples
A failure or error is outstanding: see report.
exit 1
shipping.md c1: failing: recorded fail (e3) at ...; deleted, awaiting your confirmation: e3; ...
exit 1
```

Say on the **Ledger** view that you meant it. Then add the right example:

```sh
uv run python demo/press.py "$D" "e3 was meant to go"
uv run spec-ledger report "$D"
uv run python demo/press.py "$D" "Write the example, then run it" given.total=1000 expect.fee=0
git -C "$D" add --all && git -C "$D" commit --quiet --message "Add an example"
```
```
e3 was meant to go: Written. Review the change and commit it.
shipping.md c1: example-verified: 2 of 2 examples at ...
Write the example, then run it: Example e3 written as typed; running it once: pass. ...
```

### Break the code, and fix it

Change `>=` to `>`. The old pass was for other code, so the clause is `unchecked` until the next check, which fails:

```sh
perl -pi -e 's/>= 100/> 100/' "$D/src/shipping.py"
uv run spec-ledger report "$D"
uv run spec-ledger check "$D" || echo "exit $?"
```
```
shipping.md c1: unchecked: out of date, changed: code; was pass at ...
Results of this run. For the trust status of each clause, run report.
shipping.md c1: fail  e2: fee is 5, expected 0
A failure or error is outstanding: see report.
exit 1
```

Put the code back. The failure stays until a check passes, so a quiet edit cannot hide it:

```sh
perl -pi -e 's/> 100/>= 100/' "$D/src/shipping.py"
uv run spec-ledger report "$D" || echo "exit $?"
uv run spec-ledger check "$D"
cat "$D/shipping.failures.yaml"
```
```
shipping.md c1: failing: recorded fail (e2) at ...
exit 1
Results of this run. For the trust status of each clause, run report.
shipping.md c1: pass  3 of 3 examples
version: 1
failures: []
```

`report --fresh` runs the checks again instead of trusting stored results, and `--json` prints the report for a program. The [GitHub Action](../../docs/user-guide.md#-using-it-in-ci) uses both:

```sh
uv run spec-ledger report --fresh --json "$D"
```
```
{"code_hash": "...", "counts": {"example_verified": 1}, "clauses": [{"spec": "shipping.md", "clause": "c1", "line": 1, "status": "example_verified", ...
```

### Change the spec, and let the answer go stale

The shop decides that an order of exactly 100 pays 2. The clause no longer matches the spec, so nothing it passed counts:

```sh
perl -pi -e 's/^Orders.*/Orders of more than 100 ship free, and an order of exactly 100 pays 2./' "$D/shipping.md"
uv run spec-ledger report "$D"
```
```
shipping.md c1: source changed: not checked; ...
```

**Confirm new text** accepts the new sentence. The page asks whether each earlier answer still holds. This one does not, so its box stays empty: the answer is marked stale, its example stops counting, and the question is open again.

```sh
uv run python demo/press.py "$D" "Confirm new text"
grep stale "$D/shipping.ledger.yaml"
uv run spec-ledger check "$D"
uv run spec-ledger report "$D"
```
```
Confirm new text: Written. Review the change and commit it.
    stale: 'true'
Results of this run. For the trust status of each clause, run report.
shipping.md c1: pass  2 of 2 examples
shipping.md c1: ambiguous: 1 open question(s); beneath it, example-verified: 2 of 2 examples at ...
```

The records changed, so search again before you answer. Neither reading gives 2, so the answer is **A third behavior**. The code does not do that yet, and the check says so:

```sh
uv run python demo/fake_search.py "$D"
uv run python demo/press.py "$D" "A third behavior" third.fee=2
uv run spec-ledger check "$D" || echo "exit $?"
```
```
...
      total=100: fee=0 (2); fee=5 (2)  [1 of 200 probes]
A third behavior: Written. Review the change and commit it.
Results of this run. For the trust status of each clause, run report.
shipping.md c1: fail  ...: fee is 0, expected 2
A failure or error is outstanding: see report.
exit 1
```

Now the code follows the spec:

```sh
perl -pi -e 's/return .*/return 2 if total == 100 else (0 if total > 100 else 5)/' "$D/src/shipping.py"
uv run spec-ledger check "$D"
git -C "$D" add --all && git -C "$D" commit --quiet --message "Charge 2 at exactly 100"
uv run spec-ledger report "$D"
```
```
Results of this run. For the trust status of each clause, run report.
shipping.md c1: pass  3 of 3 examples
shipping.md c1: example-verified: 3 of 3 examples at ...; sources: 2 human, 1 from an answer; ...
```

### Add a sentence, and drop it

Two new sentences are two proposed clauses. Accept the rule and discard the note:

```sh
printf '\nEvery other order pays 5.\n\nThe shop team keeps this page.\n' >> "$D/shipping.md"
uv run python demo/press.py "$D" Accept --near "Every other order"
uv run python demo/press.py "$D" Discard --near "The shop team"
```
```
Accept: Written. Review the change and commit it.
Discard: Written. Review the change and commit it.
```

`c2` has no binding, so nothing checks it. `report` says so, and `check --strict` fails:

```sh
uv run spec-ledger report "$D"
uv run spec-ledger check --strict "$D" || echo "exit $?"
```
```
shipping.md c1: example-verified: ...
shipping.md c2: unchecked: not checked: no binding; ...
c2 did not start: no binding
Results of this run. For the trust status of each clause, run report.
shipping.md c1: pass  3 of 3 examples
shipping.md c2: not checked  no binding
exit 1
```

Take both sentences out of the spec again. The record of `c2` stays, but its text is gone, so it reads `orphaned`, which never counts as verified:

```sh
git -C "$D" checkout --quiet -- shipping.md
uv run spec-ledger report "$D"
```
```
shipping.md c1: example-verified: ...
shipping.md c2: orphaned: ...
```
