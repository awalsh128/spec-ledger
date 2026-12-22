"""Editing a ledger without losing what is in it."""

import pytest

from spec_ledger.ambiguity.questions import Question, store_search
from spec_ledger.judging.checks import binding_hash
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.spec.ledger import LedgerError, load_ledger
from spec_ledger.spec.ledger_writer import edit_ledger
from spec_ledger.spec.reader import read_spec
from support import first_binding

SPEC = "Orders of 100 or more ship free.\n\nFees are <never> negative.\n"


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
    written = LEDGER.replace("HASH", read_spec(SPEC).clauses[0].hash)
    path = tmp_path / "shipping.ledger.yaml"
    path.write_text(written, encoding="utf-8")
    digest = binding_hash(first_binding(path))
    path.write_text(
        written.replace(
            "      outputs: { fee: { type: int } }\n",
            f"      outputs: {{ fee: {{ type: int }} }}\n      confirmed: {digest}\n",
        ),
        encoding="utf-8",
    )
    store_search(tmp_path, "shipping.md", "c1", load_ledger(path), [QUESTION])
    return tmp_path


def test_edit_ledger_file_changed_during_the_write_is_refused(project):
    path = project / "shipping.ledger.yaml"
    calls = []

    def change(document):
        if not calls:
            path.write_text("version: 1\n", encoding="utf-8")
        calls.append(document)

    with pytest.raises(LedgerError, match="changed"):
        edit_ledger(path, change)

    assert path.read_text() == "version: 1\n"


def test_edit_ledger_change_made_since_the_caller_read_is_refused(project):
    path = project / "shipping.ledger.yaml"

    with pytest.raises(LedgerError, match="changed"):
        edit_ledger(path, lambda document: None, read="version: 1\n")


def test_edit_ledger_keeps_windows_line_endings(project):
    path = project / "shipping.ledger.yaml"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

    answer_question(project, "shipping.md", "c1", 0, Answer("either"))

    written = path.read_bytes()
    assert written.count(b"\r\n") == written.count(b"\n")
