"""The invariant language."""

from spec_ledger.spec.invariants import parse_invariant
from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import ValueType

BINDING = Binding("shipping:fee", {"n": ValueType("int")}, {"fee": ValueType("int")}, (), None)


def test_evaluate_deeply_nested_and_not_reaches_a_result():
    # Regression: PR 24 re-review. One more stack frame for each boolean level overflowed here.
    text = "n > 0"
    for _ in range(100):
        text = "n > 0 and " + "not " * 8 + f"({text})"

    result = parse_invariant(text, BINDING).evaluate({"n": 1}, {"fee": 0})

    assert result is True
