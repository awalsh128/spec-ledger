import pytest

from spec_ledger.ledger import LedgerError, load_ledger
from spec_ledger.values import ValueType

LEDGER = """\
version: 1
clauses:
  - id: c2
    text: Gold members get 10% off.
    anchor: { file: pricing.md, headings: [Pricing], hash: abc }
    binding:
      call: pricing:price
      inputs:
        tier: { type: enum, values: [standard, gold] }
        subtotal: { type: decimal, places: 2, min: 0, max: 10000 }
      outputs:
        total: { type: decimal, places: 2 }
      errors: [InvalidCoupon]
  - id: c4
    text: A discount is never negative.
    anchor: { file: pricing.md, headings: [Pricing], hash: def }
    binding: c2
examples:
  - id: e1
    clause: c2
    given: { tier: gold, subtotal: 200.00 }
    expect: { total: 180.00 }
    source: human
invariants:
  - { id: i1, clause: c4, text: total >= 0 }
"""


def write(tmp_path, text):
    path = tmp_path / "pricing.ledger.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_ledger_well_formed_file_gives_typed_records(tmp_path):
    ledger = load_ledger(write(tmp_path, LEDGER))

    price, discount = ledger.clauses
    assert price.binding.call == "pricing:price"
    assert price.binding.inputs["tier"] == ValueType("enum", values=("standard", "gold"))
    assert price.binding.inputs["subtotal"] == ValueType("decimal", places=2, min="0", max="10000")
    assert price.binding.confirmed is None
    assert discount.binding == "c2"
    assert ledger.invariants[0].text == "total >= 0"
    assert ledger.decisions == ()


def test_load_ledger_example_values_stay_as_written(tmp_path):
    ledger = load_ledger(write(tmp_path, LEDGER))

    assert ledger.examples[0].given == {"tier": "gold", "subtotal": "200.00"}
    assert ledger.examples[0].expect == {"total": "180.00"}


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        pytest.param("version: 1\nclauses: [{ id: c1 }]\n", "clauses[0]: missing text", id="missing-field"),
        pytest.param("version: 1\nexamples: nope\n", "examples: expected a list", id="wrong-shape"),
        pytest.param("version: 1\nextra: []\n", "unknown key extra", id="unknown-key"),
        pytest.param("version: [\n", "not valid YAML", id="broken-yaml"),
    ],
)
def test_load_ledger_malformed_file_raises_with_the_problem(tmp_path, text, problem):
    path = write(tmp_path, text)

    with pytest.raises(LedgerError) as raised:
        load_ledger(path)

    assert problem in str(raised.value)


def test_load_ledger_unsupported_type_is_kept_for_the_check_to_report(tmp_path):
    text = LEDGER.replace("{ type: enum, values: [standard, gold] }", "{ type: set }")

    ledger = load_ledger(write(tmp_path, text))

    assert ledger.clauses[0].binding.inputs["tier"] == ValueType("set")
