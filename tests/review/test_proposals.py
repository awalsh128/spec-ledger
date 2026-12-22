"""Accepting and discarding proposed clauses."""

import pytest

from spec_ledger.ambiguity.questions import Question, store_search
from spec_ledger.judging.checks import binding_hash
from spec_ledger.review.proposals import accept_proposal, discard_proposal, discard_proposals, proposed
from spec_ledger.spec.ledger import load_ledger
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


def ledger_of(project):
    return load_ledger(project / "shipping.ledger.yaml")


def test_accept_proposal_adds_the_block_as_the_next_clause(project):
    (block,) = proposed(project, "shipping.md")

    assert accept_proposal(project, "shipping.md", block.hash) == "c2"

    assert ledger_of(project).clauses[1].text == "Fees are <never> negative."
    assert proposed(project, "shipping.md") == []


def test_accept_proposal_text_sent_with_crlf_line_breaks_is_stored_with_lf(project):
    (block,) = proposed(project, "shipping.md")

    accept_proposal(
        project, "shipping.md", block.hash, "**WHEN** a fee is set\r\n**THEN** it is not negative"
    )

    assert ledger_of(project).clauses[1].text == "**WHEN** a fee is set\n**THEN** it is not negative"


def test_discard_proposal_is_remembered_until_the_state_is_deleted(project):
    (block,) = proposed(project, "shipping.md")

    discard_proposal(project, "shipping.md", block.hash)

    assert proposed(project, "shipping.md") == []


def test_discard_proposals_several_blocks_are_all_remembered(project):
    (project / "shipping.md").write_text(SPEC + "\nExtra one.\n\nExtra two.\n", encoding="utf-8")
    blocks = proposed(project, "shipping.md")

    discard_proposals(project, "shipping.md", [block.hash for block in blocks])

    assert len(blocks) == 3
    assert proposed(project, "shipping.md") == []


def test_accept_proposal_never_reuses_an_id_a_record_still_names(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text() + "  - { id: i9, clause: c2, text: fee >= 0 }\n")
    (block,) = proposed(project, "shipping.md")

    assert accept_proposal(project, "shipping.md", block.hash) == "c3"


def test_proposed_unreadable_spec_raises_value_error_naming_the_spec(tmp_path):
    (tmp_path / "spec.md").write_bytes(b"\xff\xfe")

    with pytest.raises(ValueError, match=r"spec\.md: cannot be read"):
        proposed(tmp_path, "spec.md")


def test_discard_proposals_digest_no_longer_proposed_is_not_remembered(project):
    (block,) = proposed(project, "shipping.md")
    accept_proposal(project, "shipping.md", block.hash)

    discard_proposals(project, "shipping.md", [block.hash])

    path = project / ".spec-ledger" / "discarded.json"
    assert block.hash not in (path.read_text() if path.exists() else "")
