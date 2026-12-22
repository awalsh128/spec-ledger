"""The editor configurations under editors/, loaded from the repository by the editors themselves.

Each test starts the real editor headless with the file a user would load, opens a spec in a copy of a small
project, edits a clause and expects the server's re-accepting warning. The editor binaries come from the
SPEC_LEDGER_NVIM and SPEC_LEDGER_EMACS environment variables, else the PATH; a missing editor skips its test,
and CI fails a skip.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "editor_project"
NEOVIM_CONFIG = REPO / "editors" / "neovim" / "spec-ledger.lua"
EMACS_CONFIG = REPO / "editors" / "emacs" / "spec-ledger.el"
SMOKE = REPO / "tests" / "editors"
TIMEOUT_SECONDS = 120
# Line 2 from 0 is the clause; Emacs puts the source and code before the message.
WARNING = re.compile(
    r"^2: (spec-ledger \[c1\]: )?c1: this edit will need re-accepting; it is unchecked now$", re.MULTILINE
)


def editor(variable, name):
    found = os.environ.get(variable) or shutil.which(name)
    if not found:
        pytest.skip(f"{name} is not installed (set {variable} to its path)")
    return found


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    shutil.copytree(FIXTURE, root)
    return root


@pytest.fixture
def environment(tmp_path):
    """The test's own spec-ledger first on the PATH, and empty editor homes so no user config loads."""
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = Path(sys.executable).parent
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
    }


def test_neovim_config_attaches_the_server_and_shows_the_re_accepting_warning(project, environment):
    nvim = editor("SPEC_LEDGER_NVIM", "nvim")
    command = [
        nvim,
        "--headless",
        "-u",
        str(NEOVIM_CONFIG),
        "pricing.md",
        "-c",
        f"luafile {SMOKE / 'nvim_smoke.lua'}",
    ]

    finished = subprocess.run(
        command, cwd=project, env=environment, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
    )

    assert finished.returncode == 0, finished.stderr
    assert WARNING.search(finished.stdout), finished.stdout


def test_emacs_config_starts_eglot_and_shows_the_re_accepting_warning(project, environment):
    emacs = editor("SPEC_LEDGER_EMACS", "emacs")
    command = [
        emacs, "--batch", "--no-site-file",
        "-l", str(EMACS_CONFIG),
        "-l", str(SMOKE / "emacs_smoke.el"),
        "--eval", f'(spec-ledger-smoke "{project / "pricing.md"}")',
    ]  # fmt: skip

    finished = subprocess.run(
        command, cwd=project, env=environment, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
    )

    assert finished.returncode == 0, finished.stderr
    assert WARNING.search(finished.stdout), finished.stdout
