"""Inputs to try candidates on, from the records first, then boundaries, clause text and chance."""

import itertools
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from spec_ledger.judging.generator import generate_cases, to_written
from spec_ledger.spec.ledger import GENERATED, Binding, Ledger
from spec_ledger.spec.records import (
    check_places,
    read_input,
)
from spec_ledger.spec.values import Value, ValueType

BUDGET = 200
NUMBER_OR_QUOTED = re.compile(r'-?\d+(?:\.\d+)?|"([^"]*)"|\'([^\']*)\'')


@dataclass(frozen=True)
class Probe:
    """One input to try the candidates on, and where it came from."""

    inputs: dict[str, Value]
    source: str  # example | variant | boundary | clause | random


def make_probes(
    ledger: Ledger,
    clause_id: str,
    seed: int,
    budget: int = BUDGET,
) -> list[Probe]:
    """Up to `budget` distinct inputs for the clause's function. The same records and seed give the same
    list.
    """
    clause = next(c for c in ledger.clauses if c.id == clause_id)
    binding = ledger.required_binding_of(clause)
    ids = {c.id for c in ledger.sharing(binding)}
    given = [_parsed(binding, e.given) for e in ledger.accepted_examples(ids)]
    given += _answered_inputs(ledger, binding, ids)
    # Filtered here too, so that a field's usual value is one every probe can keep.
    boundaries = {
        name: [value for value in _boundaries(t) if _fits_places(t, value)]
        for name, t in binding.inputs.items()
    }
    texts = [c.text for c in ledger.clauses if c.id in ids]
    texts += [i.text for i in ledger.invariants if i.clause in ids]
    mentioned = {name: _mentioned(t, texts) for name, t in binding.inputs.items()}
    # What a field takes when another is the one being varied.
    usual = given[0] if given else {name: values[0] for name, values in boundaries.items() if values}
    random_cases = generate_cases(binding, seed, budget)
    if random_cases:
        usual = {**random_cases[0], **usual}

    paired = (
        Probe({**usual, first: a, second: b}, "boundary")
        for first, second in itertools.combinations(binding.inputs, 2)
        for a in boundaries[first]
        for b in boundaries[second]
    )
    sources = [
        (Probe(inputs, "example") for inputs in given),
        (Probe({**usual, name: v}, "clause") for name, choices in mentioned.items() for v in choices),
        _one_at_a_time(given, boundaries, "variant") if given else iter(()),
        (Probe({**usual, name: v}, "boundary") for name, choices in boundaries.items() for v in choices),
        paired,
        (Probe(case, "random") for case in random_cases),
    ]

    # Each source gets an equal share first, so none can crowd out another; spare room is then
    # filled in order.
    pending = [iter(source) for source in sources]
    probes: dict[str, Probe] = {}
    share = max(1, budget // len(pending))
    for limit in (share, budget):
        for source in pending:
            _take(source, probes, binding, min(limit, budget - len(probes)))
    return list(probes.values())


def _answered_inputs(ledger: Ledger, binding: Binding, ids: set[str]) -> list[dict]:
    """Where a question was answered. A dismissed one is recognized only at its witness, and a stale pick's
    disagreement must be found again, though its expected output no longer counts.
    """
    accepted = {e.id for e in ledger.accepted_examples(ids)}
    written_inputs = [d.witness.given for d in ledger.decisions if d.clause in ids and d.witness]
    written_inputs += [
        e.given for e in ledger.examples if e.clause in ids and e.id not in accepted and e.source != GENERATED
    ]
    found = []
    for written in written_inputs:
        if not isinstance(written, dict) or set(written) != set(binding.inputs):
            continue
        errors: list[str] = []
        try:
            # A stale example is not held to the binding, and an input outside it could not be answered.
            inputs = {
                name: read_input(binding.inputs[name], raw, name, errors) for name, raw in written.items()
            }
        except (ValueError, ArithmeticError):
            continue
        if not errors:
            found.append(inputs)
    return found


def _one_at_a_time(bases: list[dict], values: dict, source: str):
    """Each base with one input at a time replaced by each of its values."""
    for base in bases:
        for name, choices in values.items():
            yield from (Probe({**base, name: choice}, source) for choice in choices)


def _take(source, probes: dict, binding: Binding, count: int) -> None:
    taken = 0
    while taken < count:
        probe = next(source, None)
        if probe is None:
            return
        key = repr(to_written(probe.inputs))
        if set(probe.inputs) == set(binding.inputs) and key not in probes and _answerable(binding, probe):
            probes[key] = probe
            taken += 1


def _answerable(binding: Binding, probe: Probe) -> bool:
    """No pick can record an input with more decimal places than declared (Q-193)."""
    return all(_fits_places(binding.inputs[name], value) for name, value in probe.inputs.items())


def _fits_places(value_type: ValueType, value: object) -> bool:
    errors: list[str] = []
    check_places(value_type, value, "", errors)
    return not errors


def _parsed(binding: Binding, written: dict) -> dict:
    return {name: t.parse(written[name]) for name, t in binding.inputs.items()}


def _within(value_type: ValueType, values: list) -> list:
    low, high = value_type.bounds()
    return [v for v in values if (low is None or v >= low) and (high is None or v <= high)]


def _step(value_type: ValueType) -> Value:
    if value_type.name == "int":
        return 1
    return Decimal(1).scaleb(-(2 if value_type.places is None else value_type.places))


def _as_type(value_type: ValueType, number: Decimal) -> Value:
    match value_type.name:
        case "int":
            return int(number)
        case "float":
            return float(number)
        case _:
            return number


def _boundaries(value_type: ValueType) -> list:
    match value_type.name:
        case "bool":
            return [False, True]
        case "enum":
            return list(value_type.values)
        case "str":
            return ["", " ", "a", "A"]
        case "list":
            return [[], *([item] for item in _boundaries(value_type.item_type)[:3])]
        case "optional":
            return [None, *_boundaries(value_type.inner_type)]
        case "int" | "decimal" | "float":
            numbers = [Decimal(0), Decimal(1), Decimal(-1)]
            numbers += [Decimal(b) for b in (value_type.min, value_type.max) if b is not None]
            if value_type.name != "int":
                half = Decimal(_step(value_type)) / 2
                numbers += [Decimal(1) + half, Decimal(_step(value_type))]
            return _within(
                value_type,
                list(dict.fromkeys(_as_type(value_type, n) for n in numbers)),
            )
        case "date":
            days = [
                "2024-02-28",
                "2024-02-29",
                "2024-03-01",
                "2026-01-31",
                "2026-12-31",
                "2027-01-01",
            ]
            days += [b for b in (value_type.min, value_type.max) if b is not None]
            return _within(
                value_type,
                [value_type.parse(day) for day in dict.fromkeys(days)],
            )
        case "datetime":
            texts = [
                "2026-01-01T00:00:00+00:00",
                "2025-12-31T23:59:59-12:00",
                "2026-01-01T00:00:00+14:00",
            ]
            return [value_type.parse(text) for text in texts]
        case _:
            return []


def _mentioned(value_type: ValueType, texts: list[str]) -> list:
    """Numbers and quoted words in the clause and invariant text, with their neighbours."""
    found = [match for text in texts for match in NUMBER_OR_QUOTED.finditer(text)]
    if value_type.name == "str":
        return [word for m in found if (word := m.group(1) or m.group(2))]
    if value_type.name not in ("int", "decimal", "float"):
        return []
    numbers = [Decimal(m.group(0)) for m in found if m.group(1) is None and m.group(2) is None]
    step = _step(value_type)
    if value_type.name == "decimal" and value_type.places is not None:
        # A threshold finer than the places is tried from both sides.
        numbers = [n.quantize(step, rounding) for n in numbers for rounding in (ROUND_FLOOR, ROUND_CEILING)]
    around = [n + delta for n in numbers for delta in (0, -step, step)]
    if value_type.name == "int":
        around = [n for n in around if n == int(n)]
    return _within(
        value_type,
        list(dict.fromkeys(_as_type(value_type, n) for n in around)),
    )
