"""O4.1 to O4.3: the invariant language. Nothing in it is ever given to `eval`."""

from dataclasses import replace
from decimal import Decimal

import pytest
from conftest import DEMO_BINDING

from spec_ledger.spec.invariants import InvariantError, parse_invariant
from spec_ledger.spec.ledger import Invariant
from spec_ledger.spec.records import record_errors

SUBTOTAL, DISCOUNT = Decimal("200.00"), Decimal("56.00")


@pytest.fixture
def binding(make_ledger):
    return make_ledger().clauses[0].binding


def holds(text, binding, inputs=None, outputs=None):
    given = {"tier": "gold", "subtotal": SUBTOTAL, "coupon_pct": 20, **(inputs or {})}
    returned = {"total": Decimal("144.00"), "discount": DISCOUNT, **(outputs or {})}
    return parse_invariant(text, binding).evaluate(given, returned)


@pytest.mark.parametrize(
    ("text", "result"),
    [
        pytest.param("discount >= 0 and discount <= subtotal", True, id="comparisons"),
        pytest.param("total + discount == subtotal", True, id="arithmetic"),
        pytest.param("not (total > subtotal) or coupon_pct == 0", True, id="boolean"),
        pytest.param("0 <= discount <= subtotal", True, id="chained"),
        pytest.param("abs(total - subtotal) == max(discount, 0)", True, id="abs-max"),
        pytest.param("min(total, subtotal) == total and len(tier) == 4", True, id="min-len"),
        pytest.param("0.1 + 0.2 == 0.3", True, id="exact-literals"),
        pytest.param("tier == 'standard'", False, id="false"),
    ],
)
def test_parse_invariant_allowed_expression_evaluates(binding, text, result):
    assert holds(text, binding) is result  # O4.1


@pytest.mark.parametrize(
    "text",
    [
        "__import__('os')",
        "total.real > 0",
        "(x := 1) > 0",
        "(lambda: 1)() == 1",
        "open('f') == 0",
        "total[0] == 1",
        "sum([x for x in (total,)]) > 0",
        "unknown > 0",
        "round(total) == 144",
        "abs(x=total) > 0",
        "total if tier else discount",
        "f'{total}' == '144'",
        "total in (1, 2)",
        "total is None or True",
        "total >",
        "",
        "total",
    ],
)
def test_parse_invariant_anything_else_is_rejected_at_load(binding, text):
    with pytest.raises(InvariantError):  # O4.2
        parse_invariant(text, binding)


def test_record_errors_rejected_invariant_is_a_record_error(make_ledger):
    ledger = make_ledger(examples="", binding=DEMO_BINDING)
    ledger = replace(ledger, invariants=(Invariant("i1", "c1", "open('x')"),))

    assert any("i1" in error for error in record_errors(ledger))


@pytest.mark.parametrize(
    ("text", "result"),
    [("out_subtotal < subtotal", True), ("subtotal == 200", True)],
)
def test_parse_invariant_output_sharing_an_input_name_takes_a_prefix(make_ledger, text, result):
    shared = DEMO_BINDING.replace("        total: { type", "        subtotal: { type")
    binding = make_ledger(binding=shared, examples="").clauses[0].binding

    value = parse_invariant(text, binding).evaluate(
        {"tier": "gold", "subtotal": SUBTOTAL, "coupon_pct": 20},
        {"subtotal": Decimal("144.00"), "discount": DISCOUNT},
    )

    assert value is result  # O4.3


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("total / (discount - discount) > 0", id="divide-by-zero"),
        pytest.param("total + rate > 0", id="mixing-decimal-and-float"),
        pytest.param("total > missing", id="comparing-none"),
        pytest.param("subtotal ** subtotal ** subtotal > 0", id="huge-power"),
    ],
)
def test_evaluate_failure_is_an_error_never_a_skip(make_ledger, text):
    extra = DEMO_BINDING.replace(
        "      outputs:\n",
        "      outputs:\n        rate: { type: float, places: 2 }\n"
        "        missing: { type: optional, of: { type: int } }\n",
    )
    binding = make_ledger(binding=extra, examples="").clauses[0].binding
    invariant = parse_invariant(text, binding)

    with pytest.raises(InvariantError):  # O4.4
        invariant.evaluate(
            {"tier": "gold", "subtotal": SUBTOTAL, "coupon_pct": 20},
            {"total": Decimal("1.00"), "discount": DISCOUNT, "rate": 0.5, "missing": None},
        )
