"""The review page's three views, as HTML. Everything from a file is escaped; nothing is loaded from
outside the machine. No view shows which reading the repository code follows (Q-13)."""

from html import escape
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

from spec_ledger.review.answers import question_digest
from spec_ledger.judging.judge import binding_hash
from spec_ledger.config import ConfigError, load_config
from spec_ledger.events import PAGE, log_event
from spec_ledger.judging.failures import FailuresError, failures_path, load_failures
from spec_ledger.spec.ledger import (
    DISMISSING_OUTCOMES,
    EITHER,
    IN_SPEC,
    NOT_REAL,
    PICKED,
    Binding,
    Decision,
    Ledger,
    LedgerError,
    ledger_path,
    load_ledger,
)
from spec_ledger.review.bindings import draft_fields, suggest_functions
from spec_ledger.review.examples import SubmitOnce, example_form
from spec_ledger.review.proposals import proposed
from spec_ledger.setup import AGENT_LINE
from spec_ledger.start import CI_SNIPPET, PENDING, SKIPPABLE, files_to_commit, step_states
from spec_ledger.ambiguity.questions import decisions_at_stake
from spec_ledger.spec.reader import ORPHANED, SOURCE_CHANGED, ProposedClause, match_clauses, spec_unreadable
from spec_ledger.spec.records import binding_of, clause_by_id, sharing
from spec_ledger.judging.report import ClauseStatus, Report, report_project
from spec_ledger.runners.runner import Runner
from spec_ledger.spec.values import written_text

VIEWS = {"/setup": "Set up", "/": "Ledger", "/clauses": "Clauses", "/questions": "Questions"}
STYLE = "body{font:15px system-ui;max-width:60em;margin:1em auto}section{border-top:1px solid #999;padding:.5em 0}"


# Where each setup step is done: the view and what to press there.
SETUP_WHERE = {
    "clauses": ("/clauses", "Accept each proposed clause"),
    "bindings": ("/clauses", "Save a binding, then Confirm it"),
    "examples": ("/clauses", "Add an example"),
}

# Each configured spec with its ledger, None when it has none yet.
Specs = dict[str, Ledger | None]


class Gone(NamedTuple):
    """A recorded failure whose clause is removed or orphaned."""

    spec: str
    clause: str
    failed: str  # the names of the failed checks


