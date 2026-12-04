"""Blocks of a spec waiting to be accepted as clauses. Only accepted ones become records."""

import json
from pathlib import Path

from spec_ledger.checks import failures_path, ledger_path
from spec_ledger.evidence import STATE_DIR
from spec_ledger.failures import load_failures
from spec_ledger.ledger import Ledger, load_ledger
from spec_ledger.ledger_writer import append, edit_ledger
from spec_ledger.reader import ProposedClause, anchor_matches, read_spec
from spec_ledger.store import locked, replace_file


def proposed(root: Path, spec: str) -> list[ProposedClause]:
    """Blocks that no clause stands for and the person has not discarded."""
    reading = read_spec((root / spec).read_text(encoding="utf-8"))
    path = ledger_path(root, spec)
    clauses = load_ledger(path).clauses if path.exists() else ()
    matches = anchor_matches([(c.anchor.headings, c.anchor.hash) for c in clauses], reading)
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
    record = {"id": clause_id, "text": text.strip() or block.text, "anchor": anchor}
    edit_ledger(path, lambda document: append(document, "clauses", record), read)
    return clause_id


def discard_proposal(root: Path, spec: str, digest: str) -> None:
    """Remembered in the disposable state, so deleting that proposes the block again."""
    directory = root / STATE_DIR
    directory.mkdir(exist_ok=True)
    (directory / ".gitignore").write_text("*\n", encoding="utf-8")
    with locked(directory):
        found = _discarded(root)
        found[spec] = sorted({*found.get(spec, []), digest})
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
