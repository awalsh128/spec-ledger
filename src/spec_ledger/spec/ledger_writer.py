"""Write to a ledger file without disturbing what a person wrote there.

The whole change is one replace of the file. Comments and order are kept, and the write is refused if
any value other than the intended ones would come out different, or the file changed since it was read.
"""

import copy
import io
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML, YAMLError

from spec_ledger.judging.failures import failures_path, load_failures
from spec_ledger.spec.ledger import FORMAT_VERSION, Ledger, LedgerError, load_ledger
from spec_ledger.spec.records import record_errors
from spec_ledger.store import locked, replace_file


def edit_ledger(
    path: Path,
    change: Callable[[dict], None],
    read: str | None = None,
) -> None:
    """Apply `change` to the document; a missing file starts as an empty ledger.

    `change` is applied twice, to the document that is written and to a plain reading of the old one,
    and the two must then read the same. `read` is the text the caller decided the change from.
    """
    with locked(path.parent):
        before = _text_of(path)
        if read is not None and before != read:
            raise LedgerError(f"{path}: changed since it was read; try again")
        windows = path.exists() and b"\r\n" in path.read_bytes()
        text = before if before is not None else f"version: {FORMAT_VERSION}\n"
        written = _changed_text(path, before, text, change)
        if _text_of(path) != before:
            raise LedgerError(f"{path}: changed while it was being written; try again")
        replace_file(path, written.replace("\n", "\r\n") if windows else written)


@contextmanager
def ledger_copy(path: Path, read: str) -> Iterator[Path]:
    """A throwaway copy of the ledger at `path`, holding the text `read`, to try a change on."""
    with tempfile.TemporaryDirectory() as folder:
        copy_path = Path(folder) / path.name
        copy_path.write_text(read, encoding="utf-8")
        yield copy_path


def errors_after(path: Path, change: Callable[[dict], None]) -> list[str]:
    """Applies `change` to the ledger, a copy, and gives the record errors it then has. Raises ValueError when
    the changed ledger cannot be written or loaded."""
    try:
        edit_ledger(path, change)
        return record_errors(load_ledger(path))
    except LedgerError as error:
        raise ValueError(str(error)) from error


def _changed_text(
    path: Path,
    before: str | None,
    text: str,
    change: Callable[[dict], None],
) -> str:
    """`text` with the change applied. Raises LedgerError when more than the change would differ."""
    writer = YAML()
    writer.preserve_quotes = True
    writer.allow_unicode = True
    writer.width = 100_000
    writer.indent(mapping=2, sequence=4, offset=2)
    try:
        if before is not None:
            load_ledger(path)
        document = writer.load(text)
        expected = _plain(text)
    except YAMLError as error:
        raise LedgerError(f"{path}: not valid YAML: {error}") from error

    change(document)
    change(expected)
    output = io.StringIO()
    writer.dump(document, output)
    written = _as_it_was(text, output.getvalue())
    if _plain(written) != _as_text(copy.deepcopy(expected)):
        raise LedgerError(
            f"{path}: writing would change other values; edit the file by hand",
        )
    if _comments(written) < _comments(text):
        raise LedgerError(
            f"{path}: writing would lose a comment; edit the file by hand",
        )
    return written


def _text_of(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.exists() else None


def _comments(text: str) -> Counter:
    """Each comment, however it moved. A `#` inside a value is counted on both sides alike."""
    return Counter(line[line.index("#") :].rstrip() for line in text.splitlines() if "#" in line)


def append(document: dict, section: str, record: dict) -> None:
    """Add a record to a section of the document, which need not exist yet."""
    if section not in document:
        document[section] = []
    document[section].append(copy.deepcopy(record))


def next_id(prefix: str, root: Path, spec: str, ledger: Ledger | None) -> str:
    """The id for a new record: `prefix` and one more than the highest number in use. In use is every record's
    id, every clause a record names, and every name a recorded failure holds, so none of those is given again.
    Raises FailuresError when the failures file cannot be read."""
    used = set()
    if ledger:
        named = (*ledger.examples, *ledger.invariants, *ledger.decisions)
        used = {record.id for record in (*ledger.clauses, *named)} | {record.clause for record in named}
    for entry in load_failures(failures_path(root, spec)):
        used |= {entry.clause, *entry.failed, *entry.deleted}
    numbers = [each.removeprefix(prefix) for each in used if each.startswith(prefix)]
    return f"{prefix}{max((int(number) for number in numbers if number.isdecimal()), default=0) + 1}"


def _as_it_was(before: str, after: str) -> str:
    """The writer closes up `{ a }`; give each line that differs only so its old spelling back."""
    old = {_closed_up(line): line for line in before.splitlines()}
    return "".join(f"{old.get(_closed_up(line), line)}\n" for line in after.splitlines())


def _closed_up(line: str) -> str:
    for opened, closed in (("{ ", "{"), (" }", "}"), ("[ ", "["), (" ]", "]")):
        line = line.replace(opened, closed)
    return line


def _plain(text: str) -> Any:
    return YAML(typ="base", pure=True).load(text)


def _as_text(value: object) -> object:
    """New values as a plain reading gives them back: every scalar as text."""
    if isinstance(value, dict):
        return {key: _as_text(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_as_text(item) for item in value]
    if isinstance(value, bool):
        return "true" if value else "false"
    return value if isinstance(value, str) else str(value)
