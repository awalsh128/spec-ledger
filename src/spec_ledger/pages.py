"""The review page's three views, as HTML. Everything from a file is escaped; nothing is loaded from
outside the machine. No view shows which reading the repository code follows (Q-13)."""

from html import escape
from pathlib import Path

from spec_ledger.checks import binding_hash, failures_path, ledger_path
from spec_ledger.config import load_config
from spec_ledger.failures import FailuresError, load_failures
from spec_ledger.ledger import Binding, Ledger, LedgerError, load_ledger
from spec_ledger.proposals import proposed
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
        for failure in report.removed:
            fields = {"spec": self._spec_of(failure.clause), "clause": failure.clause}
            names = escape(", ".join(failure.failed))
            parts.append(f"<section>removed clause {escape(failure.clause)}: failed {names}")
            parts.append(self._form("/confirm/removed-clause", "Meant to go", fields) + "</section>")
        parts.extend(f"<p>record error: {escape(error)}</p>" for error in report.errors)
        return "".join(parts)

    def _spec_of(self, clause: str) -> str:
        for spec in load_config(self.root).specs:
            if any(e.clause == clause for e in load_failures(failures_path(self.root, spec))):
                return spec
        return ""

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
                parts.append(self._form("/confirm/binding", "Confirm the changed binding", fields))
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
        reading = read_spec((self.root / spec).read_text(encoding="utf-8"))
        matches = anchor_matches([(c.anchor.headings, c.anchor.hash) for c in ledger.clauses], reading)
        parts, changed = [], []
        for clause, (state, block) in zip(ledger.clauses, matches):
            parts.append(f"<section><p>{escape(clause.id)}: {escape(clause.text)}</p>")
            if state == ORPHANED:
                parts.append("<p>orphaned: its text is no longer in the spec</p>")
            if state == SOURCE_CHANGED:
                changed.append(clause.id)
                parts.append(f"<p>the spec now says: {escape(block.text)}</p>")
            if isinstance(clause.binding, Binding) and clause.binding.confirmed != binding_hash(clause.binding):
                b = clause.binding
                domain = escape(f"{b.call} inputs {b.inputs} outputs {b.outputs} errors {b.errors}")
                parts.append(f"<p>binding to confirm: {domain}</p>")
                parts.append(self._form("/confirm/binding", "Confirm binding", {"spec": spec, "clause": clause.id}))
            parts.append("</section>")
        if changed:
            ticks = "".join(
                f'<label><input type="checkbox" name="keep" value="{escape(d.id)}"> '
                f"{escape(d.id)} ({escape(d.clause)}) still holds</label><br>"
                for d in ledger.decisions
                if d.clause in changed and d.outcome in ("picked", "in_spec")
            )
            ids = "".join(
                f'<label><input type="checkbox" name="clause" value="{escape(c)}" checked> {escape(c)}</label> '
                for c in changed
            )
            parts.append(self._form("/confirm/text", "Confirm new text", {"spec": spec}, ids + "<br>" + ticks))
        return parts

    def _questions(self) -> str:
        report = self._report()
        ledgers = dict(self._specs())
        parts = ["<h1>Questions</h1>"]
        seen = set()
        for status in report.clauses:
            for number, question in enumerate(status.questions):
                key = (status.spec, written_text(question.inputs), written_text(list(question.readings)))
                if key in seen:
                    continue  # clauses sharing a function show one question once
                seen.add(key)
                parts.append(self._question(status.spec, status.clause, number, question))
        for spec, ledger in ledgers.items():
            for d in ledger.decisions if ledger else ():
                if d.outcome in ("either", "not_real"):
                    witness = escape(written_text(d.fields.get("witness")))
                    parts.append(f"<section>dismissed {escape(d.id)} ({escape(d.outcome)}) at {witness}")
                    parts.append(self._form("/decision/remove", "Ask again", {"spec": spec, "decision": d.id}))
                    parts.append("</section>")
        return "".join(parts)

    def _question(self, spec: str, clause: str, number: int, question) -> str:
        title = f"{spec} {clause}: {written_text(question.inputs)}"
        parts = [f"<section><h2>{escape(title)}</h2>"]
        for index, reading in enumerate(question.readings):
            support = question.counts[index] if index < len(question.counts) else "?"
            parts.append(f"<p>reading{index + 1}: {escape(written_text(reading))} ({support} candidates)</p>")
        if question.settled:
            return "".join(parts) + "<p>settled by the records</p></section>"
        fields = {"spec": spec, "clause": clause, "number": number}
        for index in range(len(question.readings)):
            pick = {**fields, "reading": index}
            parts.append(self._form("/answer", f"Pick reading{index + 1}", {**pick, "outcome": "picked"}))
            parts.append(
                self._form("/answer", f"The spec already says reading{index + 1}", {**pick, "outcome": "in_spec"})
            )
        outputs = {name for reading in question.readings for name in reading}
        inputs = "".join(
            f'<label>{escape(name)} <input name="third.{escape(name)}"></label> ' for name in sorted(outputs)
        )
        parts.append(self._form("/answer", "A third behavior", {**fields, "outcome": "picked"}, inputs))
        parts.append(self._form("/answer", "Either is fine", {**fields, "outcome": "either"}))
        parts.append(self._form("/answer", "Not a real question", {**fields, "outcome": "not_real"}))
        parts.append(f'<p><a href="/questions?token={self.token}">Skip</a></p></section>')
        return "".join(parts)
