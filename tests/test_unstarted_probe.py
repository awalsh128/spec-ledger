"""What `report` says when no check can run: it asks cheaply, and only where a check would have run."""

import stat

import pytest
from support import Project, right

from spec_ledger.judging.report import report_project
from spec_ledger.runners.runner import CannotStart


class DockerDown:
    """Stands for a daemon that cannot be reached. Asking for the environment is what builds an image."""

    def __init__(self):
        self.runner = right()
        self.run_root = self.runner.run_root
        self.source_modules = self.runner.source_modules
        self.code_hash = self.runner.code_hash

    def environment_hash(self):
        raise CannotStart("Docker is not available")


class AsksTheDaemonOnly(DockerDown):
    """Offers the cheap question, and fails the test if the environment is asked for."""

    def __init__(self, reason):
        super().__init__()
        self.reason = reason

    def unavailable(self):
        return self.reason

    def environment_hash(self):
        raise AssertionError("report asked for the environment, which builds an image")


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def test_report_ledger_with_no_accepted_clause_shows_one_unchecked_line_and_exits_zero(project):
    project.ledger.write_text("version: 1\n", encoding="utf-8")

    report = report_project(project.root, runner=right())

    (status,) = report.clauses
    assert (status.spec, status.headline) == ("pricing.md", "unchecked")
    assert "no accepted clauses" in status.line
    assert report.exit_code == 0


def test_report_ledger_with_a_clause_shows_no_line_for_the_spec_itself(project):
    report = report_project(project.root, runner=right())

    assert [status.clause for status in report.clauses] == ["c1"]


def test_report_docker_down_and_binding_not_confirmed_exits_zero(project):
    text = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text("".join(line for line in text.splitlines(True) if "confirmed:" not in line))

    report = report_project(project.root, runner=DockerDown())

    assert report.exit_code == 0


def test_report_docker_down_and_nothing_to_check_exits_zero(project):
    project.write(examples="")

    report = report_project(project.root, runner=DockerDown())

    assert report.exit_code == 0


def test_report_docker_down_and_a_confirmed_binding_with_an_example_exits_non_zero(project):
    report = report_project(project.root, runner=DockerDown())

    assert report.exit_code != 0
    assert any("Docker is not available" in error for error in report.errors)


def test_report_runner_that_offers_the_cheap_question_is_asked_only_that(project):
    report = report_project(project.root, runner=AsksTheDaemonOnly("daemon down"))

    assert report.exit_code != 0
    assert any("daemon down" in error for error in report.errors)


def test_report_runner_whose_daemon_answers_exits_zero_without_asking_for_the_environment(project):
    report = report_project(project.root, runner=AsksTheDaemonOnly(None))

    assert report.exit_code == 0


def fake_docker(directory, exit_code=0):
    """A `docker` that records its arguments and answers with `exit_code`."""
    directory.mkdir()
    log = directory / "calls.log"
    script = directory / "docker"
    script.write_text(f'#!/bin/sh\necho "$@" >> {log}\nexit {exit_code}\n', encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return log


def test_report_real_docker_runner_with_a_reachable_daemon_builds_nothing(project, tmp_path, monkeypatch):
    log = fake_docker(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))

    report = report_project(project.root)

    assert report.exit_code == 0
    assert "build" not in log.read_text(encoding="utf-8")


def test_report_real_docker_runner_with_no_docker_exits_non_zero_and_says_so(project, tmp_path, monkeypatch):
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    report = report_project(project.root)

    assert report.exit_code != 0
    assert any("Docker cannot be run" in error for error in report.errors)
