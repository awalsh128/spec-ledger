"""O2.1 to O2.12: how an outcome is compared with an example, by declared type."""

import pytest
from conftest import FakeRunner, decimal, error_reply, record, value_reply

from spec_ledger.judging.checks import check_clause


def one_output(declared, expect):
    """A binding with one output `out`, and one example expecting `expect` for it."""
    binding = f"      call: pricing:price\n      inputs: {{ n: {{ type: int }} }}\n      outputs: {{ out: {declared} }}\n"
    examples = f"  - {{ id: e1, clause: c1, given: {{ n: 1 }}, expect: {{ out: {expect} }}, source: human }}\n"
    return {"binding": binding, "examples": examples}


def typed(type_name, value):
    return {"type": type_name, "value": value}


MONEY = "{ type: decimal, places: 2 }"
RATIO = "{ type: float, places: 2 }"


@pytest.mark.parametrize(
    ("declared", "expect", "actual", "result"),
    [
        pytest.param(MONEY, "144.00", decimal("144.0"), "pass", id="O2.1-trailing-zeros"),
        pytest.param(MONEY, "144.00", decimal("144.004"), "fail", id="O2.2-no-rounding"),
        pytest.param(MONEY, "144.00", typed("float", "144.0"), "fail", id="O2.4-float-for-decimal"),
        pytest.param(MONEY, "144.00", typed("int", "144"), "fail", id="O2.4-int-for-decimal"),
        pytest.param(MONEY, "144.00", typed("str", "144.00"), "fail", id="O2.4-str-for-decimal"),
        pytest.param("{ type: int }", "1", typed("bool", True), "fail", id="O2.5-bool-for-int"),
        pytest.param(RATIO, "0.12", typed("float", "0.125"), "pass", id="O2.6-half-to-even"),
        pytest.param(RATIO, "0.12", typed("float", "0.13"), "fail", id="O2.6-differs"),
        pytest.param(RATIO, "0.12", typed("float", "nan"), "fail", id="O2.7-float-nan"),
        pytest.param(RATIO, "0.12", typed("float", "inf"), "fail", id="O2.7-float-infinity"),
        pytest.param(MONEY, "1.00", decimal("-Infinity"), "fail", id="O2.7-decimal-infinity"),
        pytest.param(
            "{ type: record, fields: { a: { type: int }, b: { type: int } } }",
            "{ a: 1, b: 2 }",
            record(b=typed("int", "2"), a=typed("int", "1")),
            "pass",
            id="O2.8-record-key-order",
        ),
        pytest.param(
            "{ type: list, items: { type: int } }",
            "[1, 2]",
            typed("list", [typed("int", "2"), typed("int", "1")]),
            "fail",
            id="O2.8-list-order",
        ),
        pytest.param(
            "{ type: optional, of: { type: int } }", "null", {"type": "none"}, "pass", id="O2.8-absent-optional"
        ),
        pytest.param(
            "{ type: datetime }",
            '"2026-11-30T23:30:00-08:00"',
            typed("datetime", "2026-12-01T07:30:00+00:00"),
            "fail",
            id="O2.9-same-instant-other-offset",
        ),
    ],
)
def test_check_clause_single_output_is_compared_by_declared_type(make_ledger, declared, expect, actual, result):
    ledger = make_ledger(**one_output(declared, expect))
    runner = FakeRunner(value_reply(record(out=actual)))

    check = check_clause(ledger, "c1", runner)

    assert check.result == result


def test_check_clause_single_declared_output_may_be_returned_bare(make_ledger):
    ledger = make_ledger(**one_output(MONEY, "144.00"))

    check = check_clause(ledger, "c1", FakeRunner(value_reply(decimal("144.00"))))

    assert check.result == "pass"


def test_check_clause_unlisted_field_with_too_many_places_fails(make_ledger):
    examples = (
        "  - { id: e1, clause: c1, given: { tier: gold, subtotal: 200.00, coupon_pct: 20 },"
        " expect: { total: 144.00 }, source: human }\n"
    )
    ledger = make_ledger(examples=examples)
    runner = FakeRunner(value_reply(record(total=decimal("144.00"), discount=decimal("1.005"))))

    check = check_clause(ledger, "c1", runner)  # O2.3

    assert check.result == "fail"


def test_check_clause_field_the_example_omits_is_not_compared_and_is_reported(make_ledger):
    examples = (
        "  - { id: e1, clause: c1, given: { tier: gold, subtotal: 200.00, coupon_pct: 20 },"
        " expect: { total: 144.00 }, source: human }\n"
    )
    ledger = make_ledger(examples=examples)
    runner = FakeRunner(value_reply(record(total=decimal("144.00"), discount=decimal("0.00"))))

    check = check_clause(ledger, "c1", runner)  # O2.12

    assert check.result == "pass"
    assert check.unchecked_fields == ("discount",)


@pytest.mark.parametrize(
    "outputs",
    [
        pytest.param(record(total=decimal("144.00")), id="missing-output"),
        pytest.param(
            record(total=decimal("144.00"), discount=decimal("56.00"), extra=decimal("1.00")), id="extra-output"
        ),
    ],
)
def test_check_clause_outputs_other_than_the_declared_ones_fail(make_ledger, outputs):
    check = check_clause(make_ledger(), "c1", FakeRunner(value_reply(outputs)))

    assert check.result == "fail"


@pytest.mark.parametrize(
    ("reply", "result"),
    [
        pytest.param(error_reply("InvalidCoupon"), "pass", id="the-expected-error"),
        pytest.param(error_reply("OtherListed"), "fail", id="another-listed-error"),
        pytest.param(value_reply(record(total=decimal("1.00"), discount=decimal("0.00"))), "fail", id="a-value"),
    ],
)
def test_check_clause_expected_error_needs_that_error(make_ledger, reply, result):
    binding = (
        "      call: pricing:price\n      inputs: { n: { type: int } }\n"
        "      outputs: { total: { type: decimal, places: 2 }, discount: { type: decimal, places: 2 } }\n"
        "      errors: [InvalidCoupon, OtherListed]\n"
    )
    examples = "  - { id: e1, clause: c1, given: { n: 1 }, expect: { raises: InvalidCoupon }, source: human }\n"
    ledger = make_ledger(binding=binding, examples=examples)

    check = check_clause(ledger, "c1", FakeRunner(reply))  # O2.10

    assert check.result == result


def test_check_clause_unlisted_exception_is_an_error(make_ledger):
    check = check_clause(make_ledger(), "c1", FakeRunner(error_reply("ZeroDivisionError")))  # O2.11

    assert check.result == "error"
