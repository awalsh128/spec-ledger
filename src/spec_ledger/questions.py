"""Open questions: what a search found, kept in the disposable state directory, and whether the
records have since settled each one.

Values are kept as a ledger writes them, and read by declared type only to be compared.
"""

import datetime
import hashlib
import json
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from spec_ledger.compare import Mismatch, canonical
from spec_ledger.evidence import STATE_DIR
from spec_ledger.invariants import InvariantError, parse_invariant
from spec_ledger.ledger import Binding, Decision, Ledger
from spec_ledger.records import GENERATED, binding_of
from spec_ledger.store import locked, replace_file
from spec_ledger.values import EMPTY_SPELLINGS, ValueType, parse_value

DISMISSING = ("either", "not_real")
RAISES = "raises"
SEARCHED, NOT_COMPLETED = "searched", "not completed"


@dataclass(frozen=True)
class Question:
    inputs: dict[str, object]
    readings: Sequence[dict[str, object]]  # each output shown, or {"raises": name}
    settled: bool = False  # worked out from the records on each read, never stored
    counts: Sequence[int] = ()  # candidates behind each reading


@dataclass(frozen=True)
class Search:
    """The last search of one bound function."""

    state: str
    questions: tuple[Question, ...]
    records_hash: str
    summary: str = ""


