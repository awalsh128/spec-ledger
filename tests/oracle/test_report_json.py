"""`spec-ledger report --json` says what the text report says, for machines such as the GitHub Action.

New public surface these tests pin:
  main(["report", PROJECT, "--json"], runner=...) -> the same exit code as without `--json`; prints one JSON
      object: {"code_hash": str | None, "counts": {status: int}, "clauses": [entry, ...]}
      entry: {"spec": str, "clause": str, "line": int | None, "status": str, "reason": str}
      `clause` is the clause id, or "-" for a spec with no accepted clause, as the text report prints it.
      `line` is the 1-based line in the spec of the block the clause stands for; None when there is none.
      `status` is the headline, such as "failing" or "example_verified"; `counts` counts the entries by it.
      `code_hash` is the hash of the code the statuses were checked against.
"""

import json

import pytest
from projects import CODE_1, SPEC_TEXT, Project, right, wrong

from spec_ledger.cli import main

# The text report's label for a headline: "example_verified" prints as "example-verified".
TEXT_LABELS = {"source_changed": "source changed"}
CLAUSE_LINE = 3  # "Gold members get 10% off." in SPEC_TEXT
PARAGRAPH_BEFORE = "# Pricing\n\nPrices are in dollars.\n\nGold members get 10% off.\n"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def run_report(project, capsys, runner, *flags):
    code = main(["report", str(project.root), *flags], runner=runner)
    return code, capsys.readouterr().out


def text_label(status):
    return TEXT_LABELS.get(status, status.replace("_", "-"))


@pytest.mark.parametrize(
    ("check_runner", "spec_text"),
    [
        pytest.param(right, SPEC_TEXT, id="verified"),
        pytest.param(wrong, SPEC_TEXT, id="failing"),
        pytest.param(None, SPEC_TEXT, id="unchecked"),
        pytest.param(right, SPEC_TEXT.replace("10%", "15%"), id="source-changed"),
    ],
)
def test_report_json_status_of_each_clause_equals_the_text_report(project, capsys, check_runner, spec_text):
    if check_runner:
        project.check(check_runner())
    project.spec.write_text(spec_text, encoding="utf-8")
    _, text = run_report(project, capsys, right())

    _, output = run_report(project, capsys, right(), "--json")

    (entry,) = json.loads(output)["clauses"]
    first_line = text.splitlines()[0]
    assert first_line.startswith(f"{entry['spec']} {entry['clause']}: {text_label(entry['status'])}: ")


@pytest.mark.parametrize(
    "check_runner",
    [pytest.param(right, id="passing"), pytest.param(wrong, id="failing"), pytest.param(None, id="unchecked")],
)
def test_report_json_exit_code_equals_the_text_report(project, capsys, check_runner):
    if check_runner:
        project.check(check_runner())
    text_code, _ = run_report(project, capsys, right())

    json_code, _ = run_report(project, capsys, right(), "--json")

    assert json_code == text_code


def test_report_json_failing_exit_code_is_non_zero(project, capsys):
    project.check(wrong())

    code, _ = run_report(project, capsys, right(), "--json")

    assert code != 0


@pytest.mark.parametrize(
    ("spec_text", "line"),
    [pytest.param(SPEC_TEXT, CLAUSE_LINE, id="as-written"), pytest.param(PARAGRAPH_BEFORE, 5, id="moved-down")],
)
def test_report_json_failing_clause_carries_its_spec_line(project, capsys, spec_text, line):
    project.check(wrong())
    project.spec.write_text(spec_text, encoding="utf-8")

    _, output = run_report(project, capsys, right(), "--json")

    (entry,) = json.loads(output)["clauses"]
    assert (entry["spec"], entry["clause"], entry["status"], entry["line"]) == ("pricing.md", "c1", "failing", line)
    assert entry["reason"]


def test_report_json_counts_statuses_and_names_the_code_hash(project, capsys):
    project.check(right())

    _, output = run_report(project, capsys, right(), "--json")

    report = json.loads(output)
    assert report["counts"] == {"example_verified": 1}
    assert report["code_hash"] == CODE_1


def test_report_json_spec_without_a_ledger_has_no_line(project, capsys):
    project.ledger.unlink()

    _, output = run_report(project, capsys, right(), "--json")

    (entry,) = json.loads(output)["clauses"]
    assert (entry["clause"], entry["status"], entry["line"]) == ("-", "unchecked", None)
