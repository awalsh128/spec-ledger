"""The shipping project the review and ledger writer tests start from: one confirmed clause with one open
question."""

import pytest

from spec_ledger.ambiguity.questions import Question, search_for, store_search
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec
from support import write_confirmed

SPEC = "Orders of 100 or more ship free.\n\nFees are <never> negative.\n"

# The rule reworded, and nothing else left unmatched beside it.
CHANGED = "Orders of 200 or more ship free.\n"

LEDGER = """\
# Shipping, kept by hand.
version: 1
clauses:
  - id: c1
    text: Orders of 100 or more ship free.   # the threshold
    anchor: { file: shipping.md, headings: [], hash: HASH }
    binding:
      call: shipping:fee
      inputs: { total: { type: int, min: 0, max: 1000 } }
      outputs: { fee: { type: int } }
invariants:
  - { id: i1, clause: c1, text: fee >= 0 }
"""

QUESTION = Question({"total": "100"}, ({"fee": "0"}, {"fee": "5"}), counts=(2, 1))


@pytest.fixture
def project(tmp_path):
    (tmp_path / "shipping.md").write_text(SPEC, encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text(
        "specs: [shipping.md]\nsource_roots: [src]\n", encoding="utf-8"
    )
    text = LEDGER.replace("HASH", read_spec(SPEC).clauses[0].hash)
    text = text.replace("invariants:\n", "CONFIRMEDinvariants:\n")
    ledger = write_confirmed(tmp_path / "shipping.ledger.yaml", text)
    store_search(tmp_path, "shipping.md", "c1", ledger, [QUESTION])
    return tmp_path


def declare_total(project, declared):
    """The input's type rewritten by hand, so the binding is no longer the one confirmed."""
    path = project / "shipping.ledger.yaml"
    written = "total: { type: int, min: 0, max: 1000 }"
    text = path.read_text(encoding="utf-8")
    assert written in text
    path.write_text(text.replace(written, f"total: {declared}"), encoding="utf-8")


def ledger_of(project):
    return load_ledger(project / "shipping.ledger.yaml")


def questions_of(project):
    ledger = ledger_of(project)
    binding = ledger.required_binding_of(ledger.clauses[0])
    search = search_for(project, "shipping.md", ledger, binding)
    assert search is not None
    return search.questions


def file_dismissal_under_a_second_clause_of_the_function(project):
    """c2 shares c1's function, its text does not change, and the dismissal d1 is filed under it."""
    reading = read_spec(SPEC)
    second = (
        f"  - id: c2\n    text: Fees are <never> negative.\n"
        f"    anchor: {{ file: shipping.md, headings: [], hash: {reading.clauses[1].hash} }}\n"
        "    binding: c1\n"
    )
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("invariants:\n", second + "invariants:\n"))
    store_search(project, "shipping.md", "c1", load_ledger(path), [QUESTION])
    answer_question(project, "shipping.md", "c2", 0, Answer("either"))
    (project / "shipping.md").write_text("Orders of 200 or more ship free.\n\nFees are <never> negative.\n")
