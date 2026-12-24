"""The trust report, beyond the owner-approved oracle tests."""

import datetime
import re
from dataclasses import replace

import pytest

from spec_ledger.cli import main
from spec_ledger.config import load_config
from spec_ledger.judging.report import report_as_json, report_project
from spec_ledger.review.pages import Page
from spec_ledger.runners import kit_runners
from spec_ledger.runners.kit_runners import KitRunners
from spec_ledger.runners.runner import CannotStart
from support import DEMO_EXAMPLE, RIGHT_REPLY, HashedRunner, right, write_confirmed, wrong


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


def test_report_folder_named_like_a_failures_file_is_no_error(project):
    (project.root / "old.failures.yaml").mkdir()

    assert project.report().errors == ()


def test_report_failures_file_in_a_folder_named_like_one_is_found(project):
    project.check(wrong())
    folder = project.root / "old.failures.yaml"
    folder.mkdir()
    project.failures.rename(folder / "moved.failures.yaml")

    assert [failure.clause for failure in project.report().removed] == ["c1"]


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
    ledger = re.sub(r" *confirmed: .*\n", "CONFIRMED", ledger)
    write_confirmed(project.root / "rates.ledger.yaml", ledger)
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


def only_images_of(monkeypatch, *languages):
    """Docker answers, but only the images of these languages can be built."""

    class KitRunner(HashedRunner):
        source_modules = ("pricing", "rates")

        def __init__(self, project, config, *, kit, **options):
            super().__init__(RIGHT_REPLY)
            self.language = kit.label

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return None

        def unavailable(self):
            return None

        def environment_hash(self):
            if self.language not in languages:
                raise CannotStart("the image did not build")
            return "image-1"

        def run(self, requests, seeds):
            self.environment_hash()
            output = super().run(requests, seeds)
            if self.language == "Python":
                return output
            # The Go clause is bound to the module `rates`, and a reply names the module it loaded.
            return replace(output, lines=tuple(line.replace("pricing", "rates") for line in output.lines))

    monkeypatch.setattr(kit_runners, "DockerRunner", KitRunner)


GATES = [
    pytest.param(["check"], id="check"),
    pytest.param(["check", "--strict"], id="check-strict"),
    pytest.param(["report", "--fresh"], id="report-fresh"),
]


@pytest.mark.parametrize("command", GATES)
@pytest.mark.parametrize(("built", "missing"), [("Python", "Go"), ("Go", "Python")])
def test_main_image_of_a_needed_language_missing_fails_and_names_it(
    project, monkeypatch, capsys, command, built, missing
):
    add_go_clause(project)
    only_images_of(monkeypatch, built)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    errors = [line for line in capsys.readouterr().out.splitlines() if line.startswith("error: ")]
    assert errors == [f"error: cannot run checks: the image did not build (needed for {missing})"]


@pytest.mark.parametrize("command", GATES)
def test_main_image_of_a_language_nothing_needs_missing_passes(project, monkeypatch, capsys, command):
    add_go_clause(project)
    (project.root / "spec-ledger.yaml").write_text(
        "specs: [rates.md]\nsource_roots: [src]\n", encoding="utf-8"
    )
    project.ledger.unlink()
    only_images_of(monkeypatch, "Go")

    exit_code = main([*command, str(project.root)])

    assert "cannot run checks" not in capsys.readouterr().out
    assert exit_code == 0


def test_report_that_only_looks_asks_no_language_for_its_image(project, monkeypatch):
    add_go_clause(project)
    only_images_of(monkeypatch)

    report = report_project(project.root)

    assert (report.errors, report.exit_code) == ((), 0)


def test_report_never_confirmed_binding_gives_the_reason_check_gives(project):
    ledger = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text(re.sub(r" *confirmed: .*\n", "", ledger), encoding="utf-8")

    (status,) = project.report().clauses

    (check,) = project.check(right())
    assert check.reason and status.line.startswith(f"unchecked: not checked: {check.reason};")
