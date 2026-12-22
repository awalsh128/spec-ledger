"""What the editor shows for a report: diagnostics, a status line above each clause, and hovers.

Every status shown names its evidence tier and the code hash it was checked against, as the report line
does; nothing here decides a status.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from lsprotocol import types

from spec_ledger.judging.failures import failures_path
from spec_ledger.judging.report import ClauseStatus, Report
from spec_ledger.spec.ledger import ledger_path
from spec_ledger.spec.reader import MATCHED, ClauseEdit

OPEN_REVIEW = "spec-ledger.openReview"
STATUSES = "specLedger/statuses"  # notification: a spec's clause statuses, for gutter icons
SOURCE = "spec-ledger"
SEVERITIES = {
    "failing": types.DiagnosticSeverity.Error,
    "source_changed": types.DiagnosticSeverity.Warning,
    "orphaned": types.DiagnosticSeverity.Warning,
    "ambiguous": types.DiagnosticSeverity.Information,
}
SHORT_HASH = 12
SEARCH_PART = "; search:"  # where a report status line moves on from the evidence to the search
# The statuses that rest on evidence an edit to the clause's text would drop until it is accepted again.
EVIDENCED = {"example_verified", "property_checked", "human_confirmed"}


class StatusItem(TypedDict):
    """One clause in a `specLedger/statuses` notification."""

    clause: str
    line: int | None  # the clause's first line, from 1; None when it has no block
    headline: str
    summary: str  # the status line's evidence part, naming the code hash


class SpecStatuses(TypedDict):
    """The `specLedger/statuses` notification's parameters: a spec's clause statuses, for gutter icons."""

    uri: str
    codeHash: str | None
    statuses: list[StatusItem]


@dataclass(frozen=True)
class ReviewFocus:
    """The clause the review page should open at, from a command's arguments; None opens the page's top."""

    spec: str | None = None
    clause: str | None = None


def parse_focus(arguments: tuple[object, ...]) -> ReviewFocus:
    """The `spec-ledger.openReview` arguments as the client sent them: a first argument with string `spec`
    and `clause` entries. Anything else, or a missing entry, counts as none."""
    first = arguments[0] if arguments else None
    if not isinstance(first, dict):
        return ReviewFocus()
    spec, clause = first.get("spec"), first.get("clause")
    return ReviewFocus(spec if isinstance(spec, str) else None, clause if isinstance(clause, str) else None)


def clause_statuses(report: Report | None, spec: str) -> list[ClauseStatus]:
    """The spec's clauses in the report; none for the placeholder line of a spec with no clauses."""
    if report is None:
        return []
    return [status for status in report.clauses if status.spec == spec and status.clause != "-"]


def clauses_at(report: Report | None, spec: str, line: int) -> list[ClauseStatus]:
    """The spec's clauses whose block starts on `line` (from 0)."""
    return [
        status
        for status in clause_statuses(report, spec)
        if status.spec_line and _from_zero(status.spec_line) == line
    ]


def report_diagnostics(report: Report | None, spec: str, root: Path) -> list[types.Diagnostic]:
    """One diagnostic for each clause whose status needs attention, and one for each error about the spec.
    An orphaned clause has no block, so it is shown on the first line."""
    if report is None:
        return []
    diagnostics = []
    for status in clause_statuses(report, spec):
        severity = SEVERITIES.get(status.headline)
        if severity is None:
            continue
        line = _from_zero(status.spec_line)
        diagnostics.append(_diagnostic(line, severity, f"{status.clause}: {status.line}", status.clause))
    prefixes = _error_prefixes(spec, root)
    for error in report.errors:
        if error.startswith(prefixes):
            diagnostics.append(_diagnostic(0, types.DiagnosticSeverity.Error, error, None))
    return diagnostics


def _error_prefixes(spec: str, root: Path) -> tuple[str, ...]:
    """How the report's errors about the spec begin: its name for record errors, else the path of the spec,
    its ledger or its failures file."""
    paths = (root / spec, ledger_path(root, spec), failures_path(root, spec))
    return (f"{spec}: ", *(f"{path}:" for path in paths))


