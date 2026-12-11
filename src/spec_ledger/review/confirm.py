"""What only the person's confirmation may change. The review page calls these; no command does."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from spec_ledger.config import ConfigError, load_config
from spec_ledger.judging.judge import binding_hash
from spec_ledger.judging.failures import Failure, failures_path, update_failures
from spec_ledger.spec.ledger import Binding, Ledger, ledger_path, load_ledger
from spec_ledger.spec.ledger_writer import edit_ledger
from spec_ledger.spec.moves import stray_failures_target
from spec_ledger.ambiguity.questions import decisions_at_stake
from spec_ledger.spec.reader import SOURCE_CHANGED, ensure_readable, match_clauses
from spec_ledger.spec.records import binding_of, clause_by_id, record_errors, stale_examples
from spec_ledger.spec.values import ValueType, bounds, parse_value

def confirm_removed_check(root: Path, spec: str, clause: str, name: str) -> None:
    """The person meant this deleted check to go (Q-31, Q-32). Raises ValueError for any other name, and for
    an example a stale pick still has in the ledger (Q-184)."""
    ensure_readable(root, spec)
    path = ledger_path(root, spec)
    if path.exists() and name in {e.id for e in stale_examples(load_ledger(path), {clause})}:
        raise ValueError(f"{name} is a stale pick's example, still in the ledger")

    def change(entries: tuple[Failure, ...]) -> tuple[Failure, ...]:
        if not any(e.clause == clause and name in e.deleted for e in entries):
            raise ValueError(f"{name} is not a check seen deleted from {clause}")
        kept = (_without(e, name) if e.clause == clause and name in e.deleted else e for e in entries)
        return tuple(e for e in kept if e.failed)

    update_failures(failures_path(root, spec), change)


def confirm_removed_clause(root: Path, spec: str, clause: str) -> None:
    """The person meant a removed or orphaned clause to go, with its failure (Q-33, Q-42). Raises ValueError
    while the failures file is one a rename left behind: the clause did not go, it moved (D-206)."""
    ensure_readable(root, spec, allow_missing=True)
    if (moved_to := _moved_failures(root, spec)) is not None:
        left = failures_path(root, spec).relative_to(root).as_posix()
        target = moved_to.relative_to(root).as_posix()
        raise ValueError(f"{left} was left behind when its spec moved: git mv {left} {target}")
    path = ledger_path(root, spec)
    if path.exists():
        ledger = load_ledger(path)
        position = next((n for n, c in enumerate(ledger.clauses) if c.id == clause), None)
        if position is not None and not _is_orphaned(root, spec, ledger, position):
            raise ValueError(f"{clause} is still in the ledger and the spec")

    update_failures(
        failures_path(root, spec), lambda entries: tuple(e for e in entries if e.clause != clause)
    )


def _moved_failures(root: Path, spec: str) -> Path | None:
    """Where the spec's failures file moved to, or None. A configuration that cannot load names no spec it
    could have moved to; it is reported where it is read."""
    try:
        specs = load_config(root).specs
    except ConfigError:
        return None
    return stray_failures_target(root, spec, specs)


def confirm_binding(root: Path, spec: str, clause: str, seen: str | None = None) -> None:
    """Accept the binding as written. A recorded failure still needs a pass to clear (Q-41)."""
    ensure_readable(root, spec)
    path = ledger_path(root, spec)
    ledger = load_ledger(path)
    found = clause_by_id(ledger, clause)
    binding = binding_of(ledger, found) if found else None
    if binding is None:
        raise ValueError(f"{clause} has no binding")
    digest = binding_hash(binding)
    if seen is not None and seen != digest:
        raise ValueError("the binding is no longer the one shown; look again")
    holder = found.binding if isinstance(found.binding, str) else clause

    if binding.confirmed != digest:

        def mark(document: dict) -> None:
            _clause_in(document, holder)["binding"]["confirmed"] = digest

        edit_ledger(path, mark)

    update_failures(
        failures_path(root, spec),
        lambda entries: tuple(
            replace(e, binding_hash=digest, replay=_still_fitting(e.replay, binding))
            if e.clause == clause
            else e
            for e in entries
        ),
    )


def confirm_text(
    root: Path, spec: str, clauses: Sequence[str], keep: Sequence[str] = (), seen: dict | None = None
) -> None:
    """Accept the spec's new text for these clauses. Earlier passes become out of date, and a decision at stake
    but not named in `keep` stops counting or silencing (Q-77, Q-166, Q-172, Q-174). Raises ValueError
    for a clause whose text did not change, or a spec that cannot be read."""
    ensure_readable(root, spec)
    path = ledger_path(root, spec)
    ledger = load_ledger(path)
    matches = match_clauses(root, spec, ledger.clauses)
    changed = {}
    for clause_id in clauses:
        position = next((n for n, c in enumerate(ledger.clauses) if c.id == clause_id), None)
        if position is None or matches[position][0] != SOURCE_CHANGED:
            raise ValueError(f"{clause_id} has no changed text to confirm")
        changed[clause_id] = matches[position][1]
        if seen is not None and seen.get(clause_id) != changed[clause_id].hash:
            raise ValueError(f"the text of {clause_id} is no longer the one shown; look again")

    at_stake = {decision.id for decision in decisions_at_stake(ledger, changed)}
    _refuse_conflicting_ticks(ledger, at_stake.intersection(keep))

    def accept(document: dict) -> None:
        for clause_id, block in changed.items():
            record = _clause_in(document, clause_id)
            record["text"] = block.text
            record["anchor"]["headings"] = list(block.headings)
            record["anchor"]["hash"] = block.hash
        for decision in document.get("decisions", []):
            if decision["id"] not in at_stake:
                continue
            if decision["id"] not in keep:
                decision["stale"] = "true"
            elif "stale" in decision:
                del decision["stale"]

    edit_ledger(path, accept)


def _refuse_conflicting_ticks(ledger: Ledger, ticked: set[str]) -> None:
    """A stale pick's example was not checked for contradictions or format, so ticking it again could write
    a ledger the page cannot repair."""
    revived = tuple(
        replace(d, fields={k: v for k, v in d.fields.items() if k != "stale"}) if d.id in ticked else d
        for d in ledger.decisions
    )
    new = set(record_errors(replace(ledger, decisions=revived))) - set(record_errors(ledger))
    if new:
        raise ValueError(f"these ticks would leave record errors: {'; '.join(sorted(new))}")


def _is_orphaned(root: Path, spec: str, ledger: Ledger, position: int) -> bool:
    try:
        state, _ = match_clauses(root, spec, ledger.clauses)[position]
    except FileNotFoundError:
        return True  # the spec is gone, and with it the clause; an unreadable one was refused above
    return state == "orphaned"


def _clause_in(document: dict, clause_id: str) -> dict:
    return next(c for c in document["clauses"] if c["id"] == clause_id)


def _without(entry: Failure, name: str) -> Failure:
    return replace(
        entry,
        failed=tuple(n for n in entry.failed if n != name),
        deleted=tuple(n for n in entry.deleted if n != name),
        flaky=tuple(n for n in entry.flaky if n != name),
        passes={n: count for n, count in entry.passes.items() if n != name},
        replay={n: stored for n, stored in entry.replay.items() if n != name},
    )


def _still_fitting(replay: dict, binding: Binding) -> dict:
    """Stored cases outside the confirmed binding are dropped (Q-76)."""
    trimmed = {name: _trimmed(sequences, binding) for name, sequences in replay.items()}
    return {name: sequences for name, sequences in trimmed.items() if sequences}


def _trimmed(sequences: list, binding: Binding) -> list:
    """The sequences with their cases that fit, leaving out any with none."""
    kept = []
    for sequence in sequences:
        cases = [case for case in sequence["cases"] if _fits(case, binding)]
        if cases:
            kept.append({**sequence, "cases": cases})
    return kept


def _fits(case: dict, binding: Binding) -> bool:
    if case.keys() != binding.inputs.keys():
        return False
    return all(_within_domain(value_type, case[name]) for name, value_type in binding.inputs.items())


def _within_domain(value_type: ValueType, written: object) -> bool:
    try:
        value = parse_value(value_type, written)
        if value is None:
            return True
        low, high = bounds(value_type)
        return not (low is not None and value < low) and not (high is not None and value > high)
    except (ValueError, ArithmeticError, TypeError):
        return False
