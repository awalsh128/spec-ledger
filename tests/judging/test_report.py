"""The trust report, beyond the owner-approved oracle tests."""

import datetime
import re

import pytest

from spec_ledger.config import load_config
from spec_ledger.judging.report import report_as_json, report_project
from spec_ledger.review.pages import Page
from spec_ledger.runners.kit_runners import KitRunners
from spec_ledger.runners.runner import CannotStart
from support import DEMO_EXAMPLE, RIGHT_REPLY, HashedRunner, right, wrong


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


def test_report_as_json_lists_errors_and_removed_clauses(project):
    project.check(wrong())
    project.ledger.write_text("version: 1\nclauses: []\n", encoding="utf-8")
    (project.root / "stray.ledger.yaml").write_text("version: 1\n", encoding="utf-8")

    document = report_as_json(project.report())

    assert document["removed"] == ["c1: recorded fail (e1), awaiting your confirmation"]
    assert any("stray.ledger.yaml" in error for error in document["errors"])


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


class CountingRunner(HashedRunner):
    """Counts how often it is asked for its environment, which the Docker runner answers with a subprocess."""

    def __init__(self, *replies):
        super().__init__(*replies)
        self.asked = 0

    def environment_hash(self):
        self.asked += 1
        return super().environment_hash()


def test_report_with_stored_evidence_asks_the_environment_once(project):
    project.check(right())
    runner = CountingRunner(RIGHT_REPLY)

    report = project.report(runner)

    assert report.clauses[0].headline == "example_verified"
    assert runner.asked == 1


def test_report_unconfirmed_binding_says_why_it_is_not_checked(project):
    text = project.ledger.read_text(encoding="utf-8")
    confirmed = next(line for line in text.splitlines() if "confirmed:" in line)
    project.ledger.write_text(text.replace(confirmed, "      confirmed: not-this-binding"), encoding="utf-8")

    (status,) = project.report().clauses

    assert status.headline == "unchecked"
    assert "not checked: binding changed since it was confirmed" in status.line


def add_go_clause(project):
    """A second spec, whose clause is bound to a Go function that the project has."""
    (project.root / "src" / "rates").mkdir()
    (project.root / "src" / "rates" / "rates.go").write_text("package rates\n", encoding="utf-8")
    (project.root / "go.mod").write_text("module example.com/shop\n", encoding="utf-8")
    (project.root / "rates.md").write_text(project.spec.read_text(encoding="utf-8"), encoding="utf-8")
    ledger = project.ledger.read_text(encoding="utf-8").replace("file: pricing.md", "file: rates.md")
    ledger = ledger.replace("call: pricing:", "call: rates:")
    (project.root / "rates.ledger.yaml").write_text(ledger, encoding="utf-8")
    (project.root / "spec-ledger.yaml").write_text(
        "specs: [pricing.md, rates.md]\nsource_roots: [src]\n", encoding="utf-8"
    )


def test_report_clauses_in_two_languages_each_name_their_own_code_hash(project):
    add_go_clause(project)

    report = report_project(project.root)

    config = load_config(project.root)
    with KitRunners(project.root, config, build=False) as runners:
        expected = [runners.runner_for(call).code_hash for call in ("pricing:x", "rates:x")]
    assert [each["code_hash"] for each in report_as_json(report)["clauses"]] == expected
    assert expected[0] != expected[1]
    assert report.code_hash is None


def test_report_never_confirmed_binding_gives_the_reason_check_gives(project):
    ledger = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text(re.sub(r" *confirmed: .*\n", "", ledger), encoding="utf-8")

    (status,) = project.report().clauses

    (check,) = project.check(right())
    assert check.reason and status.line.startswith(f"unchecked: not checked: {check.reason};")
