"""Q-199: a spec file that cannot be read is an error `report` shows, and it ends non-zero."""

import pytest
from projects import Project, right

from spec_ledger.judging.report import report_project


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def test_report_spec_that_is_not_utf_8_is_an_error_and_exits_non_zero(project):
    project.check(right())

    project.spec.write_bytes(b"# Pricing\n\n\xff\xfe not UTF-8\n")

    report = report_project(project.root, runner=right())

    assert report.exit_code != 0
    assert any("pricing.md" in error and "cannot be read" in error for error in report.errors)


def test_report_readable_spec_after_a_pass_has_no_errors_and_exits_zero(project):
    project.check(right())

    report = report_project(project.root, runner=right())

    assert report.errors == ()
    assert report.exit_code == 0
