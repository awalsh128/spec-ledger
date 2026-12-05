"""O3.6 to O3.16: a recorded failure stays until a run that is allowed to clear it does."""

import shutil
import threading

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE
from projects import CODE_2, SECOND_EXAMPLE, Project, flaky, right, wrong

from spec_ledger.judging.failures import Failure, load_failures, update_failures


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def assert_failing(project, runner=None):
    report = project.report(runner)
    assert [status.headline for status in report.clauses] == ["failing"]
    assert report.exit_code != 0


def failed_names(project):
    return [name for entry in project.recorded() for name in entry["failed"]]


def test_check_failure_is_written_with_what_it_was_checked_against(project):
    project.check(wrong())

    (entry,) = project.recorded()
    assert (entry["clause"], entry["kind"], entry["result"], entry["failed"]) == ("c1", "examples", "fail", ["e1"])
    assert entry["code_hash"] == "1" * 64
    for key in ("binding_hash", "check_hash", "env_hash", "oracle_version", "recorded_at"):
        assert entry[key]


def test_report_failure_stays_after_code_and_records_change(project):
    project.check(wrong())

    project.write(examples=DEMO_EXAMPLE.replace("144.00", "145.00"))

    assert_failing(project, right(code=CODE_2))  # O3.6


def test_report_failure_survives_deleted_state_and_a_fresh_copy(project, tmp_path):
    project.check(wrong())
    shutil.rmtree(project.root / ".spec-ledger")
    assert_failing(project)  # O3.7

    clone = Project(tmp_path / "clone")
    for name in ("pricing.md", "pricing.ledger.yaml", "pricing.failures.yaml"):
        shutil.copy(project.root / name, clone.root / name)

    assert_failing(clone)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("failures: [", id="not-yaml"),
        pytest.param("version: 2\nfailures: []\n", id="unknown-version"),
        pytest.param("version: 1\nfailures:\n  - clause: c1\n", id="missing-fields"),
        pytest.param("version: 1\nfailure: []\n", id="unknown-key"),
        pytest.param("", id="empty"),
    ],
)
def test_check_damaged_failures_file_is_a_record_error_and_is_not_overwritten(project, content):
    project.failures.write_text(content, encoding="utf-8")

    (check,) = project.check(right())

    assert check.result == "record_error"  # O3.8
    assert_failing(project)
    assert project.failures.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("remaining", ["", SECOND_EXAMPLE], ids=["no-others", "others-left"])
def test_check_deleting_a_failing_example_does_not_clear_it(project, remaining):
    project.write(examples=DEMO_EXAMPLE + remaining)
    project.check(wrong())

    project.write(examples=remaining)
    project.check(right())

    assert_failing(project)  # O3.9
    (entry,) = project.recorded()
    assert "e1" in entry["deleted"]


def test_check_same_id_added_again_after_deletion_does_not_clear_it(project):
    project.check(wrong())
    project.write(examples=SECOND_EXAMPLE)
    project.check(right())

    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE)
    project.check(right())

    assert_failing(project)
    assert "e1" in failed_names(project)


def test_check_edited_example_that_now_passes_clears_without_confirmation(project):
    project.write(examples=DEMO_EXAMPLE.replace("144.00", "140.00").replace("56.00", "61.00"))
    project.check(right())
    assert failed_names(project) == ["e1"]

    project.write()
    project.check(right())

    assert failed_names(project) == []  # O3.10
    assert project.status().headline == "example_verified"


def test_check_changed_binding_that_passes_does_not_clear(project):
    project.check(wrong())

    project.write(binding=DEMO_BINDING.replace("max: 10000", "max: 20000"))
    project.check(right())

    assert_failing(project)  # O3.11
    assert failed_names(project) == ["e1"]


def test_check_run_started_before_the_failure_was_recorded_clears_nothing(project):
    overlapping = right(before_reply=lambda: project.check(wrong()))

    project.check(overlapping)

    assert failed_names(project) == ["e1"]  # O3.12


def test_check_source_changed_clause_clears_nothing(project):
    project.check(wrong())

    project.spec.write_text("# Pricing\n\nGold members get 15% off.\n", encoding="utf-8")
    project.check(right())

    assert failed_names(project) == ["e1"]


def test_check_flaky_failure_needs_twenty_passing_runs_in_a_row(project):
    project.check(flaky())

    for _ in range(19):
        project.check(right())
    assert failed_names(project) == ["e1"]  # O3.13
    project.check(wrong())

    for _ in range(19):
        project.check(right())
    assert failed_names(project) == ["e1"]
    project.check(right())

    assert failed_names(project) == []


def entry(clause):
    return Failure(
        clause=clause, kind="examples", result="fail", failed=("e1",), deleted=(), flaky=(),
        detail="", binding_hash="b", code_hash="c", check_hash="k", env_hash="v",
        oracle_version="1", recorded_at="2026-12-04T00:00:00+00:00",
    )  # fmt: skip


def test_update_failures_overlapping_writers_keep_both_entries(tmp_path):
    path = tmp_path / "pricing.failures.yaml"
    first_is_writing, release_first = threading.Event(), threading.Event()

    def add_slowly(entries):
        first_is_writing.set()
        release_first.wait(timeout=5)
        return (*entries, entry("c1"))

    first = threading.Thread(target=update_failures, args=(path, add_slowly))
    second = threading.Thread(target=update_failures, args=(path, lambda entries: (*entries, entry("c2"))))
    first.start()
    assert first_is_writing.wait(timeout=5)
    second.start()
    second.join(timeout=0.5)
    release_first.set()
    first.join(timeout=5)
    second.join(timeout=5)

    assert sorted(failure.clause for failure in load_failures(path)) == ["c1", "c2"]  # O3.14


def drop_from_configuration(project):
    (project.root / "other.md").write_text("Other.\n", encoding="utf-8")
    (project.root / "spec-ledger.yaml").write_text("specs: [other.md]\nsource_roots: [src]\n", encoding="utf-8")


@pytest.mark.parametrize(
    "remove",
    [
        pytest.param(lambda p: p.write(clause=False), id="clause"),
        pytest.param(lambda p: p.ledger.unlink(), id="ledger"),
        pytest.param(drop_from_configuration, id="dropped-from-configuration"),
    ],
)
def test_report_removed_clause_with_a_failure_is_listed_and_exits_non_zero(project, remove):
    project.check(wrong())

    remove(project)

    report = project.report()  # O3.15
    assert [(failure.clause, failure.failed) for failure in report.removed] == [("c1", ("e1",))]
    assert report.exit_code != 0


def test_check_that_cannot_start_leaves_the_name(project):
    project.check(wrong())

    project.check(right(environment=None))

    assert failed_names(project) == ["e1"]  # O3.16
    assert_failing(project, right(environment=None))
