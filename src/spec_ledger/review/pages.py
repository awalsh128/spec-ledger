"""The review page's views, as HTML. Everything from a file is escaped; nothing is loaded from
outside the machine. No view shows which reading the repository code follows (Q-13)."""

from html import escape
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

from spec_ledger.ambiguity.questions import decisions_at_stake
from spec_ledger.config import CONFIG_NAME, ConfigError, load_config, spec_files
from spec_ledger.detect import detect
from spec_ledger.doctor import Check, Probe, has_blocking_failure
from spec_ledger.events import PAGE, log_event
from spec_ledger.judging.failures import FailuresError, failures_path, load_failures
from spec_ledger.judging.judge import binding_hash
from spec_ledger.judging.report import ClauseStatus, Report, report_project
from spec_ledger.review.bindings import draft_fields, suggest_functions
from spec_ledger.review.examples import SubmitOnce, example_form
from spec_ledger.review.links import clause_anchor
from spec_ledger.review.proposals import proposed
from spec_ledger.runners.runner import Runner
from spec_ledger.setup import AGENT_LINE, check_choices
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
from spec_ledger.spec.reader import ORPHANED, SOURCE_CHANGED, ProposedClause, match_clauses, spec_unreadable
from spec_ledger.spec.values import written_text
from spec_ledger.start import CI_SNIPPET, PENDING, SKIPPABLE, files_to_commit, step_states