def edit_diagnostics(
    changes: tuple[ClauseEdit, ...], report: Report | None, spec: str
) -> list[types.Diagnostic]:
    """A warning for each clause the unsaved edit would change, saying what evidence it would lose."""
    held = {status.clause: status for status in clause_statuses(report, spec)}
    diagnostics = []
    for change in changes:
        if change.edited == MATCHED:
            continue  # the edit gives the clause its accepted text back
        status = held.get(change.clause)
        now = ""
        if status and status.headline in EVIDENCED:
            now = f"; it is {_label(status.headline)} now and loses that evidence"
        elif status:
            now = f"; it is {_label(status.headline)} now"
        message = f"{change.clause}: this edit will need re-accepting{now}"
        line = _from_zero(change.line)
        diagnostics.append(_diagnostic(line, types.DiagnosticSeverity.Warning, message, change.clause))
    return diagnostics


def code_lenses(report: Report | None, spec: str) -> list[types.CodeLens]:
    """A status line above each clause's block; it opens the clause on the review page."""
    lenses = []
    for status in clause_statuses(report, spec):
        if status.spec_line is None:
            continue
        line = _from_zero(status.spec_line)
        command = types.Command(
            title=_lens_title(status, report.code_hash if report else None),
            command=OPEN_REVIEW,
            arguments=[{"spec": spec, "clause": status.clause}],
        )
        lenses.append(types.CodeLens(range=_line_range(line), command=command))
    return lenses


def spec_statuses(report: Report | None, spec: str, uri: str) -> SpecStatuses:
    """The `specLedger/statuses` notification for the spec at `uri`: each clause's line, headline and the
    summary its status line shows, so a client can mark the gutter without deciding anything itself."""
    code_hash = report.code_hash if report else None
    statuses: list[StatusItem] = [
        StatusItem(
            clause=status.clause,
            line=status.spec_line,
            headline=status.headline,
            summary=_summary(status, code_hash),
        )
        for status in clause_statuses(report, spec)
    ]
    return SpecStatuses(uri=uri, codeHash=code_hash, statuses=statuses)


def hover_text(report: Report | None, spec: str, line: int) -> str | None:
    """Markdown for the clause whose block starts on `line` (from 0), or None."""
    for status in clauses_at(report, spec, line):
        parts = [f"**{status.clause}**: {status.line}"]
        parts.extend(f"- {flag}" for flag in status.flags)
        open_questions = [question for question in status.questions if not question.settled]
        for question in open_questions:
            readings = " / ".join(str(reading) for reading in question.readings)
            parts.append(f"- open question for {question.inputs}: {readings}")
        return "\n\n".join(parts)
    return None


def review_action(spec: str, clause: str) -> types.CodeAction:
    """A code action that opens the clause on the review page."""
    command = types.Command(
        title=f"Open {clause} on the review page",
        command=OPEN_REVIEW,
        arguments=[{"spec": spec, "clause": clause}],
    )
    return types.CodeAction(title=command.title, kind=types.CodeActionKind.Empty, command=command)


def _lens_title(status: ClauseStatus, code_hash: str | None) -> str:
    return f"{status.clause} · {_summary(status, code_hash)}"


def _summary(status: ClauseStatus, code_hash: str | None) -> str:
    """The status line up to the search, naming the code hash when the line does not."""
    summary = status.line.split(SEARCH_PART)[0]
    if code_hash and code_hash[:SHORT_HASH] not in summary:
        summary = f"{summary} (code {code_hash[:SHORT_HASH]})"
    return summary


def _from_zero(line: int | None) -> int:
    """A line from 1 as the editor counts it, from 0; no line is the first."""
    return (line or 1) - 1


def _label(headline: str) -> str:
    return "source changed" if headline == "source_changed" else headline.replace("_", "-")


def _line_range(line: int) -> types.Range:
    return types.Range(
        start=types.Position(line=line, character=0), end=types.Position(line=line, character=0)
    )


def _diagnostic(
    line: int, severity: types.DiagnosticSeverity, message: str, clause: str | None
) -> types.Diagnostic:
    return types.Diagnostic(
        range=_line_range(line), severity=severity, message=message, source=SOURCE, code=clause, data=clause
    )
