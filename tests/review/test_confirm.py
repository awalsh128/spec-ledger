"""What only the person's confirmation may change."""

import re

import pytest

from spec_ledger.ambiguity.questions import Question, search_for, store_search
from spec_ledger.judging.checks import binding_hash
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.review.confirm import confirm_binding, confirm_text
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec
from support import first_binding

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


def questions_of(project):
    ledger = ledger_of(project)
    binding = ledger.required_binding_of(ledger.clauses[0])
    search = search_for(project, "shipping.md", ledger, binding)
    assert search is not None
    return search.questions


def test_confirm_binding_other_than_the_one_shown_is_refused(project):
    with pytest.raises(ValueError, match="shown"):
        confirm_binding(project, "shipping.md", "c1", seen="another")


@pytest.mark.parametrize("keep", [(), ("d1",)], ids=["unticked", "ticked"])
def test_confirm_text_dismissal_silences_only_if_ticked_again(project, keep):
    answer_question(project, "shipping.md", "c1", 0, Answer("either"))
    (project / "shipping.md").write_text(CHANGED, encoding="utf-8")

    confirm_text(project, "shipping.md", ["c1"], keep=keep)

    assert [question.settled for question in questions_of(project)] == [bool(keep)]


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


@pytest.mark.parametrize("keep", [(), ("d1",)], ids=["unticked", "ticked"])
def test_confirm_text_covers_dismissals_of_other_clauses_on_the_function(project, keep):
    file_dismissal_under_a_second_clause_of_the_function(project)

    confirm_text(project, "shipping.md", ["c1"], keep=keep)

    assert [question.settled for question in questions_of(project)] == [bool(keep)]


@pytest.mark.parametrize(
    "call, stale",
    [("shipping:fee", True), ("shipping:other", False)],
    ids=["same function", "other function"],
)
def test_confirm_text_follows_the_function_a_written_out_binding_calls(project, call, stale):
    """c2 writes its own binding, unconfirmed, so it does not equal c1's."""
    file_dismissal_under_a_second_clause_of_the_function(project)
    path = project / "shipping.ledger.yaml"
    own = (
        f"    binding: {{ call: '{call}', inputs: {{ total: {{ type: int }} }}, "
        "outputs: { fee: { type: int } } }\n"
    )
    path.write_text(path.read_text(encoding="utf-8").replace("    binding: c1\n", own), encoding="utf-8")

    confirm_text(project, "shipping.md", ["c1"])

    assert ("stale" in ledger_of(project).decisions[0].fields) is stale


def test_confirm_text_does_not_revive_a_stale_decision_of_an_unchanged_clause(project):
    file_dismissal_under_a_second_clause_of_the_function(project)
    path = project / "shipping.ledger.yaml"
    written = path.read_text(encoding="utf-8").replace(
        "outcome: either", "outcome: either\n    stale: 'true'"
    )
    assert "stale" in written
    path.write_text(written, encoding="utf-8")

    confirm_text(project, "shipping.md", ["c1"], keep=["d1"])

    assert "stale" in ledger_of(project).decisions[0].fields


def test_confirm_text_tick_that_would_contradict_a_later_answer_is_refused(project):
    answer_question(project, "shipping.md", "c1", 0, Answer("picked", reading=0))
    path = project / "shipping.ledger.yaml"
    answered = path.read_text(encoding="utf-8")
    later = "  - { id: e9, clause: c1, given: { total: 100 }, expect: { fee: 5 }, source: human }\n"
    stale = re.sub(r"( +)outcome: picked\n", r"\1outcome: picked\n\1stale: 'true'\n", answered)
    path.write_text(stale.replace("examples:\n", f"examples:\n{later}"), encoding="utf-8")
    (project / "shipping.md").write_text(CHANGED, encoding="utf-8")
    before = path.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="same inputs"):
        confirm_text(project, "shipping.md", ["c1"], keep=["d1"])

    assert path.read_text(encoding="utf-8") == before


def test_confirm_text_unreadable_spec_raises_value_error_naming_the_spec(tmp_path):
    root, spec = tmp_path, tmp_path / "spec.md"
    spec.write_bytes(b"\xff\xfe")

    with pytest.raises(ValueError, match=r"spec\.md: cannot be read"):
        confirm_text(root, "spec.md", ["c1"])
