import shutil
from pathlib import Path

import pytest

from spec_ledger.docker_runner import dependency_lines
from spec_ledger.runner import CannotStart

REPOSITORY = Path(__file__).parent.parent


def test_dependency_lines_uv_lock_gives_the_locked_runtime_versions(tmp_path):
    # This repository's own lock file is a real one that needs no network to export.
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copy(REPOSITORY / name, tmp_path / name)
    (tmp_path / "requirements.txt").write_text("ignored-when-locked\n", encoding="utf-8")

    lines = dependency_lines(tmp_path)

    assert any(line.startswith("markdown-it-py==") for line in lines)
    assert not any(line.startswith(("pytest==", "ignored")) for line in lines)


def test_dependency_lines_without_a_lock_reads_requirements_and_pyproject(tmp_path):
    (tmp_path / "requirements.txt").write_text("# comment\nalpha>=1\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["beta"]\n', encoding="utf-8")

    assert dependency_lines(tmp_path) == ["alpha>=1", "beta"]


def test_dependency_lines_unreadable_lock_cannot_start(tmp_path):
    (tmp_path / "uv.lock").write_text("not toml [", encoding="utf-8")

    with pytest.raises(CannotStart):
        dependency_lines(tmp_path)
