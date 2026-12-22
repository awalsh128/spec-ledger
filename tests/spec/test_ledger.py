import pytest

from spec_ledger.spec.ledger import Binding, LedgerError, load_ledger
from spec_ledger.spec.values import ValueType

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
    assert isinstance(price.binding, Binding)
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

    binding = ledger.clauses[0].binding
    assert isinstance(binding, Binding)
    assert binding.inputs["tier"] == ValueType("set")


@pytest.mark.parametrize(
    ("written", "replacement", "problem"),
    [
        pytest.param("min: 0,", "mim: 0,", "unknown key mim", id="type-key"),
        pytest.param(
            "errors: [InvalidCoupon]", "error: [InvalidCoupon]", "unknown key error", id="binding-key"
        ),
        pytest.param("source: human", "source: genrated", "source: expected human", id="source-typo"),
        pytest.param("source: human", "source:", "source: is empty", id="source-blank"),
        pytest.param("binding: c2", "binding: ~", "binding: is empty", id="binding-null"),
        pytest.param("min: 0,", "min: [0],", "min: expected text", id="min-list"),
        pytest.param(
            "places: 2, min", 'places: "\u00b2", min', "places: expected a whole number", id="places"
        ),
        pytest.param("id: e1", "id:", "id: is empty", id="blank-id"),
    ],
)
def test_load_ledger_misspelled_or_empty_value_is_not_silently_accepted(
    tmp_path, written, replacement, problem
):
    path = write(tmp_path, LEDGER.replace(written, replacement, 1))

    with pytest.raises(LedgerError) as raised:
        load_ledger(path)

    assert problem in str(raised.value)


@pytest.mark.parametrize("content", [None, b"\xff\xfe\x00"], ids=["missing", "not-utf8"])
def test_load_ledger_unreadable_file_raises_ledger_error(tmp_path, content):
    path = tmp_path / "pricing.ledger.yaml"
    if content is not None:
        path.write_bytes(content)

    with pytest.raises(LedgerError):
        load_ledger(path)
