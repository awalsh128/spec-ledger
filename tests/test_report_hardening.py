"""Cases found in review of M3, beyond the owner-approved oracle tests."""

import datetime
import random
import subprocess

import pytest
from support import DEMO_EXAMPLE, RIGHT_REPLY, HashedRunner, Project, right, wrong

from spec_ledger.checks import check_project
from spec_ledger.config import load_config
from spec_ledger.docker_runner import DockerRunner
from spec_ledger.failures import FailuresError, load_failures
from spec_ledger.runner import RunnerOutput


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def duplicated_entry(text):
    head, _, entry = text.partition("failures:\n")
    return f"{head}failures:\n{entry}{entry}"


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(duplicated_entry, id="two-entries-for-one-clause"),
        pytest.param(lambda text: "version: 1\nfailures:\n", id="entries-lost"),
        pytest.param(lambda text: "version: 1\nfailures: {}\n", id="mapping"),
        pytest.param(lambda text: text + "failures: []\n", id="duplicate-key"),
    ],
)
def test_load_failures_merge_damage_is_an_error_not_fewer_failures(project, damage):
    project.check(wrong())
    project.failures.write_text(damage(project.failures.read_text()), encoding="utf-8")

    with pytest.raises(FailuresError):
        load_failures(project.failures)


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


class SometimesBroken(HashedRunner):
    """The first run answers, the second dies."""

    def run(self, requests, seeds):
        output = super().run(requests, seeds)
        if len(self.seeds) == 2:
            return RunnerOutput((), "exited with status 1")
        return output


def test_check_intermittent_error_needs_twenty_passing_runs(project):
    project.check(SometimesBroken(RIGHT_REPLY))

    project.check(right())

    (entry,) = load_failures(project.failures)
    assert (entry.result, entry.failed, entry.flaky) == ("error", ("e1",), ("e1",))


def test_check_one_spec_that_cannot_be_recorded_does_not_stop_the_next(project):
    (project.root / "bad.md").write_text("Rule.\n", encoding="utf-8")
    (project.root / "bad.ledger.yaml").write_text("version: [", encoding="utf-8")
    (project.root / "spec-ledger.yaml").write_text(
        "specs: [bad.md, pricing.md]\nsource_roots: [src]\n", encoding="utf-8"
    )

    bad, pricing = check_project(project.root, runner=wrong())

    assert (bad.spec, bad.result) == ("bad.md", "record_error")
    assert (pricing.spec, pricing.result) == ("pricing.md", "fail")
    assert load_failures(project.failures)


def test_check_unwritable_state_is_reported_and_keeps_the_failure(project):
    (project.root / ".spec-ledger").write_text("a file where the directory should be", encoding="utf-8")

    checks = project.check(wrong())

    assert [check.result for check in checks] == ["fail", "record_error"]
    assert load_failures(project.failures)


@pytest.mark.parametrize("limit", ["case_seconds: 9", "process_seconds: 99", "memory_mb: 1024"])
def test_environment_hash_changed_run_limit_changes_it(project, monkeypatch, limit):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"sha256:1\n"))

    def environment_hash():
        with DockerRunner(project.root, load_config(project.root)) as runner:
            return runner.environment_hash()

    before = environment_hash()
    config = project.root / "spec-ledger.yaml"
    config.write_text(config.read_text() + f"limits: {{ {limit} }}\n", encoding="utf-8")

    assert environment_hash() != before


NOON = datetime.datetime(2026, 1, 2, 12, tzinfo=datetime.UTC)


def test_check_project_given_a_clock_records_its_time(project):
    project.check(wrong(), clock=lambda: NOON)

    (entry,) = load_failures(project.failures)
    assert entry.recorded_at == NOON.isoformat()


def test_check_project_given_a_seeded_random_source_draws_the_same_seeds(tmp_path):
    runners = (right(), right())

    for number, runner in enumerate(runners):
        Project(tmp_path / str(number)).check(runner, rng=random.Random(7))

    assert runners[0].seeds == runners[1].seeds


def test_report_fresh_given_a_clock_counts_what_that_run_recorded(project):
    report = project.report(fresh=True, clock=lambda: NOON)

    assert report.clauses[0].headline == "example_verified"
