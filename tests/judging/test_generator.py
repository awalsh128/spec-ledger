"""Cases made from a binding's domain."""

import pytest

from spec_ledger.judging.generator import generate_cases, list_domain
from support import first_binding, write_project


@pytest.mark.parametrize(
    "input_type",
    [
        "{ type: bool }",
        "{ type: decimal, places: 2, min: -1.5, max: 1.5 }",
        "{ type: float, places: 3, max: 0 }",
        "{ type: date, min: 2026-01-01, max: 2026-12-31 }",
        "{ type: datetime }",
        "{ type: str }",
        "{ type: list, items: { type: int, min: 5 } }",
        "{ type: record, fields: { a: { type: bool }, b: { type: optional, of: { type: str } } } }",
        "{ type: optional, of: { type: enum, values: [x, y] } }",
    ],
)
def test_generate_cases_stay_in_the_domain_and_read_back_from_their_written_form(tmp_path, input_type):
    from spec_ledger.judging.generator import to_written

    root = write_project(tmp_path / "p", "", input_type=input_type)
    binding = first_binding(root / "maths.ledger.yaml")

    cases = generate_cases(binding, seed=3, count=60)

    value_type = binding.inputs["n"]
    assert cases
    for case in cases:
        assert value_type.parse(to_written(case["n"])) == case["n"]
        if value_type.min is not None:
            assert case["n"] >= value_type.parse(value_type.min)
        if value_type.max is not None:
            assert case["n"] <= value_type.parse(value_type.max)


@pytest.mark.parametrize(
    ("input_type", "size"),
    [
        ("{ type: int, min: 1, max: 99 }", 99),
        ("{ type: int, min: 1, max: 100 }", None),
        ("{ type: str }", None),
    ],
)
def test_list_domain_lists_only_domains_smaller_than_a_hundred(tmp_path, input_type, size):
    root = write_project(tmp_path / "p", "", input_type=input_type)

    domain = list_domain(first_binding(root / "maths.ledger.yaml"))

    assert (None if domain is None else len(domain)) == size
