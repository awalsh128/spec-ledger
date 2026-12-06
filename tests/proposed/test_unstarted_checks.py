"""Q-311, proposed for the oracle: what `report` and `check` say and exit with when nothing could run.

Not yet in tests/oracle: the owner approves these first, then moves them there and adds them to
APPROVED.sha256. Until then they are skipped, so the suite stays green.

Two gaps, each found by running the tool on a project that already had specs and code:

1. A spec with no ledger gives `report` no line at all. `check` says "no ledger beside it yet", and the
   design says such a spec is "reported as not checked".
2. With Docker unreachable, `check` and `report` print every clause as unchecked and exit 0, so a CI gate
   on the exit code passes without having checked anything.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "oracle"))

from projects import Project, right  # noqa: E402

from spec_ledger.cli import main  # noqa: E402
from spec_ledger.judging.report import report_project  # noqa: E402

SKIPPED = pytest.mark.skip(reason="proposed oracle test, awaiting the owner's approval (Q-311)")
pytestmark = SKIPPED


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def test_report_spec_with_no_ledger_shows_one_unchecked_line_and_exits_zero(project):
    project.ledger.unlink()

    report = report_project(project.root, runner=right())

    (status,) = report.clauses
    assert (status.spec, status.headline) == ("pricing.md", "unchecked")
    assert "no ledger" in status.line
    assert report.exit_code == 0


def test_report_docker_cannot_start_for_a_bound_clause_is_an_error_and_exits_non_zero(project):
    project.check(right())

    report = report_project(project.root, runner=right(environment=None))

    assert report.exit_code != 0
    assert any("Docker is not available" in error for error in report.errors)


def test_report_docker_cannot_start_and_nothing_was_checked_before_exits_non_zero(project):
    report = report_project(project.root, runner=right(environment=None))

    assert report.exit_code != 0


def test_report_docker_cannot_start_but_no_clause_needs_it_exits_zero(project):
    project.write(clause=False)

    report = report_project(project.root, runner=right(environment=None))

    assert report.exit_code == 0


def test_check_docker_cannot_start_exits_non_zero(project):
    exit_code = main(["check", str(project.root)], runner=right(environment=None))

    assert exit_code != 0