def records_hash(ledger: Ledger, binding: Binding) -> str:
    """Changes with the function's clause texts, binding, examples, invariants or decisions."""
    ids = clauses_of_function(ledger, binding)
    content = {
        "binding": {**asdict(binding), "errors": sorted(binding.errors)},
        "texts": [c.text for c in ledger.clauses if c.id in ids],
        "examples": [[e.id, e.given, e.expect] for e in ledger.examples if e.clause in ids],
        "invariants": [[i.id, i.text] for i in ledger.invariants if i.clause in ids],
        "decisions": [[d.id, d.outcome, d.fields] for d in ledger.decisions if d.clause in ids],
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def store_search(
    root: Path,
    spec: str,
    clause: str,
    ledger: Ledger,
    questions: Sequence[Question],
    state: str = SEARCHED,
    summary: str = "",
) -> None:
    """A search that did not complete keeps the questions already open (Q-44)."""
    binding = binding_of(ledger, next(c for c in ledger.clauses if c.id == clause))
    directory = root / STATE_DIR
    directory.mkdir(exist_ok=True)
    (directory / ".gitignore").write_text("*\n", encoding="utf-8")
    with locked(directory):
        stored = _load(root)
        key = f"{spec}::{clause}"
        kept = [
            {"inputs": q.inputs, "readings": list(q.readings), "counts": list(q.counts)} for q in questions
        ]
        current = records_hash(ledger, binding)
        if state != SEARCHED:
            # Carried questions keep the records they were found under.
            kept = stored.get(key, {}).get("questions", [])
            current = stored.get(key, {}).get("records_hash", current)
        stored[key] = {
            "spec": spec,
            "clause": clause,
            "state": state,
            "summary": summary,
            "records_hash": current,
            "questions": kept,
        }
        replace_file(directory / "searches.json", json.dumps(stored, indent=1, default=str))


def search_for(root: Path, spec: str, ledger: Ledger, binding: Binding) -> Search | None:
    """The searches of this function, with each question marked settled or not.

    Clauses that write out the same binding are searched apart, so their questions are put together.
    """
    ids = clauses_of_function(ledger, binding)
    found = []
    for entry in _load(root).values():
        try:
            if entry["spec"] != spec or entry["clause"] not in ids:
                continue
            questions = tuple(
                Question(
                    q["inputs"],
                    q["readings"],
                    is_settled(ledger, binding, q["inputs"], q["readings"]),
                    q.get("counts", ()),
                )
                for q in entry["questions"]
            )
            found.append(Search(entry["state"], questions, entry["records_hash"], entry["summary"]))
        except (KeyError, TypeError, AttributeError):
            continue
    if not found:
        return None
    current = records_hash(ledger, binding)
    # The line reports the search that says least: unfinished first, then out of date.
    least = min(found, key=lambda s: (s.state == SEARCHED, s.records_hash == current))
    return replace(least, questions=tuple(q for search in found for q in search.questions))


def is_settled(ledger: Ledger, binding: Binding, inputs: dict, readings: Sequence[dict]) -> bool:
    """An accepted example fixes the output at this input, or the records rule out all readings but one
    (Q-161), or the person dismissed this disagreement here (Q-162)."""
    ids = clauses_of_function(ledger, binding)
    given = _typed_inputs(binding, inputs)
    if given is None:
        return False
    outputs = [_typed_output(binding, reading) for reading in readings]
    if _dismissed(ledger, binding, ids, given, outputs):
        return True

    differing = _differing(outputs)
    surviving = list(range(len(outputs)))
    for example in ledger.examples:
        if example.clause not in ids or example.source == GENERATED:
            continue
        if _typed_inputs(binding, example.given) != given:
            continue
        expect = _typed_output(binding, example.expect)
        if expect is None:
            continue
        if RAISES in expect or (differing and differing <= expect.keys()):
            return True
        # A reading that cannot be read is never ruled out.
        surviving = [
            n for n in surviving
            if outputs[n] is None or all(outputs[n].get(k) == v for k, v in expect.items())
        ]  # fmt: skip
    values = {name: parse_value(t, inputs[name]) for name, t in binding.inputs.items()}
    surviving = [n for n in surviving if _keeps_invariants(ledger, binding, ids, values, outputs[n])]
    return len(surviving) == 1


def _keeps_invariants(ledger: Ledger, binding: Binding, ids: set, inputs: dict, output) -> bool:
    if output is None or RAISES in output:
        return True
    for record in ledger.invariants:
        if record.clause not in ids:
            continue
        try:
            if not parse_invariant(record.text, binding).evaluate(inputs, output):
                return False
        except (InvariantError, ArithmeticError, KeyError, TypeError, ValueError):
            continue  # an invariant that cannot be evaluated rules nothing out
    return True


def _dismissed(ledger: Ledger, binding: Binding, ids: set, given: dict, outputs: list) -> bool:
    if not outputs or any(output is None for output in outputs):
        return False
    for decision in ledger.decisions:
        if decision.clause not in ids or decision.outcome not in DISMISSING or "stale" in decision.fields:
            continue
        witness, shown = decision.fields.get("witness"), decision.fields.get("readings")
        if not isinstance(witness, dict) or not isinstance(shown, list):
            continue
        if _typed_inputs(binding, witness.get("given")) != given:
            continue
        recorded = [_typed_output(binding, r.get("output")) for r in shown if isinstance(r, dict)]
        # Only what was dismissed: a new output at the same input is asked again (Q-164).
        if all(output in recorded for output in outputs):
            return True
    return False


def _differing(outputs: list) -> set[str]:
    known = [output for output in outputs if output is not None]
    names = {name for output in known for name in output}
    return {name for name in names if any(o.get(name) != known[0].get(name) for o in known)}


def _typed_inputs(binding: Binding, written: object) -> dict | None:
    if not isinstance(written, dict) or written.keys() != binding.inputs.keys():
        return None
    if any(_may_be_either(t, written[name]) for name, t in binding.inputs.items()):
        return None
    try:
        return {name: _identity(parse_value(t, written[name])) for name, t in binding.inputs.items()}
    except (ValueError, ArithmeticError):
        return None


def _identity(value: object) -> object:
    """Date-times by their text, at any depth, so that one instant at two offsets stays two inputs."""
    if isinstance(value, datetime.datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_identity(item) for item in value]
    if isinstance(value, dict):
        return {name: _identity(item) for name, item in value.items()}
    return value


def _may_be_either(value_type: ValueType, written: object) -> bool:
    """Whether an optional string could be text or no value: "", "~" and "null" are written like it.
    Such a value is matched to nothing, which leaves its question open."""
    if value_type.name == "optional":
        if value_type.of.name == "str":
            return written is None or written in EMPTY_SPELLINGS
        return written is not None and _may_be_either(value_type.of, written)
    if value_type.name == "list" and isinstance(written, list):
        return any(_may_be_either(value_type.items, item) for item in written)
    if value_type.name == "record" and isinstance(written, dict):
        return any(_may_be_either(t, written.get(name)) for name, t in value_type.fields.items())
    return False


def _typed_output(binding: Binding, written: object) -> dict | None:
    """None for an output the declared types do not admit, which no record can then be matched to."""
    if not isinstance(written, dict):
        return None
    if RAISES in written:
        return {RAISES: written[RAISES]}
    if any(
        name in binding.outputs and _may_be_either(binding.outputs[name], value)
        for name, value in written.items()
    ):
        return None
    try:
        return {
            name: canonical(binding.outputs[name], parse_value(binding.outputs[name], value))
            for name, value in written.items()
        }
    except (KeyError, ValueError, ArithmeticError, Mismatch):
        return None


def clauses_of_function(ledger: Ledger, binding: Binding) -> set[str]:
    """The clauses whose records speak about this bound function."""
    return {c.id for c in ledger.clauses if binding_of(ledger, c) == binding}


def decisions_at_stake(ledger: Ledger, changed: Collection[str]) -> list[Decision]:
    """The decisions a change to these clauses' text puts in doubt: their own, and those not yet stale
    under another clause on the same function (Q-174). The function is the one the binding calls, so a
    binding written out again, and not yet confirmed, is still covered."""
    bindings = {clause.id: binding_of(ledger, clause) for clause in ledger.clauses}
    calls = {binding.call for id_, binding in bindings.items() if binding and id_ in changed}
    shared = {id_ for id_, binding in bindings.items() if binding and binding.call in calls}
    return [
        decision
        for decision in ledger.decisions
        if decision.clause in changed or (decision.clause in shared and "stale" not in decision.fields)
    ]


def _load(root: Path) -> dict:
    try:
        found = json.loads((root / STATE_DIR / "searches.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}
