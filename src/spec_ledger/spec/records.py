"""Record errors: a ledger that is invalid or contradicts itself. Nothing in such a ledger passes."""

from collections import Counter
from collections.abc import Iterator
from decimal import Decimal
from itertools import combinations
from typing import Any

from spec_ledger.judging.compare import Mismatch, canonical
from spec_ledger.spec.invariants import InvariantError, parse_invariant
from spec_ledger.spec.ledger import (
    GENERATED,
    Binding,
    Clause,
    Example,
    Invariant,
    Ledger,
)
from spec_ledger.spec.values import (
    UnsupportedTypeError,
    ValueType,
    decimal_places,
)

RAISES = "raises"


def record_errors(ledger: Ledger) -> list[str]:
    """The record errors this tool detects, one message each. Empty does not show the ledger is consistent:
    for one, examples under different clauses are not compared.
    """
    errors = []
    records = (*ledger.clauses, *ledger.examples, *ledger.invariants, *ledger.decisions)
    for record_id, count in Counter(record.id for record in records).items():
        if count > 1:
            errors.append(f"{record_id}: id used {count} times")

    for clause in ledger.clauses:
        errors.extend(_binding_errors(ledger, clause))
    errors.extend(_reference_errors(ledger))
    errors.extend(_example_errors(ledger))
    return errors


def _reference_errors(ledger: Ledger) -> list[str]:
    """What names a record that is not there, and what is wrong with each invariant."""
    errors = []
    clauses = {clause.id: clause for clause in ledger.clauses}
    for record in (*ledger.invariants, *ledger.decisions):
        if record.clause not in clauses:
            errors.append(f"{record.id}: no clause {record.clause}")
    for invariant in ledger.invariants:
        errors.extend(
            _invariant_errors(ledger, clauses.get(invariant.clause), invariant),
        )
    decisions = {f"decision:{decision.id}" for decision in ledger.decisions}
    for example in ledger.examples:
        if example.source.startswith("decision:") and example.source not in decisions:
            errors.append(f"{example.id}: no {example.source.replace(':', ' ')}")
    return errors


def _example_errors(ledger: Ledger) -> list[str]:
    errors: list[str] = []
    clauses = {clause.id: clause for clause in ledger.clauses}
    comparable: list[tuple[Example, dict, dict | str]] = []
    stale = ledger.stale_sources()
    for example in ledger.examples:
        clause = clauses.get(example.clause)
        if clause is None:
            errors.append(f"{example.id}: no clause {example.clause}")
            continue
        # A stale pick's example is not held to the binding's format (Q-186).
        if example.source in stale:
            continue
        binding = ledger.binding_of(clause)
        if binding is None and not example.expect:
            errors.append(f"{example.id}: expect is empty")
        if binding is None:
            continue
        parsed = _parse_example(example, binding, errors)
        if parsed is not None and example.source != GENERATED:
            comparable.append((example, *parsed))

    errors.extend(_contradictions(comparable))
    return errors


def _binding_errors(ledger: Ledger, clause: Clause) -> list[str]:
    if isinstance(clause.binding, str) and ledger.binding_of(clause) is None:
        return [f"{clause.id}: no binding on clause {clause.binding}"]
    if not isinstance(clause.binding, Binding):
        return []

    errors = []
    if RAISES in clause.binding.outputs:
        errors.append(f"{clause.id}: an output cannot be named {RAISES}")
    declared = (*clause.binding.inputs.items(), *clause.binding.outputs.items())
    for name, value_type in declared:
        errors.extend(f"{clause.id}: domain of {name}: {error}" for error in _bound_errors(value_type))
    return errors


def _invariant_errors(
    ledger: Ledger,
    clause: Clause | None,
    invariant: Invariant,
) -> list[str]:
    binding = ledger.binding_of(clause) if clause else None
    if binding is None:
        return []
    try:
        parse_invariant(invariant.text, binding)
    except InvariantError as error:
        return [f"{invariant.id}: {error}"]
    return []


def _parts(value_type: ValueType) -> list[ValueType]:
    return [part for part in (value_type.items, value_type.of, *value_type.fields.values()) if part]


def _bound_errors(value_type: ValueType) -> list[str]:
    errors = []
    for bound in (value_type.min, value_type.max):
        if bound is None:
            continue
        try:
            value_type.parse(bound)
        except UnsupportedTypeError:
            continue
        except ValueError as error:
            errors.append(str(error))
    for part in _parts(value_type):
        errors.extend(_bound_errors(part))
    return errors


def _parse_example(
    example: Example,
    binding: Binding,
    errors: list[str],
) -> tuple[dict, dict | str] | None:
    """The example's inputs and expectation by declared type, or None after noting what is wrong."""
    found = len(errors)
    given = {}
    for name in sorted(binding.inputs.keys() ^ example.given.keys()):
        problem = "missing input" if name in binding.inputs else "unknown input"
        errors.append(f"{example.id}: {problem} {name}")
    for name, raw in example.given.items():
        if name in binding.inputs:
            given[name] = read_input(
                binding.inputs[name],
                raw,
                f"{example.id}: given {name}",
                errors,
            )
    expect = _parse_expect(example, binding, errors)

    return (given, expect) if len(errors) == found else None


