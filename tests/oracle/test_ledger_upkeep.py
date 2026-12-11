"""D-206: a renamed spec and a hand-merged ledger never read as fewer failures or a quiet "unchecked".

A spec's ledger and failures file are found by the spec's path, so `git mv` of the spec alone leaves them
behind. Every reader must then name the files to move, and a recorded failure must stay counted. A ledger
or failures file resolved by hand after a merge is validated on read, with an error and a non-zero exit.
"""

import pytest
from conftest import DEMO_EXAMPLE
from projects import SECOND_EXAMPLE, Project, right, wrong

from spec_ledger.cli import main
from spec_ledger.config import ConfigError
from spec_ledger.judging.failures import FailuresError, load_failures
from spec_ledger.review.confirm import confirm_removed_clause
from spec_ledger.spec.ledger import LedgerError, load_ledger

PATTERN_CONFIG = "specs: ['*.md']\nsource_roots: [src]\n"
NEW_SPEC = "cost.md"
OLD_LEDGER, NEW_LEDGER = "pricing.ledger.yaml", "cost.ledger.yaml"
OLD_FAILURES, NEW_FAILURES = "pricing.failures.yaml", "cost.failures.yaml"
CONFLICT_MARKERS = ("<<<<<<< HEAD\n", "=======\n", ">>>>>>> other-branch\n")


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def by_pattern(project):
    (project.root / "spec-ledger.yaml").write_text(PATTERN_CONFIG, encoding="utf-8")


def rename(project, *, ledger=False, failures=False):
    """`git mv` of the spec, and of the ledger and failures file when told to."""
    project.spec.rename(project.root / NEW_SPEC)
    if ledger:
        project.ledger.rename(project.root / NEW_LEDGER)
    if failures:
        project.failures.rename(project.root / NEW_FAILURES)


def errors_naming(report, *names):
    return [error for error in report.errors if all(name in error for name in names)]


def in_conflict(ours, theirs):
    """The lines git writes for two sides of one hunk."""
    start, middle, end = CONFLICT_MARKERS
    return f"{start}{ours}{middle}{theirs}{end}"


# A renamed spec


def test_report_spec_renamed_alone_names_the_ledger_and_failures_file_to_move(project):
    by_pattern(project)
    project.check(wrong())
    rename(project)

    report = project.report()

    assert errors_naming(report, NEW_SPEC, OLD_LEDGER, NEW_LEDGER)
    assert errors_naming(report, OLD_FAILURES, NEW_FAILURES)
    assert [failure.clause for failure in report.removed] == ["c1"]
    assert report.exit_code != 0


def test_report_spec_renamed_alone_without_a_failure_exits_non_zero(project):
    by_pattern(project)
    rename(project)

    report = project.report()

    assert errors_naming(report, NEW_SPEC, OLD_LEDGER, NEW_LEDGER)
    assert report.exit_code != 0


def test_report_failures_file_left_behind_names_where_it_goes(project):
    by_pattern(project)
    project.check(wrong())
    rename(project, ledger=True)

    report = project.report()

    assert errors_naming(report, OLD_FAILURES, NEW_FAILURES)
    assert report.exit_code != 0


def test_report_all_three_moved_keeps_the_failure_and_names_nothing_to_move(project):
    by_pattern(project)
    project.check(wrong())
    rename(project, ledger=True, failures=True)

    report = project.report()

    assert report.errors == ()
    assert [(status.spec, status.headline) for status in report.clauses] == [(NEW_SPEC, "failing")]
    assert report.exit_code != 0


def test_report_ledger_whose_spec_is_gone_is_an_error(project):
    by_pattern(project)
    project.spec.unlink()
    (project.root / "other.md").write_text("# Other\n\nNothing alike.\n", encoding="utf-8")

    report = project.report()

    assert errors_naming(report, OLD_LEDGER)
    assert report.exit_code != 0


def test_report_spec_renamed_in_the_configuration_list_names_the_new_spec_and_the_moves(project):
    rename(project)

    with pytest.raises(ConfigError) as raised:
        project.report()

    assert all(name in str(raised.value) for name in (NEW_SPEC, OLD_LEDGER, NEW_LEDGER))


def test_check_spec_renamed_alone_prints_the_move_and_exits_non_zero(project, capsys):
    by_pattern(project)
    rename(project)

    code = main(["check", str(project.root)], runner=right())

    assert NEW_LEDGER in capsys.readouterr().out
    assert code != 0


def test_confirm_removed_clause_failure_left_behind_by_a_rename_is_refused(project):
    by_pattern(project)
    project.check(wrong())
    rename(project, ledger=True)

    with pytest.raises(ValueError, match=NEW_FAILURES):
        confirm_removed_clause(project.root, "pricing.md", "c1")

    assert [entry["clause"] for entry in project.recorded()] == ["c1"]


# A ledger or failures file resolved by hand


def test_load_ledger_conflict_markers_left_in_name_the_line(project):
    text = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text(text.replace(DEMO_EXAMPLE, in_conflict(DEMO_EXAMPLE, SECOND_EXAMPLE)), encoding="utf-8")
    marker_line = project.ledger.read_text(encoding="utf-8").splitlines().index(CONFLICT_MARKERS[0].strip()) + 1

    with pytest.raises(LedgerError, match=f"line {marker_line}: merge conflict marker"):
        load_ledger(project.ledger)


def test_report_ledger_with_conflict_markers_exits_non_zero(project):
    text = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text(text.replace(DEMO_EXAMPLE, in_conflict(DEMO_EXAMPLE, SECOND_EXAMPLE)), encoding="utf-8")

    report = project.report()

    assert errors_naming(report, OLD_LEDGER, "merge conflict marker")
    assert report.exit_code != 0


def test_load_failures_conflict_markers_left_in_are_an_error(project):
    project.check(wrong())
    lines = project.failures.read_text(encoding="utf-8").splitlines(keepends=True)
    project.failures.write_text("".join([lines[0], *in_conflict("".join(lines[1:]), "failures: []\n")]), encoding="utf-8")

    with pytest.raises(FailuresError, match="merge conflict marker"):
        load_failures(project.failures)


def test_report_both_sides_kept_with_the_same_example_id_is_a_record_error(project):
    both_e2 = SECOND_EXAMPLE + SECOND_EXAMPLE.replace("coupon_pct: 21", "coupon_pct: 22")
    project.write(examples=DEMO_EXAMPLE + both_e2)

    report = project.report()

    assert errors_naming(report, "e2", "used 2 times")
    assert report.exit_code != 0


def test_report_binding_edited_after_it_was_confirmed_says_to_confirm_it_again(project):
    text = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text(text.replace("max: 10000", "max: 20000"), encoding="utf-8")

    (status,) = project.report().clauses

    assert "binding changed since it was confirmed" in status.line
