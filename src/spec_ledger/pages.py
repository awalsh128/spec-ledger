"""The review page's three views, as HTML. Everything from a file is escaped; nothing is loaded from
outside the machine. No view shows which reading the repository code follows (Q-13)."""

from html import escape
from pathlib import Path

from spec_ledger.answers import question_digest
from spec_ledger.checks import binding_hash, failures_path, ledger_path
from spec_ledger.config import load_config
from spec_ledger.failures import FailuresError, load_failures
from spec_ledger.ledger import Binding, Ledger, LedgerError, load_ledger
from spec_ledger.proposals import proposed
from spec_ledger.questions import decisions_at_stake
from spec_ledger.reader import ORPHANED, SOURCE_CHANGED, anchor_matches, read_spec
from spec_ledger.records import binding_of
from spec_ledger.report import Report, report_project
from spec_ledger.runner import Runner
from spec_ledger.values import written_text

VIEWS = {"/": "Ledger", "/clauses": "Clauses", "/questions": "Questions"}
STYLE = "body{font:15px system-ui;max-width:60em;margin:1em auto}section{border-top:1px solid #999;padding:.5em 0}"


class Page:
    def __init__(self, root: Path, token: str, runner: Runner | None = None):
        self.root, self.token, self.runner = root, token, runner

    def render(self, path: str, message: str = "") -> str:
        body = {"/clauses": self._clauses, "/questions": self._questions}.get(path, self._ledger)
        links = " | ".join(f'<a href="{at}?token={self.token}">{name}</a>' for at, name in VIEWS.items())
        note = f"<p><strong>{escape(message)}</strong></p>" if message else ""
        return (
            f'<!doctype html><meta charset="utf-8"><title>spec-ledger</title><style>{STYLE}</style>'
            f"<nav>{links}</nav>{note}{body()}"
        )

    def _form(self, action: str, label: str, fields: dict, inner: str = "") -> str:
        hidden = "".join(
            f'<input type="hidden" name="{escape(name)}" value="{escape(str(value))}">'
            for name, value in {**fields, "token": self.token}.items()
        )
        return f'<form method="post" action="{action}">{hidden}{inner}<button>{escape(label)}</button></form>'

    def _report(self) -> Report:
        return report_project(self.root, runner=self.runner)

    def _specs(self) -> list[tuple[str, Ledger | None]]:
        found = []
        for spec in load_config(self.root).specs:
            path = ledger_path(self.root, spec)
            try:
                found.append((spec, load_ledger(path) if path.exists() else None))
            except LedgerError:
                continue  # the Ledger view lists the error
        return found

    def _ledger(self) -> str:
        report = self._report()
        ledgers = dict(self._specs())
        parts = ["<h1>Ledger</h1>"]
        for status in report.clauses:
            ledger = ledgers.get(status.spec)
            parts.append(f"<section><h2>{escape(status.spec)} {escape(status.clause)}</h2>")
            parts.append(f"<p>{escape(status.line)} {escape(', '.join(status.flags))}</p>")
            for d in ledger.decisions if ledger else ():
                if d.clause == status.clause:
                    stale = ", stale" if "stale" in d.fields else ""
                    parts.append(f"<p>decision {escape(d.id)}: {escape(d.outcome)}{stale}</p>")
            parts.append(self._confirmations(status.spec, status.clause))
            parts.append("</section>")
        gone = self._gone()
        for spec, clause, names in gone:
            parts.append(f"<section>{escape(spec)}: removed or orphaned clause {escape(clause)}, ")
            parts.append(f"failed {escape(names)}")
            fields = {"spec": spec, "clause": clause}
            parts.append(self._form("/confirm/removed-clause", "Meant to go", fields) + "</section>")
        listed = {clause for _, clause, _ in gone}
        for failure in report.removed:
            if failure.clause not in listed:
                parts.append(f"<p>removed clause {escape(failure.clause)} in a spec no longer configured; ")
                parts.append("add the spec back to confirm it</p>")
        parts.extend(f"<p>record error: {escape(error)}</p>" for error in report.errors)
        return "".join(parts)

    def _gone(self) -> list[tuple[str, str, str]]:
        """(spec, clause, failed checks) for each failure whose clause is removed or orphaned."""
        found = []
        for spec, ledger in self._specs():
            try:
                entries = load_failures(failures_path(self.root, spec))
            except FailuresError:
                continue
            live = set()
            if ledger:
                states = [state for state, _ in self._matches(spec, ledger)]
                live = {c.id for c, state in zip(ledger.clauses, states) if state != ORPHANED}
            found += [(spec, e.clause, ", ".join(e.failed)) for e in entries if e.clause not in live]
        return found

    def _matches(self, spec: str, ledger: Ledger) -> list:
        reading = read_spec((self.root / spec).read_text(encoding="utf-8"))
        return anchor_matches([(c.anchor.headings, c.anchor.hash) for c in ledger.clauses], reading)

    def _confirmations(self, spec: str, clause: str) -> str:
        try:
            entries = [e for e in load_failures(failures_path(self.root, spec)) if e.clause == clause]
        except FailuresError:
            return ""
        ledger = dict(self._specs()).get(spec)
        found = next((c for c in ledger.clauses if c.id == clause), None) if ledger else None
        binding = binding_of(ledger, found) if found else None
        fields = {"spec": spec, "clause": clause}
        parts = []
        for entry in entries:
            for name in entry.deleted:
                parts.append(
                    self._form("/confirm/removed-check", f"{name} was meant to go", {**fields, "name": name})
                )
            if binding and binding_hash(binding) != entry.binding_hash:
                parts.append(f"<p>the failure was recorded with another binding; now: {_described(binding)}</p>")
                seen = {**fields, "seen": binding_hash(binding)}
                parts.append(self._form("/confirm/binding", "Confirm the changed binding", seen))
        return "".join(parts)

    def _clauses(self) -> str:
        parts = ["<h1>Clauses</h1>"]
        for spec, ledger in self._specs():
            parts.append(f"<h2>{escape(spec)}</h2>")
            parts.extend(self._existing(spec, ledger) if ledger else [])
            for block in proposed(self.root, spec):
                fields = {"spec": spec, "hash": block.hash}
                under = escape(" > ".join((*block.headings, *block.context)))
                text = f'<textarea name="text" rows="3" cols="80">{escape(block.text)}</textarea>'
                parts.append(f"<section><p>proposed, line {block.line} {under}</p>")
                parts.append(self._form("/accept", "Accept", fields, text))
                parts.append(self._form("/discard", "Discard", fields) + "</section>")
        return "".join(parts)

    def _existing(self, spec: str, ledger: Ledger) -> list[str]:
        matches = self._matches(spec, ledger)
        parts, changed = [], {}
        for clause, (state, block) in zip(ledger.clauses, matches):
            parts.append(f"<section><p>{escape(clause.id)}: {escape(clause.text)}</p>")
            if state == ORPHANED:
                parts.append("<p>orphaned: its text is no longer in the spec</p>")
            if state == SOURCE_CHANGED:
                changed[clause.id] = block.hash
                was, now = " > ".join(clause.anchor.headings), " > ".join((*block.headings, *block.context))
                parts.append(f"<p>was under {escape(was)}; now under {escape(now)}</p>")
                parts.append(f"<p>the spec now says: {escape(block.text)}</p>")
            if isinstance(clause.binding, Binding) and clause.binding.confirmed != binding_hash(clause.binding):
                parts.append(f"<p>binding to confirm: {_described(clause.binding)}</p>")
                fields = {"spec": spec, "clause": clause.id, "seen": binding_hash(clause.binding)}
                parts.append(self._form("/confirm/binding", "Confirm binding", fields))
            parts.append("</section>")
        if changed:
            ticks = "".join(
                f'<label><input type="checkbox" name="keep" value="{escape(d.id)}"> '
                f"{escape(d.id)} ({escape(d.clause)}, {escape(d.outcome)}) still holds</label><br>"
                for d in decisions_at_stake(ledger, changed)
            )
            ids = "".join(
                f'<label><input type="checkbox" name="clause" value="{escape(c)}" checked> {escape(c)}</label> '
                for c in changed
            )
            fields = {"spec": spec, **{f"seen.{c}": digest for c, digest in changed.items()}}
            parts.append(self._form("/confirm/text", "Confirm new text", fields, ids + "<br>" + ticks))
        return parts

    def _questions(self) -> str:
        report = self._report()
        ledgers = dict(self._specs())
        parts = ["<h1>Questions</h1>"]
        seen = set()
        for status in report.clauses:
            for number, question in enumerate(status.questions):
                ledger = ledgers.get(status.spec)
                sharing = _sharing(ledger, status.clause) if ledger else []
                key = (status.spec, tuple(sharing), question_digest(question))
                if key in seen:
                    continue  # clauses sharing a function show one question once
                seen.add(key)
                parts.append(self._question(status.spec, status.clause, number, question, sharing))
        for spec, ledger in ledgers.items():
            for d in ledger.decisions if ledger else ():
                if d.outcome in ("either", "not_real"):
                    witness = escape(written_text(d.fields.get("witness")))
                    stale = ", stale: no longer silences" if "stale" in d.fields else ""
                    parts.append(f"<section>dismissed {escape(d.id)} ({escape(d.outcome)}{stale}) at {witness}")
                    parts.append(self._form("/decision/remove", "Ask again", {"spec": spec, "decision": d.id}))
                    parts.append("</section>")
        return "".join(parts)

    def _question(self, spec: str, clause: str, number: int, question, sharing: list[str]) -> str:
        title = f"{spec} {clause}: {written_text(question.inputs)}"
        parts = [f"<section><h2>{escape(title)}</h2>"]
        for index, reading in enumerate(question.readings):
            support = question.counts[index] if index < len(question.counts) else "?"
            parts.append(f"<p>reading{index + 1}: {escape(written_text(reading))} ({support} candidates)</p>")
        if question.settled:
            return "".join(parts) + "<p>settled by the records</p></section>"
        fields = {"spec": spec, "clause": clause, "number": number, "seen": question_digest(question)}
        options = "".join(
            f'<option{" selected" if c == clause else ""}>{escape(c)}</option>' for c in sharing
        )
        choose = f'<label>for clause <select name="for">{options}</select></label> ' 
        for index in range(len(question.readings)):
            pick = {**fields, "reading": index}
            parts.append(
                self._form("/answer", f"Pick reading{index + 1}", {**pick, "outcome": "picked"}, choose)
            )
            parts.append(
                self._form(
                    "/answer", f"The spec already says reading{index + 1}", {**pick, "outcome": "in_spec"}, choose
                )
            )
        outputs = {name for reading in question.readings for name in reading}
        inputs = "".join(
            f'<label>{escape(name)} <input name="third.{escape(name)}"></label> ' for name in sorted(outputs)
        )
        parts.append(self._form("/answer", "A third behavior", {**fields, "outcome": "picked"}, choose + inputs))
        parts.append(self._form("/answer", "Either is fine", {**fields, "outcome": "either"}, choose))
        parts.append(self._form("/answer", "Not a real question", {**fields, "outcome": "not_real"}, choose))
        parts.append(f'<p><a href="/questions?token={self.token}">Skip</a></p></section>')
        return "".join(parts)


def _described(binding: Binding) -> str:
    return escape(f"{binding.call} inputs {binding.inputs} outputs {binding.outputs} errors {binding.errors}")


def _sharing(ledger: Ledger, clause_id: str) -> list[str]:
    clause = next((c for c in ledger.clauses if c.id == clause_id), None)
    binding = binding_of(ledger, clause) if clause else None
    return [c.id for c in ledger.clauses if binding and binding_of(ledger, c) == binding]
