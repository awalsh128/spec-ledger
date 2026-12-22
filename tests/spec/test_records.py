"""Record errors."""

import pytest

from spec_ledger.judging.checks import binding_hash
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.records import record_errors
from support import first_binding


def write_ledger(root, output="{ type: int }", expect="42", more="", n="21", input_type="{ type: int }"):
    path = root / "maths.ledger.yaml"
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        "    anchor: { file: maths.md, headings: [], hash: abc }\n    binding:\n"
        f"      call: maths:double\n      inputs: {{ n: {input_type} }}\n"
        f"      outputs: {{ out: {output} }}\n      errors: [TypeError]\n"
        "CONFIRMED"
        "examples:\n"
        f"  - {{ id: e1, clause: c1, given: {{ n: {n} }}, expect: {{ out: {expect} }}, source: human }}\n"
        f"{more}"
    )
    path.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(path))
    path.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return load_ledger(path)


SECOND = "  - { id: e2, clause: c1, given: { n: 1 }, expect: { out: 2 }, source: human }\n"


@pytest.mark.parametrize(
    "binding",
    [
        pytest.param("", id="missing"),
        pytest.param("    binding: c9\n", id="missing-reference"),
    ],
)
def test_required_binding_of_rejects_an_unbound_clause(tmp_path, binding):
    path = tmp_path / "maths.ledger.yaml"
    path.write_text(
        "version: 1\nclauses:\n"
        "  - id: c1\n"
        "    text: Doubling doubles.\n"
        "    anchor: { file: maths.md, headings: [], hash: abc }\n"
        f"{binding}",
        encoding="utf-8",
    )
    ledger = load_ledger(path)

    with pytest.raises(ValueError, match="c1: no binding"):
        ledger.required_binding_of(ledger.clauses[0])


@pytest.mark.parametrize(
    ("input_type", "n"),
    [
        pytest.param("{ type: list, items: { type: int, min: 0 } }", "[-5]", id="list-item-bound"),
        pytest.param("{ type: record, fields: { a: { type: int, max: 1 } } }", "{ a: 2 }", id="field-bound"),
        pytest.param("{ type: optional, of: { type: int, min: 0 } }", "-1", id="optional-bound"),
        pytest.param("{ type: optional, of: { type: float, max: NaN } }", "1", id="nested-nan-bound"),
    ],
)
def test_record_errors_bounds_apply_inside_composite_types(tmp_path, input_type, n):
    ledger = write_ledger(tmp_path, input_type=input_type, n=n)

    assert record_errors(ledger)


@pytest.mark.parametrize(
    "more",
    [
        pytest.param("invariants:\n  - { id: i1, clause: c9, text: out > 0 }\n", id="invariant-clause"),
        pytest.param("decisions:\n  - { id: d1, clause: c9, outcome: either }\n", id="decision-clause"),
        pytest.param(SECOND.replace("source: human", "source: 'decision:nope'"), id="source-decision"),
    ],
)
def test_record_errors_reference_to_a_missing_record_is_reported(tmp_path, more):
    assert record_errors(write_ledger(tmp_path, more=more))


def test_record_errors_floats_equal_at_their_precision_do_not_contradict(tmp_path):
    second = "  - { id: e2, clause: c1, given: { n: 21 }, expect: { out: 0.124 }, source: human }\n"

    ledger = write_ledger(tmp_path, output="{ type: float, places: 2 }", expect="0.121", more=second)

    assert record_errors(ledger) == []


def test_record_errors_unsupported_field_beside_a_bounded_one_does_not_crash(tmp_path):
    path = tmp_path / "shop.ledger.yaml"
    path.write_text(
        "version: 1\nclauses:\n  - id: c1\n    text: t\n"
        "    anchor: { file: shop.md, headings: [], hash: abc }\n"
        "    binding:\n      call: shop:price\n      inputs:\n        n: { type: record, fields: "
        "{ a: { type: decimal, places: 2, max: 10 }, b: { type: set } } }\n"
        "      outputs: { out: { type: int } }\n"
        "examples:\n"
        "  - { id: e1, clause: c1, given: { n: { a: 1.234, b: x } }, expect: { out: 1 }, source: human }\n",
        encoding="utf-8",
    )

    errors = record_errors(load_ledger(path))

    assert errors == []