class Page:
    """Render the views from the files as they are now; nothing is cached."""

    def __init__(self, root: Path, token: str, runner: Runner | None = None, once: SubmitOnce | None = None):
        self.root, self.token, self.runner = root, token, runner
        self.once = once or SubmitOnce()

    def render(self, path: str, message: str = "") -> str:
        """The HTML of the view at `path`, the ledger view for any other path, with `message` above it."""
        body = {"/clauses": self._clauses, "/questions": self._questions, "/setup": self._setup}.get(path, self._ledger)
        unreadable = "".join(f"<p><strong>{escape(error)}</strong></p>" for error in self._unreadable())
        links = " | ".join(f'<a href="{at}?token={self.token}">{name}</a>' for at, name in VIEWS.items())
        note = f"<p><strong>{escape(message)}</strong></p>" if message else ""
        return (
            f'<!doctype html><meta charset="utf-8"><title>spec-ledger</title><style>{STYLE}</style>'
            f"<nav>{links}</nav>{note}{unreadable}{body()}"
        )

    def _form(self, action: str, label: str, fields: dict, inner: str = "") -> str:
        hidden = "".join(
            f'<input type="hidden" name="{escape(name)}" value="{escape(str(value))}">'
            for name, value in {**fields, "token": self.token}.items()
        )
        return f'<form method="post" action="{action}">{hidden}{inner}<button>{escape(label)}</button></form>'

    def _unreadable(self) -> list[str]:
        """Each configured spec that cannot be read, so every view says so instead of failing."""
        problems = (spec_unreadable(self.root, spec) for spec in load_config(self.root).specs)
        return [problem for problem in problems if problem]

    def _readable(self, spec: str) -> bool:
        return spec_unreadable(self.root, spec) is None

    def _report(self) -> Report:
        return report_project(self.root, runner=self.runner)

    def _specs(self) -> Specs:
        found = {}
        for spec in load_config(self.root).specs:
            path = ledger_path(self.root, spec)
            try:
                found[spec] = load_ledger(path) if path.exists() else None
            except LedgerError:
                continue  # the Ledger view lists the error
        return found

    def _ledger(self) -> str:
        report = self._report()
        ledgers = self._specs()
        parts = ["<h1>Ledger</h1>"]
        for status in report.clauses:
            parts.append(self._clause_status(status, ledgers.get(status.spec)))
        gone = self._gone(ledgers)
        for spec, clause, names in gone:
            parts.append(f"<section>{escape(spec)}: removed or orphaned clause {escape(clause)}, ")
            parts.append(f"failed {escape(names)}")
            fields = {"spec": spec, "clause": clause}
            parts.append(self._form("/confirm/removed-clause", "Meant to go", fields) + "</section>")
        listed = {each.clause for each in gone}
        for failure in report.removed:
            if failure.clause not in listed:
                parts.append(f"<p>removed clause {escape(failure.clause)}: its spec is not configured, ")
                parts.append("or cannot be read (see above); fix that to confirm it</p>")
        parts.extend(f"<p>error: {escape(error)}</p>" for error in report.errors)
        return "".join(parts)

    def _clause_status(self, status: ClauseStatus, ledger: Ledger | None) -> str:
        parts = [f"<section><h2>{escape(status.spec)} {escape(status.clause)}</h2>"]
        parts.append(f"<p>{escape(status.line)} {escape(', '.join(status.flags))}</p>")
        for d in ledger.decisions if ledger else ():
            if d.clause == status.clause:
                stale = ", stale" if d.stale else ""
                parts.append(f"<p>decision {escape(d.id)}: {escape(d.outcome)}{stale}</p>")
        parts.append(self._confirmations(status.spec, status.clause, ledger))
        parts.append("</section>")
        return "".join(parts)

    def _gone(self, specs: Specs) -> list[Gone]:
        """Each failure whose clause is removed or orphaned."""
        found = []
        for spec, ledger in specs.items():
            try:
                entries = load_failures(failures_path(self.root, spec))
            except FailuresError:
                continue
            if not self._readable(spec):
                continue  # nothing can be called gone while the spec cannot be read
            live = set()
            if ledger:
                states = [state for state, _ in match_clauses(self.root, spec, ledger.clauses)]
                live = {c.id for c, state in zip(ledger.clauses, states) if state != ORPHANED}
            found += [Gone(spec, e.clause, ", ".join(e.failed)) for e in entries if e.clause not in live]
        return found

    def _confirmations(self, spec: str, clause: str, ledger: Ledger | None) -> str:
        if not self._readable(spec):
            return ""  # nothing can be confirmed against a spec that cannot be read (Q-208)
        try:
            entries = [e for e in load_failures(failures_path(self.root, spec)) if e.clause == clause]
        except FailuresError:
            return ""
        found = clause_by_id(ledger, clause) if ledger else None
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

    def _setup(self) -> str:
        """The steps from a bare project to a first check, each with where to do it. Status is read from the files."""
        report = self._report()
        checked = any(clause.headline != "unchecked" for clause in report.clauses)
        parts = ["<h1>Set up</h1><ol>"]
        for step in step_states(self.root, checked):
            view, press = SETUP_WHERE.get(step.name, ("", ""))
            where = f'in <a href="{view}?token={self.token}">{escape(press)}</a>' if view else ""
            where = "in the terminal, after you close this page: spec-ledger start" if step.name == "search" else where
            detail = f" ({escape(step.detail)})" if step.detail else ""
            parts.append(f"<li><strong>{escape(step.name)}</strong>: {escape(step.status)}{detail} {where}")
            if step.status == PENDING and step.name in SKIPPABLE:
                parts.append(self._form("/setup/skip", f"Skip {step.name}", {"step": step.name}))
            parts.append("</li>")
        parts.append("</ol>")
        parts.append(self._form("/setup/check", "Run the first check", {}))
        parts.append(self._finish())
        return "".join(parts)

    def _finish(self) -> str:
        files = "".join(f"<li>{escape(name)}</li>" for name in files_to_commit(self.root))
        return (
            "<h2>When you are done</h2>"
            f"<p>Add to your agent instructions: <code>{escape(AGENT_LINE)}</code></p>"
            "<p>No <code>.gitignore</code> entry is needed: <code>.spec-ledger/</code> ignores itself.</p>"
            f"<p>In CI: <code>{escape(CI_SNIPPET)}</code></p>"
            f"<p>Review and commit:</p><ul>{files}</ul>"
        )

    def _clauses(self) -> str:
        parts = ["<h1>Clauses</h1>"]
        for spec, ledger in self._specs().items():
            parts.append(f"<h2>{escape(spec)}</h2>")
            if not self._readable(spec):
                continue  # the error is shown above
            parts.extend(self._existing(spec, ledger) if ledger else [])
            blocks = proposed(self.root, spec)
            if len(blocks) > 1:
                every = "".join(f'<input type="hidden" name="hash" value="{block.hash}">' for block in blocks)
                parts.append(self._form("/discard-all", f"Discard all {len(blocks)} proposed", {"spec": spec}, every))
            for block in blocks:
                fields = {"spec": spec, "hash": block.hash}
                under = escape(" > ".join((*block.headings, *block.context)))
                text = f'<textarea name="text" rows="3" cols="80">{escape(block.text)}</textarea>'
                parts.append(f"<section><p>proposed, line {block.line} {under}</p>")
                parts.extend(_clarifications(block))
                parts.append(self._form("/accept", "Accept", fields, text))
                parts.append(self._form("/discard", "Discard", fields) + "</section>")
        return "".join(parts)

    def _binding_forms(self, spec: str, clause: str, text: str) -> str:
        """For a clause with no binding: one editable form per suggested function. Saving writes the binding
        unconfirmed; the Confirm binding button that follows is a separate step."""
        try:
            candidates = suggest_functions(self.root, text)
        except (OSError, ConfigError) as error:
            return f"<p>no suggestions: {escape(str(error))}</p>"
        if not candidates:
            return "<p>no function matches this clause; run <code>spec-ledger bind module:function</code></p>"
        parts = ["<p>bind this clause to a function:</p>"]
        for candidate in candidates:
            try:
                draft = draft_fields(self.root, candidate.call)
            except (ValueError, SyntaxError, OSError, KeyError):
                continue
            parts.append(f"<details><summary>{escape(candidate.call)} {escape(candidate.summary)}</summary>")
            parts.append(self._form("/binding/save", "Save binding (unconfirmed)", {"spec": spec, "clause": clause, "call": candidate.call}, _binding_inputs(draft)))
            parts.append("</details>")
        return "".join(parts)

    def _example_form(self, spec: str, clause: str) -> str:
        """Boxes for the inputs and for the output the person expects. They start empty and are filled by the
        person alone: the code runs only after the example is written."""
        try:
            form = example_form(self.root, spec, clause)
        except ValueError:
            return ""
        rows = ["<p>add an example: what goes in, then what you expect to come out</p>"]
        rows += [f"<p>{_field(f'given.{each.name}', f'{each.name} ({each.described})', each.value)}</p>" for each in form.inputs]
        rows += [f"<p>{_field(f'expect.{each.name}', f'expect {each.name} ({each.described})', each.value)}</p>" for each in form.outputs]
        if form.errors:
            rows.append(f"<p>or an error: {_field('expect.raises', 'raises (' + ', '.join(form.errors) + ')', '')}</p>")
        fields = {"spec": spec, "clause": clause, "nonce": self.once.issue()}
        return "<details><summary>Add an example</summary>" + self._form("/example/add", "Write the example, then run it", fields, "".join(rows)) + "</details>"

    def _existing(self, spec: str, ledger: Ledger) -> list[str]:
        matches = match_clauses(self.root, spec, ledger.clauses)
        parts, changed = [], {}
        for clause, (state, block) in zip(ledger.clauses, matches):
            parts.append(f"<section><p>{escape(clause.id)}: {escape(clause.text)}</p>")
            if state == ORPHANED:
                parts.append("<p>orphaned: its text is no longer in the spec</p>")
            if block is not None:
                parts.extend(_clarifications(block))
            if state == SOURCE_CHANGED:
                changed[clause.id] = block.hash
                was, now = " > ".join(clause.anchor.headings), " > ".join((*block.headings, *block.context))
                parts.append(f"<p>was under {escape(was)}; now under {escape(now)}</p>")
                parts.append(f"<p>the spec now says: {escape(block.text)}</p>")
            if isinstance(clause.binding, Binding) and clause.binding.confirmed != binding_hash(clause.binding):
                parts.append(f"<p>binding to confirm: {_described(clause.binding)}</p>")
                fields = {"spec": spec, "clause": clause.id, "seen": binding_hash(clause.binding)}
                parts.append(self._form("/confirm/binding", "Confirm binding", fields))
            if clause.binding is None:
                parts.append(self._binding_forms(spec, clause.id, clause.text))
            else:
                parts.append(self._example_form(spec, clause.id))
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
        ledgers = self._specs()
        parts = ["<h1>Questions</h1>"]
        seen: set = set()
        for status in report.clauses:
            parts += self._clause_questions(status, ledgers.get(status.spec), seen)
        for spec, ledger in ledgers.items():
            decisions = ledger.decisions if ledger else ()
            parts += [self._dismissed(spec, d) for d in decisions if d.outcome in DISMISSING_OUTCOMES]
        return "".join(parts)

    def _clause_questions(self, status: ClauseStatus, ledger: Ledger | None, seen: set) -> list[str]:
        """The clause's questions not already shown, noting them in `seen`."""
        parts = []
        for number, question in enumerate(status.questions):
            sharing = _sharing(ledger, status.clause) if ledger else []
            key = (status.spec, tuple(sharing), question_digest(question))
            if key in seen:
                continue  # clauses sharing a function show one question once
            seen.add(key)
            parts.append(self._question(status.spec, status.clause, number, question, sharing))
        return parts

    def _dismissed(self, spec: str, d: Decision) -> str:
        witness = escape(written_text(d.fields.get("witness")))
        stale = ", stale: no longer silences" if d.stale else ""
        form = self._form("/decision/remove", "Ask again", {"spec": spec, "decision": d.id})
        return f"<section>dismissed {escape(d.id)} ({escape(d.outcome)}{stale}) at {witness}{form}</section>"

    def _question(self, spec: str, clause: str, number: int, question, sharing: list[str]) -> str:
        title = f"{spec} {clause}: {written_text(question.inputs)}"
        parts = [f"<section><h2>{escape(title)}</h2>"]
        for index, reading in enumerate(question.readings):
            support = question.counts[index] if index < len(question.counts) else "?"
            parts.append(f"<p>reading{index + 1}: {escape(written_text(reading))} ({support} candidates)</p>")
        if question.settled:
            return "".join(parts) + "<p>settled by the records</p></section>"
        digest = question_digest(question)
        log_event(self.root, "question_shown", PAGE, spec=spec, clause=clause, question=digest)
        fields = {"spec": spec, "clause": clause, "number": number, "seen": digest}
        options = "".join(
            f'<option{" selected" if c == clause else ""}>{escape(c)}</option>' for c in sharing
        )
        choose = f'<label>for clause <select name="for">{options}</select></label> ' 
        for index in range(len(question.readings)):
            pick = {**fields, "reading": index}
            parts.append(
                self._form("/answer", f"Pick reading{index + 1}", {**pick, "outcome": PICKED}, choose)
            )
            parts.append(
                self._form(
                    "/answer", f"The spec already says reading{index + 1}", {**pick, "outcome": IN_SPEC}, choose
                )
            )
        outputs = {name for reading in question.readings for name in reading}
        inputs = "".join(
            f'<label>{escape(name)} <input name="third.{escape(name)}"></label> ' for name in sorted(outputs)
        )
        parts.append(self._form("/answer", "A third behavior", {**fields, "outcome": PICKED}, choose + inputs))
        parts.append(self._form("/answer", "Either is fine", {**fields, "outcome": EITHER}, choose))
        parts.append(self._form("/answer", "Not a real question", {**fields, "outcome": NOT_REAL}, choose))
        skip = urlencode({"token": self.token, "skip": digest, "spec": spec, "clause": clause})
        parts.append(f'<p><a href="/questions?{escape(skip)}">Skip</a></p></section>')
        return "".join(parts)


