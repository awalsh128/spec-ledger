"""Change a file the tool writes without losing what another writer put there."""

import fcntl
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

STATE_DIR = ".spec-ledger"


def state_dir(root: Path) -> Path:
    """The disposable state directory, made if need be and ignored by git."""
    directory = root / STATE_DIR
    directory.mkdir(exist_ok=True)
    (directory / ".gitignore").write_text("*\n", encoding="utf-8")
    return directory


@contextmanager
def locked(directory: Path) -> Iterator[None]:
    """An exclusive lock on the directory itself, so no lock file appears beside the records."""
    handle = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def read_state(root: Path, name: str) -> dict:
    """What a JSON file in the state directory holds. Empty when it is missing or cannot be read."""
    try:
        found = json.loads((root / STATE_DIR / name).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


@contextmanager
def changing_state(root: Path, name: str) -> Iterator[dict]:
    """What `read_state` gives, written back when the block ends without an error. No other writer gets in
    between."""
    directory = state_dir(root)
    with locked(directory):
        found = read_state(root, name)
        yield found
        replace_file(directory / name, json.dumps(found, indent=1, default=str))


def replace_file(path: Path, content: str) -> None:
    """Write the whole file in one step, so a reader never sees part of it."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(content)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
