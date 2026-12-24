"""What the language server shows for a report: diagnostics, status lines above clauses and hovers."""

from dataclasses import replace
from pathlib import Path

import pytest
from lsprotocol import types

from spec_ledger.ambiguity.questions import Question
from spec_ledger.judging.report import ClauseStatus, Report
from spec_ledger.lsp import view
from spec_ledger.spec.reader import MATCHED, ORPHANED, SOURCE_CHANGED, ClauseEdit

SPEC = "pricing.md"
ROOT = Path("/work/project")
SPEC_PATH = ROOT / SPEC
URI = SPEC_PATH.as_uri()
CODE_HASH = "a" * 64
# Verified evidence names the hash it was checked at, which is the current code hash.
VERIFIED = f"example-verified: 2 of 2 examples at {CODE_HASH[:12]}"
UNCHECKED = "unchecked: not checked: no binding"


def status(
    headline="unchecked", evidence=UNCHECKED, clause="c1", spec_line: int | None = 3, questions=(), flags=()
):
    return ClauseStatus(SPEC, clause, headline, evidence, flags, questions, spec_line, "not searched")


def report(*statuses, errors=()):
    return Report(tuple(statuses), (), tuple(errors), 0, CODE_HASH)


@pytest.mark.parametrize(
    ("headline", "severity"),
    [
        ("failing", types.DiagnosticSeverity.Error),
        ("source_changed", types.DiagnosticSeverity.Warning),
        ("ambiguous", types.DiagnosticSeverity.Information),
    ],
)
def test_report_diagnostics_status_needing_attention_is_shown_on_the_clause_line(headline, severity):
    found = report(status(headline, f"{headline}: something"))

    (diagnostic,) = view.report_diagnostics(found, SPEC, ROOT)

    assert diagnostic.severity == severity
    assert diagnostic.range.start.line == 2
    assert diagnostic.message == f"c1: {headline}: something; search: not searched"


@pytest.mark.parametrize("headline", ["unchecked", "example_verified", "property_checked", "human_confirmed"])
def test_report_diagnostics_settled_or_unchecked_status_is_not_shown(headline):
    found = report(status(headline))

    diagnostics = view.report_diagnostics(found, SPEC, ROOT)

    assert diagnostics == []


def test_report_diagnostics_orphaned_clause_is_shown_on_the_first_line():
    found = report(status("orphaned", "orphaned: not checked", spec_line=None))

    (diagnostic,) = view.report_diagnostics(found, SPEC, ROOT)

    assert (diagnostic.range.start.line, diagnostic.severity) == (0, types.DiagnosticSeverity.Warning)


@pytest.mark.parametrize(
    "error",
    [
        f"{SPEC}: c1: id used 2 times",
        f"{SPEC_PATH}: cannot be read: denied",
        f"{ROOT / 'pricing.ledger.yaml'}: not valid YAML: line 3",
        f"{ROOT / 'pricing.failures.yaml'}: not valid YAML: line 1",
    ],
    ids=["record-error", "spec-file", "ledger-file", "failures-file"],
)
def test_report_diagnostics_error_about_the_spec_is_an_error_on_the_first_line(error):
    # Errors about other files, and ones whose names only end in this spec's, are not this spec's.
    others = [
        f"other-{SPEC}: c1: id used 2 times",
        f"{ROOT / 'other-pricing.md'}: cannot be read: denied",
        "cannot run checks: no docker",
    ]
    found = report(errors=[error, *others])

    (diagnostic,) = view.report_diagnostics(found, SPEC, ROOT)

    assert (diagnostic.message, diagnostic.severity) == (error, types.DiagnosticSeverity.Error)


def test_report_diagnostics_no_report_yet_shows_nothing():
    diagnostics = view.report_diagnostics(None, SPEC, ROOT)

    assert diagnostics == []


def test_edit_diagnostics_clause_edit_warns_and_names_what_it_holds_now():
    changes = (ClauseEdit("c1", MATCHED, SOURCE_CHANGED, 3),)

    (diagnostic,) = view.edit_diagnostics(changes, report(status("example_verified", VERIFIED)), SPEC)

    assert diagnostic.severity == types.DiagnosticSeverity.Warning
    assert diagnostic.range.start.line == 2
    assert (
        diagnostic.message
        == "c1: this edit will need re-accepting; it is example-verified now and loses that evidence"
    )


@pytest.mark.parametrize(
    ("headline", "label"),
    [
        ("unchecked", "unchecked"),
        ("failing", "failing"),
        ("ambiguous", "ambiguous"),
        ("source_changed", "source changed"),
        ("orphaned", "orphaned"),
    ],
)
def test_edit_diagnostics_clause_holding_no_evidence_does_not_say_it_loses_some(headline, label):
    changes = (ClauseEdit("c1", MATCHED, SOURCE_CHANGED, 3),)

    (diagnostic,) = view.edit_diagnostics(changes, report(status(headline)), SPEC)

    assert diagnostic.message == f"c1: this edit will need re-accepting; it is {label} now"


