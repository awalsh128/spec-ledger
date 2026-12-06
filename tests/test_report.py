"""The trust report, beyond the owner-approved oracle tests."""

import datetime

import pytest
from support import DEMO_EXAMPLE, RIGHT_REPLY, HashedRunner, Project, right, wrong
from spec_ledger.review.pages import Page
from spec_ledger.runners.runner import CannotStart


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


@pytest.mark.parametrize(
    "spoil",
    [
        pytest.param(lambda p: p.spec.write_text("# Pricing\n\nSomething else.\n"), id="text-changed"),
        pytest.param(
            lambda p: p.ledger.write_text("version: 1\nexamples:\n" + DEMO_EXAMPLE), id="no-clauses-left"
        ),
    ],
)
def test_report_record_error_under_another_headline_still_exits_non_zero(project, spoil):
    project.write(examples=DEMO_EXAMPLE + DEMO_EXAMPLE)
    spoil(project)

    report = project.report()

    assert report.errors
    assert report.exit_code != 0


# Later than any real run, so a record dated by the real clock would be older than it.
FUTURE = datetime.datetime(2999, 1, 1, tzinfo=datetime.UTC)


class CannotRun(HashedRunner):
    def run(self, requests, seeds):
        raise CannotStart("Docker went away")


def test_report_fresh_given_a_clock_counts_what_that_run_recorded(project):
    report = project.report(fresh=True, clock=lambda: FUTURE)

    assert report.clauses[0].headline == "example_verified"


def test_report_fresh_does_not_count_a_pass_stored_before_the_run(project):
    project.check(right())

    report = project.report(CannotRun(RIGHT_REPLY), fresh=True, clock=lambda: FUTURE)

    assert report.clauses[0].headline != "example_verified"


def test_page_removed_clause_in_an_unreadable_spec_is_not_called_unconfigured(project):
    project.check(wrong())
    project.ledger.write_text("version: 1\n", encoding="utf-8")
    project.spec.write_bytes(b"\xff\xfe")

    body = Page(project.root, "token", right()).render("/")

    assert "cannot be read" in body
    assert "no longer configured" not in body
