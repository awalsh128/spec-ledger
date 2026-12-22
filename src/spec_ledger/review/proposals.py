"""Blocks of a spec waiting to be accepted as clauses. Only accepted ones become records."""

import json
from pathlib import Path

from spec_ledger.judging.failures import failures_path, load_failures
from spec_ledger.spec.ledger import Ledger, ledger_path, load_ledger
from spec_ledger.spec.ledger_writer import append, edit_ledger
from spec_ledger.spec.reader import ProposedClause, ensure_readable, match_reading, read_spec
from spec_ledger.store import STATE_DIR, locked, replace_file, state_dir


def proposed(root: Path, spec: str) -> list[ProposedClause]:
    """Blocks that no clause stands for and the person has not discarded."""
    ensure_readable(root, spec)
    reading = read_spec((root / spec).read_text(encoding="utf-8"))
    path = ledger_path(root, spec)
    clauses = load_ledger(path).clauses if path.exists() else ()
    matches = match_reading(clauses, reading)
    taken = [block for _, block in matches]
    discarded = set(_discarded(root).get(spec, []))
    return [block for block in reading.clauses if block not in taken and block.hash not in discarded]


def accept_proposal(root: Path, spec: str, digest: str, text: str = "") -> str:
    """Record the block as a clause, in the person's words if they gave some. Returns its id."""
    block = next((b for b in proposed(root, spec) if b.hash == digest), None)
    if block is None:
        raise ValueError("that block is no longer proposed")
    path = ledger_path(root, spec)
    read = path.read_text(encoding="utf-8") if path.exists() else None
    clause_id = _new_id(root, spec, load_ledger(path) if path.exists() else None)
    anchor = {"file": Path(spec).name, "headings": list(block.headings), "hash": block.hash}
    # A browser sends a textarea's line breaks as CRLF;
    # a multi-line clause, such as an OpenSpec scenario, keeps LF.
    written = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    record = {"id": clause_id, "text": written or block.text, "anchor": anchor}
    edit_ledger(path, lambda document: append(document, "clauses", record), read)
    return clause_id


def discard_proposal(root: Path, spec: str, digest: str) -> None:
    """Remembered in the disposable state, so deleting that proposes the block again."""
    _remember(root, spec, [digest])


def discard_proposals(root: Path, spec: str, digests: list[str]) -> None:
    """Discard several blocks at once, as `discard_proposal` does. A digest that no longer names a proposed
    block, such as one accepted from another tab since the page was drawn, is left out."""
    listed = {block.hash for block in proposed(root, spec)}
    _remember(root, spec, [digest for digest in digests if digest in listed])


def _remember(root: Path, spec: str, digests: list[str]) -> None:
    directory = state_dir(root)
    with locked(directory):
        found = _discarded(root)
        found[spec] = sorted({*found.get(spec, []), *digests})
        replace_file(directory / "discarded.json", json.dumps(found))


def _discarded(root: Path) -> dict:
    try:
        found = json.loads((root / STATE_DIR / "discarded.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _new_id(root: Path, spec: str, ledger: Ledger | None) -> str:
    """Never one a record or a recorded failure has held."""
    used = {clause.id for clause in ledger.clauses} if ledger else set()
    if ledger:
        used |= {r.clause for r in (*ledger.examples, *ledger.invariants, *ledger.decisions)}
    used |= {entry.clause for entry in load_failures(failures_path(root, spec))}
    number = 1
    while f"c{number}" in used:
        number += 1
    return f"c{number}"
