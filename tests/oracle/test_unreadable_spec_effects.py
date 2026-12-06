"""Q-202 to Q-205: what an unreadable spec must and must not change.

Follows test_unreadable_spec.py (Q-199): `report` already lists the error. Here the other readers of the
spec agree with it, and no recorded failure is lost to it.
"""

import os

import pytest
from projects import Project, right, wrong

from spec_ledger.cli import main
from spec_ledger.judging.evidence import load_evidence
from spec_ledger.judging.report import report_project
from spec_ledger.review.confirm import confirm_removed_clause
from spec_ledger.review.pages import Page

NOT_UTF_8 = b"# Pricing\n\n\xff\xfe not UTF-8\n"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def not_utf_8(project):
    project.spec.write_bytes(NOT_UTF_8)


def no_permission(project):
    project.spec.chmod(0)
    if os.geteuid() == 0:
        pytest.skip("root reads a file whatever its mode")


DAMAGE = pytest.mark.parametrize("damage", [not_utf_8, no_permission], ids=["not-utf-8", "not-readable"])


@DAMAGE
def test_report_unreadable_spec_keeps_its_clause_orphaned_and_says_why(project, damage):
    project.check(right())

    damage(project)

    status = project.status()
    assert status.headline == "orphaned"
    assert "cannot be read" in status.line


@DAMAGE
def test_report_unreadable_spec_error_names_the_spec_file_first(project, damage):
    project.check(right())

    damage(project)

    report = report_project(project.root, runner=right())
    assert [error for error in report.errors if error.startswith(str(project.spec))] != []


@DAMAGE
def test_report_unreadable_spec_beside_a_recorded_failure_exits_non_zero(project, damage):
    project.check(wrong())

    damage(project)

    report = report_project(project.root, runner=right())
    assert report.exit_code != 0
    assert any("cannot be read" in error for error in report.errors)


@DAMAGE
def test_report_unreadable_spec_with_no_clauses_exits_non_zero(project, damage):
    project.write(clause=False)

    damage(project)

    report = report_project(project.root, runner=right())
    assert report.exit_code != 0
    assert any("cannot be read" in error for error in report.errors)


@DAMAGE
def test_confirm_removed_clause_unreadable_spec_refuses_and_keeps_the_failure(project, damage):
    project.check(wrong())
    before = project.recorded()

    damage(project)

    with pytest.raises(ValueError, match="cannot be read"):
        confirm_removed_clause(project.root, "pricing.md", "c1")
    assert project.recorded() == before


@DAMAGE
@pytest.mark.parametrize("view", ["/", "/clauses", "/questions"])
def test_page_unreadable_spec_shows_the_error_instead_of_failing(project, damage, view):
    project.check(right())

    damage(project)

    body = Page(project.root, "token", right()).render(view)
    assert "cannot be read" in body


@DAMAGE
def test_check_unreadable_spec_exits_non_zero_and_writes_no_evidence(project, damage, capsys):
    damage(project)

    code = main(["check", str(project.root)], runner=right())

    assert code != 0
    assert "cannot be read" in capsys.readouterr().out
    assert load_evidence(project.root) == {}


@DAMAGE
def test_check_unreadable_spec_leaves_a_recorded_failure_as_it_was(project, damage):
    project.check(wrong())
    before = project.recorded()

    damage(project)
    main(["check", str(project.root)], runner=right())

    assert project.recorded() == before
