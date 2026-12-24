"""When a question counts as settled, over records alone."""

import pytest

from spec_ledger.ambiguity.questions import Question, is_settled, search_for, store_search
from spec_ledger.spec.ledger import load_ledger

LEDGER = """\
version: 1
clauses:
  - id: c1
    text: Fees.
    anchor: { file: s.md, headings: [], hash: x }
    binding: &fee
      call: m:fee
      inputs: { at: { type: datetime } }
      outputs: { fee: { type: decimal, places: 2 } }
  - id: c2
    text: More about fees.
    anchor: { file: s.md, headings: [], hash: y }
    binding: *fee
"""
AT = {"at": "2026-01-01T00:00:00+00:00"}


def ledger_of(tmp_path, more=""):
    path = tmp_path / "s.ledger.yaml"
    path.write_text(LEDGER + more, encoding="utf-8")
    ledger = load_ledger(path)
    return ledger, ledger.required_binding_of(ledger.clauses[0])


@pytest.mark.parametrize(
    "records",
    [
        pytest.param("", id="no-records"),
        pytest.param(
            "invariants:\n  - { id: i1, clause: c1, text: fee >= 0 }\n", id="an-invariant-that-holds"
        ),
    ],
)
def test_is_settled_unreadable_reading_is_not_ruled_out_by_absent_records(tmp_path, records):
    ledger, binding = ledger_of(tmp_path, records)

    assert not is_settled(ledger, binding, AT, [{"fee": "1.00"}, {"fee": "1.005"}])


def test_is_settled_same_instant_at_another_offset_is_another_input(tmp_path):
    example = (
        "examples:\n  - { id: e1, clause: c1, given: { at: '2025-12-31T12:00:00-12:00' }, "
        "expect: { fee: 1.00 }, source: human }\n"
    )
    ledger, binding = ledger_of(tmp_path, example)

    assert not is_settled(ledger, binding, AT, [{"fee": "1.00"}, {"fee": "2.00"}])


def test_search_for_combines_searches_of_clauses_sharing_a_binding(tmp_path):
    ledger, binding = ledger_of(tmp_path)
    store_search(tmp_path, "s.md", "c1", ledger, [])
    store_search(tmp_path, "s.md", "c2", ledger, [Question(AT, ({"fee": "1.00"}, {"fee": "2.00"}))])

    found = search_for(tmp_path, "s.md", ledger, binding)

    assert found is not None
    assert [question.settled for question in found.questions] == [False]


DISMISSED = """\
decisions:
  - id: d1
    clause: c1
    outcome: either
    witness: { given: { at: "2026-01-01T00:00:00+00:00" } }
    readings:
      - { name: low, output: { fee: 1.00 } }
      - { name: high, output: { fee: 2.00 } }
"""


@pytest.mark.parametrize(
    ("fees", "settled"),
    [
        pytest.param(("1.00", "2.00"), True, id="the-dismissed-outputs"),
        pytest.param(("2", "1.0"), True, id="written-another-way"),
        pytest.param(("5.00", "6.00"), False, id="same-gap-new-outputs"),
        pytest.param(("1.00", "3.00"), False, id="one-new-output"),
    ],
)
def test_is_settled_dismissal_covers_only_the_outputs_dismissed(tmp_path, fees, settled):
    ledger, binding = ledger_of(tmp_path, DISMISSED)

    assert is_settled(ledger, binding, AT, [{"fee": fee} for fee in fees]) is settled


def test_is_settled_empty_readings_are_not_settled_by_a_dismissal(tmp_path):
    ledger, binding = ledger_of(tmp_path, DISMISSED)

    assert not is_settled(ledger, binding, AT, [])


OPTIONAL = """\
version: 1
clauses:
  - id: c1
    text: Notes.
    anchor: { file: s.md, headings: [], hash: x }
    binding:
      call: m:note
      inputs: { when: { type: list, items: { type: datetime } } }
      outputs: { note: { type: optional, of: { type: str } } }
      errors: [Bad]
decisions:
  - id: d1
    clause: c1
    outcome: either
    witness: { given: { when: ["2026-01-01T00:00:00+00:00"] } }
    readings:
      - { name: none, output: { note: null } }
      - { name: some, output: { note: x } }
      - { name: refused, output: { raises: Bad } }
"""
WHEN = {"when": ["2026-01-01T00:00:00+00:00"]}


@pytest.mark.parametrize(
    ("inputs", "readings", "settled"),
    [
        pytest.param(WHEN, [{"note": "x"}, {"raises": "Bad"}], True, id="dismissed-with-an-error"),
        pytest.param(WHEN, [{"note": ""}, {"note": "x"}], False, id="empty-text-is-not-no-value"),
        pytest.param(WHEN, [{"note": "null"}, {"note": "x"}], False, id="the-word-null-is-not-no-value"),
        pytest.param(
            {"when": ["2025-12-31T12:00:00-12:00"]},
            [{"note": "x"}, {"raises": "Bad"}],
            False,
            id="nested-date-time-at-another-offset",
        ),
    ],
)
def test_is_settled_dismissal_with_optional_and_nested_values(tmp_path, inputs, readings, settled):
    path = tmp_path / "s.ledger.yaml"
    path.write_text(OPTIONAL, encoding="utf-8")
    ledger = load_ledger(path)

    binding = ledger.required_binding_of(ledger.clauses[0])
    assert is_settled(ledger, binding, inputs, readings) is settled


@pytest.mark.parametrize("clause", ["[]", "{}", '"c2"'], ids=["list", "mapping", "another_clause"])
def test_search_for_entry_whose_clause_is_not_that_of_its_key_is_skipped(tmp_path, clause):
    path = tmp_path / "pricing.ledger.yaml"
    path.write_text(LEDGER, encoding="utf-8")
    ledger = load_ledger(path)
    (tmp_path / ".spec-ledger").mkdir()
    entry = (
        f'{{"spec": "pricing.md", "clause": {clause}, "state": "searched", '
        '"questions": [], "records_hash": "", "summary": ""}'
    )
    (tmp_path / ".spec-ledger" / "searches.json").write_text(
        f'{{"pricing.md::c1": {entry}}}', encoding="utf-8"
    )

    binding = ledger.required_binding_of(ledger.clauses[0])
    assert search_for(tmp_path, "pricing.md", ledger, binding) is None
