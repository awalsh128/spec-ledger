"""O2.22: a ledger that is invalid or contradicts itself is a record error, and nothing passes."""

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE, FakeRunner

from spec_ledger.judging.checks import check_clause
from spec_ledger.spec.records import record_errors

SECOND_EXAMPLE = DEMO_EXAMPLE.replace("id: e1", "id: e2")


def test_record_errors_demo_ledger_has_none(make_ledger):
    assert record_errors(make_ledger()) == []


def test_record_errors_compatible_examples_with_the_same_given_are_allowed(make_ledger):
    partial = SECOND_EXAMPLE.replace("{ total: 144.00, discount: 56.00 }", "{ total: 144.0 }")

    assert record_errors(make_ledger(examples=DEMO_EXAMPLE + partial)) == []


@pytest.mark.parametrize(
    ("binding", "examples"),
    [
        pytest.param(
            DEMO_BINDING, DEMO_EXAMPLE.replace("{ total: 144.00, discount: 56.00 }", "{}"), id="empty-expect"
        ),
        pytest.param(
            DEMO_BINDING,
            DEMO_EXAMPLE + SECOND_EXAMPLE.replace("total: 144.00", "total: 140.00"),
            id="same-given-incompatible-expect",
        ),
        pytest.param(
            DEMO_BINDING,
            DEMO_EXAMPLE + SECOND_EXAMPLE.replace("{ total: 144.00, discount: 56.00 }", "{ raises: InvalidCoupon }"),
            id="same-given-value-and-error",
        ),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("144.00", "NaN"), id="nan-in-expect"),
        pytest.param(DEMO_BINDING.replace("max: 10000", "max: Infinity"), DEMO_EXAMPLE, id="infinite-domain"),
        pytest.param(
            DEMO_BINDING,
            DEMO_EXAMPLE.replace("{ total: 144.00, discount: 56.00 }", "{ raises: Unlisted }"),
            id="raises-not-in-binding",
        ),
        pytest.param(DEMO_BINDING.replace("discount:", "raises:"), "", id="output-named-raises"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE + DEMO_EXAMPLE, id="duplicate-id"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("coupon_pct: 20", "coupon_pct: 101"), id="above-domain"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("subtotal: 200.00", "subtotal: -0.01"), id="below-domain"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("tier: gold", "tier: silver"), id="not-in-enum"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("tier: gold, ", ""), id="missing-input"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("total: 144.00", "totals: 144.00"), id="unknown-output"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("144.00", "144.001"), id="too-many-places"),
        pytest.param(DEMO_BINDING, DEMO_EXAMPLE.replace("clause: c1", "clause: c9"), id="unknown-clause"),
    ],
)
def test_check_clause_record_error_is_reported_and_nothing_runs(make_ledger, binding, examples):
    ledger = make_ledger(binding=binding, examples=examples)
    runner = FakeRunner()

    errors = record_errors(ledger)
    check = check_clause(ledger, "c1", runner)

    assert errors
    assert check.result == "record_error"
    assert runner.requests == []


@pytest.mark.parametrize("coupon_pct", [0, 100], ids=["at-minimum", "at-maximum"])
def test_record_errors_domain_limits_are_inside_the_domain(make_ledger, coupon_pct):
    examples = DEMO_EXAMPLE.replace("coupon_pct: 20", f"coupon_pct: {coupon_pct}")

    assert record_errors(make_ledger(examples=examples)) == []
