"""Open questions: what a search found, kept in the disposable state directory, and whether the
records have since settled each one.

Values are kept as a ledger writes them, and read by declared type only to be compared.
"""

import datetime
import hashlib
import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from dataclasses_json import DataClassJsonMixin, config

from spec_ledger.judging.compare import Mismatch, canonical
from spec_ledger.spec.invariants import InvariantError, parse_invariant
from spec_ledger.spec.ledger import DISMISSING_OUTCOMES, Binding, Decision, Ledger
from spec_ledger.spec.records import (
    RAISES,
)
from spec_ledger.spec.values import EMPTY_SPELLINGS, Value, ValueType
from spec_ledger.store import STATE_DIR, locked, replace_file, state_dir

SEARCHED, NOT_COMPLETED = "searched", "not completed"


@dataclass(frozen=True)
class Question(DataClassJsonMixin):
    """One disagreement to put to the person."""

    inputs: dict[str, Value]
    readings: Sequence[dict[str, Value]]  # each output shown, or {"raises": name}
    # Worked out from the records on each read, never stored.
    settled: bool = field(default=False, metadata=config(exclude=lambda _: True))
    counts: Sequence[int] = ()  # candidates behind each reading

    def digest(self) -> str:
        """Names what the person was shown, so an answer cannot land on another question."""
        shown = json.dumps([self.inputs, list(self.readings)], sort_keys=True)
        return hashlib.sha256(shown.encode()).hexdigest()


@dataclass(frozen=True)
class Search:
    """The last search of one bound function."""

    state: str
    questions: tuple[Question, ...]
    records_hash: str
    summary: str = ""


@dataclass(frozen=True)
class _StoredSearch(DataClassJsonMixin):
    """One entry of searches.json."""

    spec: str
    clause: str
    state: str
    summary: str
    records_hash: str
    questions: tuple[Question, ...]

    @property
    def search(self) -> Search:
        return Search(self.state, self.questions, self.records_hash, self.summary)


def _stored_search(entry: Any) -> _StoredSearch | None:
    """One entry of searches.json by its type, or None when it cannot be read."""
    # Checked before reading, which would turn a number into text.
    if not isinstance(entry, dict) or not isinstance(entry.get("clause"), str):
        return None
    try:
        return _StoredSearch.from_dict(entry)
    except (KeyError, TypeError, AttributeError):
        return None


def records_hash(ledger: Ledger, binding: Binding) -> str:
    """Changes with the function's clause texts, binding, examples, invariants or decisions."""
    ids = clauses_of_function(ledger, binding)
    content = {
        "binding": {
            **binding.to_dict(),
            "errors": sorted(binding.errors),
        },
        "texts": [c.text for c in ledger.clauses if c.id in ids],
        "examples": [[e.id, e.given, e.expect] for e in ledger.examples if e.clause in ids],
        "invariants": [[i.id, i.text] for i in ledger.invariants if i.clause in ids],
        "decisions": [[d.id, d.outcome, d.fields] for d in ledger.decisions if d.clause in ids],
    }
    return hashlib.sha256(
        json.dumps(content, sort_keys=True, default=str).encode(),
    ).hexdigest()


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
    binding = ledger.required_binding_of(
        next(c for c in ledger.clauses if c.id == clause),
    )
    directory = state_dir(root)
    with locked(directory):
        stored = _load(root)
        key = f"{spec}::{clause}"
        kept = [question.to_dict() for question in questions]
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
        replace_file(
            directory / "searches.json",
            json.dumps(stored, indent=1, default=str),
        )


def search_for(
    root: Path,
    spec: str,
    ledger: Ledger,
    binding: Binding,
) -> Search | None:
    """The searches of this function, with each question marked settled or not.

    Clauses that write out the same binding are searched apart, so their questions are put together.
    """
    ids = clauses_of_function(ledger, binding)
    found = []
    for entry in _load(root).values():
        stored = _stored_search(entry)
        if stored is None or stored.spec != spec or stored.clause not in ids:
            continue
        try:
            questions = tuple(
                replace(q, settled=is_settled(ledger, binding, q.inputs, q.readings))
                for q in stored.search.questions
            )
        except (KeyError, TypeError, AttributeError):
            continue  # a stored value of the wrong shape, as in an unreadable entry
        found.append(replace(stored.search, questions=questions))
    if not found:
        return None
    current = records_hash(ledger, binding)
    # The line reports the search that says least: unfinished first, then out of date.
    least = min(found, key=lambda s: (s.state == SEARCHED, s.records_hash == current))
    return replace(
        least,
        questions=tuple(q for search in found for q in search.questions),
    )


