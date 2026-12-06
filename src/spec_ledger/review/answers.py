"""Record the person's answer to an open question: an example and a decision, written together."""

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from spec_ledger.judging.failures import failures_path, load_failures
from spec_ledger.spec.invariants import InvariantError, parse_invariant
from spec_ledger.spec.ledger import (
    CONFIRMING_OUTCOMES,
    DECISION_SOURCE_PREFIX,
    DISMISSING_OUTCOMES,
    PICKED,
    Decision,
    Example,
    Ledger,
    ledger_path,
    load_ledger,
)
from spec_ledger.spec.ledger_writer import append, edit_ledger
from spec_ledger.ambiguity.questions import RAISES, Question, records_hash, search_for
from spec_ledger.spec.reader import ensure_readable
from spec_ledger.spec.records import binding_of, clause_by_id, record_errors
from spec_ledger.spec.values import parse_value

@dataclass(frozen=True)
class Answer:
    """The answer submitted for a question."""

    outcome: str  # picked | either | not_real | in_spec
    reading: int | None = None  # the reading chosen
    third: dict | None = None  # or the outputs of a behavior no candidate showed


def question_digest(question: Question) -> str:
    """Names what the person was shown, so an answer cannot land on another question."""
    shown = json.dumps([question.inputs, list(question.readings)], sort_keys=True)
    return hashlib.sha256(shown.encode()).hexdigest()


def answer_question(
    root: Path,
    spec: str,
    clause: str,
    number: int,
    answer: Answer,
    seen: str | None = None,
    filed_under: str = "",
    today: date | None = None,
) -> str:
    """The id of the decision written. Raises ValueError, writing nothing, when the question is stale or the answer conflicts."""
    ensure_readable(root, spec)
    path = ledger_path(root, spec)
    read = path.read_text(encoding="utf-8")
    ledger = load_ledger(path)
    found = clause_by_id(ledger, clause)
    binding = binding_of(ledger, found) if found else None
    search = search_for(root, spec, ledger, binding) if binding else None
    if search is None or not 0 <= number < len(search.questions):
        raise ValueError("no such question; search again")
    if search.records_hash != records_hash(ledger, binding):
        raise ValueError("the records changed since this question was found; search again")
    question = search.questions[number]
    if seen is not None and seen != question_digest(question):
        raise ValueError("the question shown is no longer there; look again")
    if question.settled:
        raise ValueError("the records already settle this question")

    target = filed_under or clause
    other = clause_by_id(ledger, target)
    if other is None or binding_of(ledger, other) != binding:
        raise ValueError(f"{target} does not use this function")
    used = _used_ids(root, spec, ledger)
    decision_id = _next_id("d", used)
    shown = [{"name": f"reading{n + 1}", "output": output} for n, output in enumerate(question.readings)]
    decision = {
        "id": decision_id,
        "clause": target,
        "outcome": answer.outcome,
        "question": f"What should {binding.call} give for these inputs?",
    }
    example = None
    if answer.outcome in CONFIRMING_OUTCOMES:
        expect, chosen = _expected(question, answer)
        if chosen is None:
            chosen = f"reading{len(shown) + 1}"
        example = {
            "id": _next_id("e", used),
            "clause": target,
            "given": question.inputs,
            "expect": expect,
            "source": f"{DECISION_SOURCE_PREFIX}{decision_id}",
        }
        _refuse_conflicts(ledger, binding, decision_id, example, question.readings[0])
        decision["chosen"] = chosen
        decision["rejected"] = [each["name"] for each in shown if each["name"] != chosen]
        decision["witness"] = example["id"]
    elif answer.outcome in DISMISSING_OUTCOMES:
        decision["witness"] = {"given": question.inputs}
    else:
        raise ValueError(f"unknown answer: {answer.outcome}")
    decision |= {"readings": shown, "by": "user", "at": (today or date.today()).isoformat()}

    def write(document: dict) -> None:
        if example:
            append(document, "examples", example)
        append(document, "decisions", decision)

    edit_ledger(path, write, read)
    return decision_id


