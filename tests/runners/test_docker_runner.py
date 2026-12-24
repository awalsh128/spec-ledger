"""The container runner, with the process faked."""

import io
import subprocess

import pytest

from spec_ledger.config import load_config
from spec_ledger.runners.docker_runner import OUTPUT_LIMIT, STARTED, DockerRunner
from spec_ledger.runners.runner import CannotStart, Seeds
from support import Project

LIMIT = 100


class FakeProcess:
    def __init__(self, stdout):
        self.stdin, self.stdout, self.stderr = io.BytesIO(), io.BytesIO(stdout), io.BytesIO()

    def kill(self):
        pass

    def wait(self):
        return 0


@pytest.mark.parametrize(
    ("size", "stopped"), [(LIMIT - 1, False), (LIMIT, False), (LIMIT + 1, True)], ids=["below", "at", "above"]
)
def test_run_output_longer_than_the_cap_stops_the_run(tmp_path, monkeypatch, size, stopped):
    (tmp_path / "src").mkdir()
    (tmp_path / "a.md").write_text("A.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [a.md]\nsource_roots: [src]\n", encoding="utf-8")
    output = f"{STARTED}\n".encode().ljust(size, b"x")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: FakeProcess(output))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"", b""))

    with DockerRunner(tmp_path, load_config(tmp_path), output_limit=LIMIT) as runner:
        found = runner.run(["{}"], Seeds(random=1, hash=1))

    assert (found.failure == "the process wrote too much output") is stopped


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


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


def test_output_limit_shipped_value():
    assert OUTPUT_LIMIT == 8 * 1024 * 1024


def count_docker_calls(monkeypatch, status):
    calls = []

    def run(command, **options):
        calls.append(command)
        return subprocess.CompletedProcess(command, status, b"sha256:1\n", b"no such image")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_environment_hash_read_twice_asks_docker_once(project, monkeypatch):
    calls = count_docker_calls(monkeypatch, status=0)

    with DockerRunner(project.root, load_config(project.root)) as runner:
        hashes = {runner.environment_hash(), runner.environment_hash()}

    assert len(hashes) == 1
    assert len(calls) == 1


def test_environment_hash_that_failed_is_not_asked_for_again(project, monkeypatch):
    calls = count_docker_calls(monkeypatch, status=1)

    with DockerRunner(project.root, load_config(project.root)) as runner:
        for _ in range(2):
            with pytest.raises(CannotStart, match="no such image"):
                runner.environment_hash()

    assert len(calls) == 1