def _parse_expect(example: Example, binding: Binding, errors: list[str]) -> dict | str:
    """The expected error's name, or each expected output in the form the judge compares."""
    if not example.expect:
        errors.append(f"{example.id}: expect is empty")
        return {}
    if RAISES in example.expect:
        name = example.expect[RAISES]
        if len(example.expect) > 1:
            errors.append(f"{example.id}: expect has both {RAISES} and output fields")
        elif name not in binding.errors:
            errors.append(f"{example.id}: the binding does not list the error {name}")
        return str(name)

    expect = {}
    for name, raw in example.expect.items():
        if name not in binding.outputs:
            errors.append(f"{example.id}: unknown output {name}")
            continue
        value = _read(
            binding.outputs[name],
            raw,
            f"{example.id}: expect {name}",
            errors,
        )
        expect[name] = _compared(binding.outputs[name], value)
    return expect


def _compared(value_type: ValueType, value: object) -> object:
    """As the judge compares, so values it treats as equal do not contradict."""
    try:
        return canonical(value_type, value)
    except (Mismatch, TypeError, AttributeError, KeyError):
        return value


def _read(value_type: ValueType, raw: object, where: str, errors: list[str]) -> object:
    """The value by its type. An unsupported type is left for the check to report."""
    try:
        value = value_type.parse(raw)
    except UnsupportedTypeError:
        return raw
    except ValueError as error:
        errors.append(f"{where}: {error}")
        return None
    check_places(value_type, value, where, errors)
    return value


def check_places(value_type: ValueType, value: object, where: str, errors: list[str]) -> None:
    """Declared places apply at every depth of a list, record or optional, as bounds do (Q-191)."""
    for part, held, place in _values_within(value_type, value, where):
        if part.name != "decimal" or part.places is None or not isinstance(held, Decimal):
            continue
        if decimal_places(held) > part.places:
            errors.append(f"{place}: more than {part.places} places")


def _values_within(
    value_type: ValueType, value: object, where: str
) -> Iterator[tuple[ValueType, object, str]]:
    """What a list, record or optional holds at every depth, each with its type and place, then the value
    itself. A missing value is left out."""
    if value is None:
        return
    if value_type.name == "optional" and value_type.of:
        yield from _values_within(value_type.of, value, where)
    if value_type.items and isinstance(value, list):
        for item in value:
            yield from _values_within(value_type.items, item, where)
    if value_type.fields and isinstance(value, dict):
        for name, part in value_type.fields.items():
            yield from _values_within(part, value.get(name), f"{where}.{name}")
    yield value_type, value, where


def read_input(
    value_type: ValueType,
    raw: object,
    where: str,
    errors: list[str],
) -> object:
    """An input by its type, noting what keeps it outside the binding."""
    value = _read(value_type, raw, where, errors)
    # Of an unsupported type the value is as written, with nothing to compare bounds against.
    if not any(value_type.unsupported_names()):
        # Bounds apply at every depth of a list, record or optional.
        for part in _values_within(value_type, value, where):
            _check_bounds(*part, errors)
    return value


def input_errors(value_type: ValueType, raw: object, where: str) -> list[str]:
    """Why an example cannot be written with this value. Unlike `read_input`, it also refuses an unsupported
    type and a limit that cannot be read, because the example could not be checked."""
    errors = [f"{where}: unsupported type: {name}" for name in value_type.unsupported_names()]
    errors.extend(
        f"{where}: the binding's limit cannot be read: {error}" for error in _bound_errors(value_type)
    )
    read_input(value_type, raw, where, errors)
    return errors


def _check_bounds(value_type: ValueType, value: object, where: str, errors: list[str]) -> None:
    for bound, is_minimum in ((value_type.min, True), (value_type.max, False)):
        if bound is None:
            continue
        try:
            limit = value_type.parse(bound)
        except ValueError:
            continue  # reported with the binding
        # Both were read as the same declared type, so they compare.
        ordered: Any = value
        if is_minimum and ordered < limit:
            errors.append(f"{where}: below the minimum {bound}")
        if not is_minimum and ordered > limit:
            errors.append(f"{where}: above the maximum {bound}")


def _contradictions(examples: list[tuple[Example, dict, dict | str]]) -> list[str]:
    errors = []
    for (first, first_given, first_expect), (
        second,
        second_given,
        second_expect,
    ) in combinations(examples, 2):
        if first.clause != second.clause or first_given != second_given:
            continue
        if isinstance(first_expect, str) or isinstance(second_expect, str):
            conflict = first_expect != second_expect
        else:
            shared = first_expect.keys() & second_expect.keys()
            conflict = any(first_expect[name] != second_expect[name] for name in shared)
        if conflict:
            errors.append(
                f"{first.id} and {second.id}: same inputs, incompatible expectations",
            )
    return errors