def remove_decision(root: Path, spec: str, decision_id: str) -> None:
    """Take back a dismissal, so that its question is asked again."""
    path = ledger_path(root, spec)
    ledger = load_ledger(path)
    if not any(d.id == decision_id and d.outcome in DISMISSING_OUTCOMES for d in ledger.decisions):
        raise ValueError(f"{decision_id} is not a dismissal")

    def remove(document: dict) -> None:
        position = next(n for n, d in enumerate(document["decisions"]) if d["id"] == decision_id)
        del document["decisions"][position]

    edit_ledger(path, remove)


def _expected(question: Question, answer: Answer) -> tuple[dict, str | None]:
    """The example's `expect`, holding every field the readings differ on, and the reading's name."""
    readings = question.readings
    if answer.third is not None:
        output, name = answer.third, None
    elif answer.reading is not None and 0 <= answer.reading < len(readings):
        output, name = readings[answer.reading], f"reading{answer.reading + 1}"
    else:
        raise ValueError("choose a reading or describe the behavior")
    if "invalid" in output:
        raise ValueError("an invalid value cannot be chosen")
    if RAISES in output:
        return {RAISES: output[RAISES]}, name

    differing = {
        field
        for reading in readings
        for field, value in reading.items()
        if any(other.get(field) != value for other in readings)
    } - {RAISES, "invalid"}
    # With no field to differ on, such as a value against an error, the whole output is expected.
    wanted = differing or set(output)
    missing = wanted - set(output)
    if missing:
        raise ValueError(f"give a value for {', '.join(sorted(missing))}")
    chosen = {field: value for field, value in output.items() if field in wanted or answer.third}
    return chosen, name


def _refuse_conflicts(ledger: Ledger, binding, decision_id: str, written: dict, shown: dict) -> None:
    """Check the new example against the binding, the examples and the invariants before writing."""
    example = Example(written["id"], written["clause"], written["given"], written["expect"], written["source"])
    decision = Decision(decision_id, written["clause"], PICKED, {})
    with_it = replace(
        ledger, examples=(*ledger.examples, example), decisions=(*ledger.decisions, decision)
    )
    errors = record_errors(with_it)
    if errors:
        raise ValueError("; ".join(errors))
    if RAISES in written["expect"]:
        return
    # Fields the readings agree on are judged as they were shown.
    whole = {**{k: v for k, v in shown.items() if k in binding.outputs}, **written["expect"]}
    if whole.keys() != binding.outputs.keys():
        return
    inputs = {name: parse_value(t, written["given"][name]) for name, t in binding.inputs.items()}
    outputs = {name: parse_value(t, whole[name]) for name, t in binding.outputs.items()}
    for record in ledger.invariants:
        clause = clause_by_id(ledger, record.clause)
        if clause is None or binding_of(ledger, clause) != binding:
            continue
        try:
            holds = parse_invariant(record.text, binding).evaluate(inputs, outputs)
        except (InvariantError, ArithmeticError, TypeError) as error:
            raise ValueError(f"invariant {record.id} cannot be evaluated on it: {error}") from error
        if not holds:
            raise ValueError(f"the example would contradict invariant {record.id}: {record.text}")


def _used_ids(root: Path, spec: str, ledger: Ledger) -> set[str]:
    """Ids never to be given again: every record's, and every name a recorded failure holds (Q-41)."""
    records = (*ledger.clauses, *ledger.examples, *ledger.invariants, *ledger.decisions)
    used = {record.id for record in records}
    for entry in load_failures(failures_path(root, spec)):
        used |= {entry.clause, *entry.failed}
    return used


def _next_id(prefix: str, used: set[str]) -> str:
    numbers = [int(i[len(prefix):]) for i in used if i.startswith(prefix) and i[len(prefix):].isdigit()]
    return f"{prefix}{max(numbers, default=0) + 1}"


