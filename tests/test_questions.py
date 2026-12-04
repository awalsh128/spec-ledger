"""When a question counts as settled, over records alone."""

import pytest

from spec_ledger.ledger import load_ledger
from spec_ledger.questions import Question, is_settled, search_for, store_search
from spec_ledger.records import binding_of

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
    return ledger, binding_of(ledger, ledger.clauses[0])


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