def _binding_inputs(draft: dict) -> str:
    """Editable fields for a drafted binding: each input's type and range, each output's name and type."""
    rows = []
    for name, each in draft.get("inputs", {}).items():
        rows.append(f"<p>input {escape(name)}: ")
        for attribute in ("type", "min", "max", "places", "values"):
            value = each.get(attribute, "")
            value = ", ".join(value) if isinstance(value, list) else value
            rows.append(_field(f"in.{name}.{attribute}", attribute, value))
        rows.append("</p>")
    for number, (name, each) in enumerate(draft.get("outputs", {}).items()):
        rows.append("<p>output ")
        rows.append(_field(f"out.{number}.name", "name", name))
        for attribute in ("type", "places"):
            rows.append(_field(f"out.{number}.{attribute}", attribute, each.get(attribute, "")))
        rows.append("</p>")
    rows.append(f"<p>{_field('errors', 'errors raised, comma separated', ', '.join(draft.get('errors', [])))}</p>")
    return "".join(rows)


def _field(name: str, label: str, value: object) -> str:
    return f'<label>{escape(label)} <input name="{escape(name)}" value="{escape(str(value))}" size="10"></label> '


def _described(binding: Binding) -> str:
    """The binding as lines a person can read, as HTML."""
    inputs = "; ".join(f"{name}: {each.described()}" for name, each in binding.inputs.items())
    outputs = "; ".join(f"{name}: {each.described()}" for name, each in binding.outputs.items())
    errors = ", ".join(binding.errors) or "none"
    lines = (binding.call, f"inputs: {inputs}", f"outputs: {outputs}", f"errors: {errors}")
    return "<br>".join(escape(line) for line in lines)


def _sharing(ledger: Ledger, clause_id: str) -> list[str]:
    clause = clause_by_id(ledger, clause_id)
    binding = binding_of(ledger, clause) if clause else None
    return [c.id for c in sharing(ledger, binding)] if binding else []


def _clarifications(block: ProposedClause) -> list[str]:
    """A line for each [NEEDS CLARIFICATION] marker the spec leaves in the block (Q-341); it changes no status."""
    return [f"<p>needs clarification: {escape(marker)}</p>" for marker in block.needs_clarification]