VIEWS = {"/setup": "Set up", "/": "Ledger", "/clauses": "Clauses", "/questions": "Questions"}
STYLE = (
    "body{font:15px system-ui;max-width:60em;margin:1em auto}"
    "section{border-top:1px solid #999;padding:.5em 0}"
    "section:target{outline:2px solid #2f6fdd;outline-offset:4px}"
)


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

    def __init__(
        self,
        root: Path,
        token: str,
        runner: Runner | None = None,
        once: SubmitOnce | None = None,
        probe: Probe | None = None,
        checks: list[Check] | None = None,
    ):
        """`probe` is what Check again asks; `checks` is the latest doctor result, None until one is run."""
        self.root, self.token, self.runner = root, token, runner
        self.once = once or SubmitOnce()
        self.probe, self.checks = probe, checks

    def render(self, path: str, message: str = "", fields: dict | None = None) -> str:
        """The HTML of the view at `path`, the ledger view for any other path, with `message` above it.
        `fields` are the request's query or form fields: the Set up view previews the configuration
        typed in them."""
        views = {
            "/clauses": self._clauses,
            "/questions": self._questions,
            "/setup": lambda: self._setup(fields or {}),
        }
        body = views.get(path, self._ledger)
        if path != "/setup" and not self._configured():
            body = self._no_config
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

    def _configured(self) -> bool:
        return (self.root / CONFIG_NAME).exists()

    def _unreadable(self) -> list[str]:
        """Each configured spec that cannot be read, so every view says so instead of failing; nothing before
        there is a configuration, and the configuration's own error when it cannot be loaded."""
        if not self._configured():
            return []
        try:
            specs = load_config(self.root).specs
        except ConfigError as error:
            return [str(error)]
        problems = (spec_unreadable(self.root, spec) for spec in specs)
        return [problem for problem in problems if problem]

    def _no_config(self) -> str:
        setup = f'<a href="/setup?token={self.token}">Set up</a>'
        return f"<p>No {CONFIG_NAME} yet: review the proposed configuration and write it on {setup}.</p>"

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
        anchor = clause_anchor(status.spec, status.clause)
        parts = [f'<section id="{anchor}"><h2>{escape(status.spec)} {escape(status.clause)}</h2>']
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
                live = {c.id for c, state in zip(ledger.clauses, states, strict=True) if state != ORPHANED}
            found += [Gone(spec, e.clause, ", ".join(e.failed)) for e in entries if e.clause not in live]
        return found

    def _confirmations(self, spec: str, clause: str, ledger: Ledger | None) -> str:
        if not self._readable(spec):
            return ""  # nothing can be confirmed against a spec that cannot be read (Q-208)
        try:
            entries = [e for e in load_failures(failures_path(self.root, spec)) if e.clause == clause]
        except FailuresError:
            return ""
        found = ledger.clause_by_id(clause) if ledger else None
        binding = ledger.binding_of(found) if ledger and found else None
        fields = {"spec": spec, "clause": clause}
        parts = []
        for entry in entries:
            for name in entry.deleted:
                parts.append(
                    self._form("/confirm/removed-check", f"{name} was meant to go", {**fields, "name": name})
                )
            if binding and binding_hash(binding) != entry.binding_hash:
                parts.append(
                    f"<p>the failure was recorded with another binding; now: {_described(binding)}</p>"
                )
                seen = {**fields, "seen": binding_hash(binding)}
                parts.append(self._form("/confirm/binding", "Confirm the changed binding", seen))
        return "".join(parts)

    def _setup(self, fields: dict) -> str:
        """The steps from a bare project to a first check, each with where to do it, then the doctor's
        result and the configuration. Status is read from the files."""
        parts = ["<h1>Set up</h1>", *self._blocking(), "<ol>"]
        for step in step_states(self.root, self._checked()):
            view, press = SETUP_WHERE.get(step.name, ("", ""))
            where = f'in <a href="{view}?token={self.token}">{escape(press)}</a>' if view else ""
            where = (
                "in the terminal, after you close this page: spec-ledger start"
                if step.name == "search"
                else where
            )
            detail = f" ({escape(step.detail)})" if step.detail else ""
            parts.append(f"<li><strong>{escape(step.name)}</strong>: {escape(step.status)}{detail} {where}")
            if step.status == PENDING and step.name in SKIPPABLE:
                parts.append(self._form("/setup/skip", f"Skip {step.name}", {"step": step.name}))
            parts.append("</li>")
        parts.append("</ol>")
        parts.append(self._doctor())
        parts.append(self._configuration(fields))
        parts.append(self._form("/setup/check", "Run the first check", {}))
        parts.append(self._finish())
        return "".join(parts)

    def _checked(self) -> bool:
        """Whether any clause has a result from a check; False until the configuration loads."""
        try:
            report = self._report()
        except ConfigError:
            return False
        return any(clause.headline != "unchecked" for clause in report.clauses)

    def _blocking(self) -> list[str]:
        """Each blocking doctor failure, for the top of Set up: the tool cannot work until it is fixed."""
        if not self.checks or not has_blocking_failure(self.checks):
            return []
        return [
            f"<p><strong>Blocking: {escape(c.name)}: {escape(c.detail)}. "
            f"Fix: <code>{escape(c.fix)}</code></strong></p>"
            for c in self.checks
            if c.blocking and c.status == "failed"
        ]

    def _doctor(self) -> str:
        """Each doctor check with its status and fix, and Check again. Showing the view never runs it."""
        parts = ["<h2>Doctor</h2>"]
        if self.checks is None:
            parts.append("<p>Not run on this page yet.</p>")
        else:
            parts.append("<ul>")
            for check in self.checks:
                fix = f"<br>fix: <code>{escape(check.fix)}</code>" if check.fix else ""
                parts.append(
                    f"<li><strong>{escape(check.name)}</strong>: {check.status}, "
                    f"{escape(check.detail)}{fix}</li>"
                )
            parts.append("</ul>")
        parts.append(self._form("/setup/doctor", "Check again", {}))
        return "".join(parts)

    def _configuration(self, fields: dict) -> str:
        """The configuration file read-only when it exists. Otherwise the proposal (detected, or as typed in
        `fields`), the files each pattern matches and a form to preview or write it."""
        parts = [f"<h2>Configuration: {CONFIG_NAME}</h2>"]
        path = self.root / CONFIG_NAME
        if path.exists():
            parts.append(f"<pre>{escape(path.read_text(encoding='utf-8'))}</pre>")
            try:
                matched = load_config(self.root).specs
            except ConfigError as error:
                return "".join(parts) + f"<p>{escape(str(error))}</p>"
            listed = "".join(f"<li>{escape(spec)}</li>" for spec in matched)
            return "".join(parts) + f"<p>It reads these specs:</p><ul>{listed}</ul>"

        typed = "specs" in fields or "source_roots" in fields
        if typed:
            specs, roots, notes = form_lines(fields, "specs"), form_lines(fields, "source_roots"), ()
        else:
            proposal = detect(self.root)
            specs, roots, notes = list(proposal.specs), list(proposal.source_roots), proposal.notes
        parts.append(
            f"<p>Not written yet. {'Your choices' if typed else 'Detected, as init --detect proposes'}:</p>"
        )
        parts.extend(f"<p>{escape(note)}</p>" for note in notes)
        parts.append("<ul>")
        parts.extend(_pattern_matches(self.root, pattern) for pattern in specs)
        parts.append("</ul>")
        try:
            check_choices(self.root, specs, roots)
        except (ValueError, ConfigError) as error:
            parts.append(f"<p>Write would refuse this: {escape(str(error))}</p>")
        parts.append(self._config_form(specs, roots))
        return "".join(parts)

    def _config_form(self, specs: list[str], roots: list[str]) -> str:
        """One form, two buttons: Preview shows the matches again (GET, writes nothing); Write posts it."""
        specs_box = f'<textarea name="specs" rows="4" cols="60">{escape(chr(10).join(specs))}</textarea>'
        roots_box = (
            f'<textarea name="source_roots" rows="2" cols="60">{escape(chr(10).join(roots))}</textarea>'
        )
        return (
            '<form method="post" action="/setup/config">'
            f'<input type="hidden" name="token" value="{escape(self.token)}">'
            f"<p>Spec files or patterns, one per line:<br>{specs_box}</p>"
            f"<p>Source roots, one per line:<br>{roots_box}</p>"
            '<button formmethod="get" formaction="/setup">Preview matches</button> '
            f"<button>Write {CONFIG_NAME}</button></form>"
        )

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
                parts.append(
                    self._form("/discard-all", f"Discard all {len(blocks)} proposed", {"spec": spec}, every)
                )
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
            parts.append(
                self._form(
                    "/binding/save",
                    "Save binding (unconfirmed)",
                    {"spec": spec, "clause": clause, "call": candidate.call},
                    _binding_inputs(draft),
                )
            )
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
        rows += [
            f"<p>{_field(f'given.{each.name}', f'{each.name} ({each.described})', each.value)}</p>"
            for each in form.inputs
        ]
        rows += [
            f"<p>{_field(f'expect.{each.name}', f'expect {each.name} ({each.described})', each.value)}</p>"
            for each in form.outputs
        ]
        if form.errors:
            rows.append(
                "<p>or an error: "
                f"{_field('expect.raises', 'raises (' + ', '.join(form.errors) + ')', '')}</p>"
            )
        fields = {"spec": spec, "clause": clause, "nonce": self.once.issue()}
        return (
            "<details><summary>Add an example</summary>"
            + self._form("/example/add", "Write the example, then run it", fields, "".join(rows))
            + "</details>"
        )

    def _existing(self, spec: str, ledger: Ledger) -> list[str]:
        matches = match_clauses(self.root, spec, ledger.clauses)
        parts, changed = [], {}
        for clause, (state, block) in zip(ledger.clauses, matches, strict=True):
            parts.append(f"<section><p>{escape(clause.id)}: {escape(clause.text)}</p>")
            if state == ORPHANED:
                parts.append("<p>orphaned: its text is no longer in the spec</p>")
            if block is not None:
                parts.extend(_clarifications(block))
            if state == SOURCE_CHANGED:
                assert block is not None  # a source-changed clause was matched to a block
                changed[clause.id] = block.hash
                was, now = " > ".join(clause.anchor.headings), " > ".join((*block.headings, *block.context))
                parts.append(f"<p>was under {escape(was)}; now under {escape(now)}</p>")
                parts.append(f"<p>the spec now says: {escape(block.text)}</p>")
            if isinstance(clause.binding, Binding) and clause.binding.confirmed != binding_hash(
                clause.binding
            ):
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
                f'<label><input type="checkbox" name="clause" value="{escape(c)}" checked>'
                f" {escape(c)}</label> "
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
            key = (status.spec, tuple(sharing), question.digest())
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
        digest = question.digest()
        log_event(self.root, "question_shown", PAGE, spec=spec, clause=clause, question=digest)
        fields = {"spec": spec, "clause": clause, "number": number, "seen": digest}
        options = "".join(
            f"<option{' selected' if c == clause else ''}>{escape(c)}</option>" for c in sharing
        )
        choose = f'<label>for clause <select name="for">{options}</select></label> '
        for index in range(len(question.readings)):
            pick = {**fields, "reading": index}
            parts.append(
                self._form("/answer", f"Pick reading{index + 1}", {**pick, "outcome": PICKED}, choose)
            )
            parts.append(
                self._form(
                    "/answer",
                    f"The spec already says reading{index + 1}",
                    {**pick, "outcome": IN_SPEC},
                    choose,
                )
            )
        outputs = {name for reading in question.readings for name in reading}
        inputs = "".join(
            f'<label>{escape(name)} <input name="third.{escape(name)}"></label> ' for name in sorted(outputs)
        )
        parts.append(
            self._form("/answer", "A third behavior", {**fields, "outcome": PICKED}, choose + inputs)
        )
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
    rows.append(
        f"<p>{_field('errors', 'errors raised, comma separated', ', '.join(draft.get('errors', [])))}</p>"
    )
    return "".join(rows)


