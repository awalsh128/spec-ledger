"""Record errors: a ledger that is invalid or contradicts itself. Nothing in such a ledger passes."""

from collections import Counter
from itertools import combinations

from spec_ledger.ledger import Binding, Clause, Example, Ledger
from spec_ledger.values import UnsupportedTypeError, ValueType, decimal_places, parse_value

RAISES = "raises"
GENERATED = "generated"


def binding_of(ledger: Ledger, clause: Clause) -> Binding | None:
    """The clause's own binding, or the one held by the clause it names."""
    if not isinstance(clause.binding, str):
        return clause.binding
    for other in ledger.clauses:
        if other.id == clause.binding and isinstance(other.binding, Binding):
            return other.binding
    return None


def record_errors(ledger: Ledger) -> list[str]:
    errors = []
    records = (*ledger.clauses, *ledger.examples, *ledger.invariants, *ledger.decisions)
    for record_id, count in Counter(record.id for record in records).items():
        if count > 1:
            errors.append(f"{record_id}: id used {count} times")

    for clause in ledger.clauses:
        errors.extend(_binding_errors(ledger, clause))

    clauses = {clause.id: clause for clause in ledger.clauses}
    comparable: list[tuple[Example, dict, dict | str]] = []
    for example in ledger.examples:
        clause = clauses.get(example.clause)
        if clause is None:
            errors.append(f"{example.id}: no clause {example.clause}")
            continue
        binding = binding_of(ledger, clause)
        if binding is None:
            if not example.expect:
                errors.append(f"{example.id}: expect is empty")
            continue
        parsed = _parse_example(example, binding, errors)
        if parsed is not None and example.source != GENERATED:
            comparable.append((example, *parsed))

    errors.extend(_contradictions(comparable))
    return errors


def _binding_errors(ledger: Ledger, clause: Clause) -> list[str]:
    if isinstance(clause.binding, str) and binding_of(ledger, clause) is None:
        return [f"{clause.id}: no binding on clause {clause.binding}"]
    if not isinstance(clause.binding, Binding):
        return []

    errors = []
    if RAISES in clause.binding.outputs:
        errors.append(f"{clause.id}: an output cannot be named {RAISES}")
    for name, value_type in clause.binding.inputs.items():
        for bound in (value_type.min, value_type.max):
            if bound is None:
                continue
            try:
                parse_value(value_type, bound)
            except UnsupportedTypeError:
                continue
            except ValueError as error:
                errors.append(f"{clause.id}: domain of {name}: {error}")
    return errors


def _parse_example(example: Example, binding: Binding, errors: list[str]) -> tuple[dict, dict | str] | None:
    """The example's inputs and expectation by declared type, or None after noting what is wrong."""
    found = len(errors)
    given = {}
    for name in sorted(binding.inputs.keys() ^ example.given.keys()):
        problem = "missing input" if name in binding.inputs else "unknown input"
        errors.append(f"{example.id}: {problem} {name}")
    for name, raw in example.given.items():
        if name in binding.inputs:
            given[name] = _read(binding.inputs[name], raw, f"{example.id}: given {name}", errors)
            _check_domain(binding.inputs[name], given[name], f"{example.id}: given {name}", errors)

    expect: dict | str = {}
    if not example.expect:
        errors.append(f"{example.id}: expect is empty")
    elif RAISES in example.expect:
        expect = example.expect[RAISES]
        if len(example.expect) > 1:
            errors.append(f"{example.id}: expect has both {RAISES} and output fields")
        elif expect not in binding.errors:
            errors.append(f"{example.id}: the binding does not list the error {expect}")
    else:
        for name, raw in example.expect.items():
            if name not in binding.outputs:
                errors.append(f"{example.id}: unknown output {name}")
                continue
            expect[name] = _read(binding.outputs[name], raw, f"{example.id}: expect {name}", errors)

    return (given, expect) if len(errors) == found else None


def _read(value_type: ValueType, raw: object, where: str, errors: list[str]) -> object:
    """The value by its type. An unsupported type is left for the check to report."""
    try:
        value = parse_value(value_type, raw)
    except UnsupportedTypeError:
        return raw
    except ValueError as error:
        errors.append(f"{where}: {error}")
        return None
    if value_type.name == "decimal" and value_type.places is not None:
        if decimal_places(value) > value_type.places:
            errors.append(f"{where}: more than {value_type.places} places")
    return value


def _check_domain(value_type: ValueType, value: object, where: str, errors: list[str]) -> None:
    if value is None:
        return
    for bound, outside, word in (
        (value_type.min, lambda limit: value < limit, "below the minimum"),
        (value_type.max, lambda limit: value > limit, "above the maximum"),
    ):
        if bound is None:
            continue
        try:
            limit = parse_value(value_type, bound)
        except ValueError:
            continue  # reported with the binding
        if outside(limit):
            errors.append(f"{where}: {word} {bound}")


def _contradictions(examples: list[tuple[Example, dict, dict | str]]) -> list[str]:
    errors = []
    for (first, first_given, first_expect), (second, second_given, second_expect) in combinations(examples, 2):
        if first.clause != second.clause or first_given != second_given:
            continue
        if isinstance(first_expect, str) or isinstance(second_expect, str):
            conflict = first_expect != second_expect
        else:
            shared = first_expect.keys() & second_expect.keys()
            conflict = any(first_expect[name] != second_expect[name] for name in shared)
        if conflict:
            errors.append(f"{first.id} and {second.id}: same inputs, incompatible expectations")
    return errors