def is_settled(
    ledger: Ledger,
    binding: Binding,
    inputs: dict,
    readings: Sequence[dict],
) -> bool:
    """An accepted example fixes the output at this input, or the records rule out all readings but one
    (Q-161), or the person dismissed this disagreement here (Q-162).
    """
    ids = clauses_of_function(ledger, binding)
    given = _typed_inputs(binding, inputs)
    if given is None:
        return False
    outputs = [_typed_output(binding, reading) for reading in readings]
    if _dismissed(ledger, binding, ids, given, outputs):
        return True

    differing = _differing(outputs)
    surviving = list(range(len(outputs)))
    for example in ledger.accepted_examples(ids):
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
            if (got := outputs[n]) is None or all(got.get(k) == v for k, v in expect.items())
        ]  # fmt: skip
    values = {name: t.parse(inputs[name]) for name, t in binding.inputs.items()}
    surviving = [n for n in surviving if _keeps_invariants(ledger, binding, ids, values, outputs[n])]
    return len(surviving) == 1


def _keeps_invariants(
    ledger: Ledger,
    binding: Binding,
    ids: set,
    inputs: dict,
    output,
) -> bool:
    if output is None or RAISES in output:
        return True
    records = [record for record in ledger.invariants if record.clause in ids]
    return all(_keeps(record.text, binding, inputs, output) for record in records)


def _keeps(invariant: str, binding: Binding, inputs: dict, output: dict) -> bool:
    try:
        return bool(parse_invariant(invariant, binding).evaluate(inputs, output))
    except (InvariantError, ArithmeticError, KeyError, TypeError, ValueError):
        return True  # an invariant that cannot be evaluated rules nothing out


def _dismissed(
    ledger: Ledger,
    binding: Binding,
    ids: set,
    given: dict,
    outputs: list,
) -> bool:
    if not outputs or any(output is None for output in outputs):
        return False
    for decision in ledger.decisions:
        if decision.clause not in ids or decision.outcome not in DISMISSING_OUTCOMES or decision.stale:
            continue
        if decision.witness is None or decision.readings is None:
            continue
        if _typed_inputs(binding, decision.witness.given) != given:
            continue
        recorded = [_typed_output(binding, reading.output) for reading in decision.readings]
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
        return {name: _identity(t.parse(written[name])) for name, t in binding.inputs.items()}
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
    Such a value is matched to nothing, which leaves its question open.
    """
    if value_type.name == "optional":
        if value_type.inner_type.name == "str":
            return written is None or written in EMPTY_SPELLINGS
        return written is not None and _may_be_either(value_type.inner_type, written)
    if value_type.name == "list" and isinstance(written, list):
        return any(_may_be_either(value_type.item_type, item) for item in written)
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
            name: canonical(
                binding.outputs[name],
                binding.outputs[name].parse(value),
            )
            for name, value in written.items()
        }
    except (KeyError, ValueError, ArithmeticError, Mismatch):
        return None


def clauses_of_function(ledger: Ledger, binding: Binding) -> set[str]:
    """The clauses whose records speak about this bound function."""
    return {c.id for c in ledger.sharing(binding)}


def decisions_at_stake(ledger: Ledger, changed: Collection[str]) -> list[Decision]:
    """The decisions a change to these clauses' text puts in doubt: their own, and those not yet stale
    under another clause on the same function (Q-174). The function is the one the binding calls, so a
    binding written out again, and not yet confirmed, is still covered.
    """
    bindings = {clause.id: ledger.binding_of(clause) for clause in ledger.clauses}
    calls = {binding.call for id_, binding in bindings.items() if binding and id_ in changed}
    shared = {id_ for id_, binding in bindings.items() if binding and binding.call in calls}
    return [
        decision
        for decision in ledger.decisions
        if decision.clause in changed or (decision.clause in shared and not decision.stale)
    ]


def _load(root: Path) -> dict:
    try:
        found = json.loads(
            (root / STATE_DIR / "searches.json").read_text(encoding="utf-8"),
        )
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}
