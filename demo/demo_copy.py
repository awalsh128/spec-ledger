"""The demo projects, and the throwaway copies their steps write into."""

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

from spec_ledger.config import CONFIG_NAME

FOLDER = Path(__file__).resolve().parent
# Under .git, so that the copy shows nothing its project does not hold.
MARKER = Path(".git", "spec-ledger-demo")


class Demo(NamedTuple):
    """One demo: the README that walks it and the project its steps work on."""

    readme: Path
    project: Path
    writes_config: bool  # a step writes the configuration, so the copy starts without it


DEMOS = {
    "shipping": Demo(FOLDER / "README.md", FOLDER / "project", writes_config=False),
    "life": Demo(FOLDER / "life" / "README.md", FOLDER / "project", writes_config=False),
    "tour": Demo(FOLDER / "tour" / "README.md", FOLDER / "tour" / "project", writes_config=False),
    **{
        name: Demo(FOLDER / name / "README.md", FOLDER / name / "project", writes_config=True)
        for name in ("kiro", "spec-kit", "openspec")
    },
}


def new_copy(name: str) -> Path:
    """A new temporary folder holding the demo's project as a git repository with one commit."""
    demo = DEMOS[name]
    root = Path(tempfile.mkdtemp(prefix=f"spec-ledger-demo-{name}-"))
    shutil.copytree(demo.project, root, dirs_exist_ok=True)
    if demo.writes_config:
        # The project keeps its file: without one, this repository's own check would claim the demo's ledger.
        (root / CONFIG_NAME).unlink()
    _git(root, "init", "--quiet")
    # The copy's own identity and settings, so the reader's global git configuration cannot stop a commit.
    _git(root, "config", "user.name", "Demo")
    _git(root, "config", "user.email", "demo@example.com")
    _git(root, "config", "commit.gpgsign", "false")
    _git(root, "config", "core.hooksPath", "/dev/null")
    _git(root, "add", "--all")
    _git(root, "commit", "--quiet", "--message", "The demo project")
    (root / MARKER).write_text(name, encoding="utf-8")
    return root


def demo_of(root: Path) -> str | None:
    """The name of the demo this folder is a copy of, or None for any other folder."""
    try:
        name = (root / MARKER).read_text(encoding="utf-8")
    except OSError:
        return None
    return name if name in DEMOS else None


def _git(root: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(root), *arguments], check=True)