def test_edit_diagnostics_deleted_clause_warns_on_the_first_line():
    changes = (ClauseEdit("c1", MATCHED, ORPHANED, None),)

    (diagnostic,) = view.edit_diagnostics(changes, None, SPEC)

    assert diagnostic.range.start.line == 0
    assert diagnostic.message == "c1: this edit will need re-accepting"


def test_edit_diagnostics_edit_restoring_the_accepted_text_shows_nothing():
    changes = (ClauseEdit("c1", SOURCE_CHANGED, MATCHED, 3),)

    diagnostics = view.edit_diagnostics(changes, None, SPEC)

    assert diagnostics == []


def test_code_lenses_verified_clause_names_its_tier_and_hash_once_and_opens_the_review_page():
    found = report(status("example_verified", VERIFIED))

    (lens,) = view.code_lenses(found, SPEC)

    assert lens.range.start.line == 2
    assert lens.command is not None
    assert lens.command.title == f"c1 · example-verified: 2 of 2 examples at {CODE_HASH[:12]}"
    assert (lens.command.command, lens.command.arguments) == (
        view.OPEN_REVIEW,
        [{"spec": SPEC, "clause": "c1"}],
    )


def test_code_lenses_status_without_a_hash_adds_the_report_code_hash():
    found = report(status())

    (lens,) = view.code_lenses(found, SPEC)

    assert lens.command is not None
    assert lens.command.title == f"c1 · unchecked: not checked: no binding (code {CODE_HASH[:12]})"


def test_code_lenses_clause_with_no_block_or_placeholder_line_gets_no_lens():
    found = report(status(spec_line=None), status(clause="-", spec_line=None))

    lenses = view.code_lenses(found, SPEC)

    assert lenses == []


def test_hover_text_lists_flags_and_open_questions_but_not_settled_ones():
    questions = (
        Question({"n": 1}, ({"out": 1}, {"out": 2})),
        Question({"n": 2}, ({"out": 3},), settled=True),
    )
    found = report(status(questions=questions, flags=("records not committed",)))

    text = view.hover_text(found, SPEC, 2)

    assert text == (
        f"**c1**: {UNCHECKED}; search: not searched\n\n- records not committed\n\n"
        "- open question for {'n': 1}: {'out': 1} / {'out': 2}"
    )


def test_hover_text_line_without_a_clause_is_none():
    text = view.hover_text(report(status()), SPEC, 0)

    assert text is None


def test_spec_statuses_gives_each_clause_line_headline_label_and_summary_with_the_code_hash():
    found = report(status("example_verified", VERIFIED), status(clause="c2", spec_line=None))

    params = view.spec_statuses(found, SPEC, URI)

    assert (params["uri"], params["codeHash"]) == (URI, CODE_HASH)
    assert params["statuses"] == [
        {
            "clause": "c1",
            "line": 3,
            "headline": "example_verified",
            "label": "example-verified",
            "summary": f"example-verified: 2 of 2 examples at {CODE_HASH[:12]}",
        },
        {
            "clause": "c2",
            "line": None,
            "headline": "unchecked",
            "label": "unchecked",
            "summary": f"unchecked: not checked: no binding (code {CODE_HASH[:12]})",
        },
    ]


def test_spec_statuses_no_report_yet_has_no_statuses_or_hash():
    params = view.spec_statuses(None, SPEC, URI)

    assert params == {"uri": URI, "codeHash": None, "statuses": []}


@pytest.mark.parametrize(
    ("line", "expected"),
    [(1, []), (2, ["c1", "c3"]), (3, [])],
    ids=["line-before", "block-start", "line-after"],
)
def test_clauses_at_gives_the_clauses_whose_block_starts_on_the_line(line, expected):
    found = report(status(clause="c1"), status(clause="c2", spec_line=None), status(clause="c3"))

    clauses = view.clauses_at(found, SPEC, line)

    assert [found.clause for found in clauses] == expected


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (({"spec": SPEC, "clause": "c1"},), view.ReviewFocus(SPEC, "c1")),
        (({"spec": SPEC},), view.ReviewFocus(SPEC, None)),
        (({"spec": 3, "clause": ["c1"]},), view.ReviewFocus()),
        (("c1",), view.ReviewFocus()),
        ((), view.ReviewFocus()),
    ],
    ids=["spec-and-clause", "spec-only", "not-strings", "not-an-object", "none"],
)
def test_parse_focus_keeps_only_string_spec_and_clause(arguments, expected):
    focus = view.parse_focus(arguments)

    assert focus == expected


def test_code_lenses_clause_in_another_language_names_its_own_code_hash():
    go_hash = "b" * 64
    found = report(replace(status(), code_hash=go_hash), status(clause="c2"))

    lenses = view.code_lenses(found, SPEC)

    titles = [lens.command.title for lens in lenses if lens.command]
    assert [title.rpartition(" (code ")[2] for title in titles] == [f"{go_hash[:12]})", f"{CODE_HASH[:12]})"]