def form_lines(fields: dict, name: str) -> list[str]:
    """A textarea's non-blank lines, trimmed."""
    text = fields.get(name, [""])[0]
    return [line.strip() for line in text.splitlines() if line.strip()]


def _pattern_matches(root: Path, pattern: str) -> str:
    """One spec pattern and the files it matches, or why the loader would refuse it."""
    try:
        files = spec_files(root, pattern)
    except ConfigError as error:
        return f"<li>{escape(pattern)}: {escape(str(error))}</li>"
    listed = "".join(f"<li>{escape(name)}</li>" for name in files)
    return f"<li>{escape(pattern)} matches:<ul>{listed}</ul></li>"


def _field(name: str, label: str, value: object) -> str:
    return (
        f'<label>{escape(label)} <input name="{escape(name)}" '
        f'value="{escape(str(value))}" size="10"></label> '
    )


def _described(binding: Binding) -> str:
    """The binding as lines a person can read, as HTML."""
    inputs = "; ".join(f"{name}: {each.described()}" for name, each in binding.inputs.items())
    outputs = "; ".join(f"{name}: {each.described()}" for name, each in binding.outputs.items())
    errors = ", ".join(binding.errors) or "none"
    lines = (binding.call, f"inputs: {inputs}", f"outputs: {outputs}", f"errors: {errors}")
    return "<br>".join(escape(line) for line in lines)


def _sharing(ledger: Ledger, clause_id: str) -> list[str]:
    clause = ledger.clause_by_id(clause_id)
    binding = ledger.binding_of(clause) if clause else None
    return [c.id for c in ledger.sharing(binding)] if binding else []


def _clarifications(block: ProposedClause) -> list[str]:
    """A line for each [NEEDS CLARIFICATION] marker the spec leaves in the block (Q-341);
    it changes no status."""
    return [f"<p>needs clarification: {escape(marker)}</p>" for marker in block.needs_clarification]
