"""Q-191: a decimal's declared places apply to a ledger value at every depth, as its bounds already do."""

import pytest

from spec_ledger.spec.records import record_errors

AMOUNT = "{ type: decimal, places: 2 }"
SHAPES = {
    "optional": (f"{{ type: optional, of: {AMOUNT} }}", "NUMBER"),
    "list": (f"{{ type: list, items: {AMOUNT} }}", "[1.00, NUMBER]"),
    "record": (f"{{ type: record, fields: {{ paid: {AMOUNT} }} }}", "{ paid: NUMBER }"),
    "list-of-records": (
        f"{{ type: list, items: {{ type: record, fields: {{ paid: {AMOUNT} }} }} }}",
        "[{ paid: NUMBER }]",
    ),
}
# Trailing zeros are not places, as at the top level.
NUMBERS = [("1.2", False), ("1.23", False), ("1.2300", False), ("1.234", True)]


def ledger(make_ledger, declared, given="n: 1", expect="out: 1", source="human"):
    binding = (
        "      call: shop:price\n"
        f"      inputs: {{ n: {declared['in']} }}\n"
        f"      outputs: {{ out: {declared['out']} }}\n"
    )
    example = (
        f"  - {{ id: e1, clause: c1, given: {{ {given} }}, expect: {{ {expect} }}, source: '{source}' }}\n"
    )
    return make_ledger(binding=binding, examples=example)


@pytest.mark.parametrize("side", ["given", "expect"])
@pytest.mark.parametrize(("number", "refused"), NUMBERS)
@pytest.mark.parametrize("shape", SHAPES)
def test_record_errors_places_apply_inside_composite_types(make_ledger, shape, number, refused, side):
    declared_type, written = SHAPES[shape]
    value = written.replace("NUMBER", number)
    plain = "{ type: int }"
    if side == "given":
        found = ledger(make_ledger, {"in": declared_type, "out": plain}, given=f"n: {value}")
    else:
        found = ledger(make_ledger, {"in": plain, "out": declared_type}, expect=f"out: {value}")

    errors = record_errors(found)

    assert any("more than 2 places" in error for error in errors) is refused
    assert bool(errors) is refused


def test_record_errors_places_empty_optional_is_allowed(make_ledger):
    declared = {"in": SHAPES["optional"][0], "out": "{ type: int }"}

    assert record_errors(ledger(make_ledger, declared, given="n: null")) == []
