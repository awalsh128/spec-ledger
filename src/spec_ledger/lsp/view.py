"""What the editor shows for a report: diagnostics, a status line above each clause, and hovers.

Every status shown names its evidence tier and the code hash it was checked against, as the report line
does; nothing here decides a status.
"""

from lsprotocol import types

from spec_ledger.judging.report import ClauseStatus, Report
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
# The statuses that rest on evidence an edit to the clause's text would drop until it is accepted again.
EVIDENCED = {"example_verified", "property_checked", "human_confirmed"}


def clause_statuses(report: Report | None, spec: str) -> list[ClauseStatus]:
    """The spec's clauses in the report; none for the placeholder line of a spec with no clauses."""
    if report is None:
        return []
    return [status for status in report.clauses if status.spec == spec and status.clause != "-"]


def report_diagnostics(report: Report | None, spec: str) -> list[types.Diagnostic]:
    """One diagnostic for each clause whose status needs attention, and one for each error naming the spec.
    An orphaned clause has no block, so it is shown on the first line."""
    if report is None:
        return []
    diagnostics = []
    for status in clause_statuses(report, spec):
        severity = SEVERITIES.get(status.headline)
        if severity is None:
            continue
        line = (status.spec_line or 1) - 1
        diagnostics.append(_diagnostic(line, severity, f"{status.clause}: {status.line}", status.clause))
    for error in report.errors:
        if spec in error:
            diagnostics.append(_diagnostic(0, types.DiagnosticSeverity.Error, error, None))
    return diagnostics


def edit_diagnostics(changes: tuple[ClauseEdit, ...], report: Report | None, spec: str) -> list[types.Diagnostic]:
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
        line = (change.line or 1) - 1
        diagnostics.append(_diagnostic(line, types.DiagnosticSeverity.Warning, message, change.clause))
    return diagnostics


def code_lenses(report: Report | None, spec: str) -> list[types.CodeLens]:
    """A status line above each clause's block; it opens the clause on the review page."""
    lenses = []
    for status in clause_statuses(report, spec):
        if status.spec_line is None:
            continue
        line = status.spec_line - 1
        command = types.Command(
            title=_lens_title(status, report.code_hash if report else None),
            command=OPEN_REVIEW,
            arguments=[{"spec": spec, "clause": status.clause}],
        )
        lenses.append(types.CodeLens(range=_line_range(line), command=command))
    return lenses


def status_items(report: Report | None, spec: str) -> list[dict]:
    """The `specLedger/statuses` entries for a spec: each clause's line (from 1, or None), headline and the
    summary its status line shows, so a client can mark the gutter without deciding anything itself."""
    code_hash = report.code_hash if report else None
    return [
        {
            "clause": status.clause,
            "line": status.spec_line,
            "headline": status.headline,
            "summary": _summary(status, code_hash),
        }
        for status in clause_statuses(report, spec)
    ]


def hover_text(report: Report | None, spec: str, line: int) -> str | None:
    """Markdown for the clause whose block starts on `line` (from 0), or None."""
    for status in clause_statuses(report, spec):
        if status.spec_line is None or status.spec_line - 1 != line:
            continue
        parts = [f"**{status.clause}**: {status.line}"]
        parts.extend(f"- {flag}" for flag in status.flags)
        open_questions = [question for question in status.questions if not question.settled]
        for question in open_questions:
            readings = " / ".join(str(reading) for reading in question.readings)
            parts.append(f"- open question for {question.inputs}: {readings}")
        return "\n\n".join(parts)
    return None


def review_action(spec: str, clause: str) -> types.CodeAction:
    command = types.Command(
        title=f"Open {clause} on the review page", command=OPEN_REVIEW, arguments=[{"spec": spec, "clause": clause}]
    )
    return types.CodeAction(title=command.title, kind=types.CodeActionKind.Empty, command=command)


def _lens_title(status: ClauseStatus, code_hash: str | None) -> str:
    return f"{status.clause} · {_summary(status, code_hash)}"


def _summary(status: ClauseStatus, code_hash: str | None) -> str:
    """The status line up to the search, naming the code hash when the line does not."""
    summary = status.line.split("; search:")[0]
    if code_hash and code_hash[:SHORT_HASH] not in summary:
        summary = f"{summary} (code {code_hash[:SHORT_HASH]})"
    return summary


def _label(headline: str) -> str:
    return "source changed" if headline == "source_changed" else headline.replace("_", "-")


def _line_range(line: int) -> types.Range:
    return types.Range(start=types.Position(line=line, character=0), end=types.Position(line=line, character=0))


def _diagnostic(line: int, severity: types.DiagnosticSeverity, message: str, clause: str | None) -> types.Diagnostic:
    return types.Diagnostic(
        range=_line_range(line), severity=severity, message=message, source=SOURCE, code=clause, data=clause
    )
