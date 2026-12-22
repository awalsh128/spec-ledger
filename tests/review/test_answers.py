"""Writing the person's answers and taking dismissals back."""

import datetime

import pytest

from spec_ledger.ambiguity.questions import Question, search_for, store_search
from spec_ledger.judging.checks import binding_hash
from spec_ledger.review.answers import Answer, answer_question, remove_decision
from spec_ledger.spec.ledger import LedgerError, load_ledger
from spec_ledger.spec.reader import read_spec
from spec_ledger.spec.records import record_errors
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


def questions_of(project):
    ledger = ledger_of(project)
    binding = ledger.required_binding_of(ledger.clauses[0])
    search = search_for(project, "shipping.md", ledger, binding)
    assert search is not None
    return search.questions


def test_answer_question_pick_writes_an_example_and_a_decision_and_settles_it(project):
    answer_question(project, "shipping.md", "c1", 0, Answer("picked", reading=0))

    ledger = ledger_of(project)
    (example,) = ledger.examples
    (decision,) = ledger.decisions
    assert (example.given, example.expect, example.source) == ({"total": "100"}, {"fee": "0"}, "decision:d1")
    assert (decision.outcome, decision.fields["chosen"], decision.fields["rejected"]) == (
        "picked",
        "reading1",
        ["reading2"],
    )
    assert record_errors(ledger) == []
    assert [question.settled for question in questions_of(project)] == [True]


def test_answer_question_keeps_comments_and_what_was_there(project):
    before = (project / "shipping.ledger.yaml").read_text()

    answer_question(project, "shipping.md", "c1", 0, Answer("picked", reading=0))

    after = (project / "shipping.ledger.yaml").read_text()
    assert after.startswith(before)


@pytest.mark.parametrize("outcome", ["either", "not_real"])
def test_answer_question_dismissal_writes_no_example_and_can_be_taken_back(project, outcome):
    answer_question(project, "shipping.md", "c1", 0, Answer(outcome))
    assert (ledger_of(project).examples, [q.settled for q in questions_of(project)]) == ((), [True])

    remove_decision(project, "shipping.md", "d1")

    assert [question.settled for question in questions_of(project)] == [False]


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        pytest.param(Answer("picked", third={"fee": "-1"}), "i1", id="breaks-an-invariant"),
        pytest.param(Answer("picked", third={"fee": "free"}), "fee", id="wrong-type"),
        pytest.param(Answer("picked"), "choose", id="nothing-chosen"),
    ],
)
def test_answer_question_conflicting_answer_writes_nothing(project, answer, reason):
    before = (project / "shipping.ledger.yaml").read_text()

    with pytest.raises(ValueError, match=reason):
        answer_question(project, "shipping.md", "c1", 0, answer)

    assert (project / "shipping.ledger.yaml").read_text() == before


def test_answer_question_after_the_records_changed_is_refused(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text() + "  - { id: i2, clause: c1, text: fee <= 10 }\n")

    with pytest.raises(ValueError, match="changed"):
        answer_question(project, "shipping.md", "c1", 0, Answer("either"))


def test_answer_question_that_is_not_the_one_shown_is_refused(project):
    store_search(
        project, "shipping.md", "c1", ledger_of(project), [Question({"total": "7"}, QUESTION.readings)]
    )

    with pytest.raises(ValueError, match="shown"):
        answer_question(project, "shipping.md", "c1", 0, Answer("either"), seen=QUESTION.digest())

    assert ledger_of(project).decisions == ()


def test_answer_question_partial_expect_that_breaks_an_invariant_is_refused(project):
    path = project / "shipping.ledger.yaml"
    text = path.read_text().replace(
        "outputs: { fee: { type: int } }", "outputs: { fee: { type: int }, tax: { type: int } }"
    )
    path.write_text(text)
    readings = ({"fee": "0", "tax": "1"}, {"fee": "5", "tax": "1"})
    store_search(project, "shipping.md", "c1", ledger_of(project), [Question({"total": "100"}, readings)])

    with pytest.raises(ValueError, match="i1"):
        answer_question(project, "shipping.md", "c1", 0, Answer("picked", third={"fee": "-1"}))


def test_remove_decision_that_would_drop_a_comment_is_refused(project):
    answer_question(project, "shipping.md", "c1", 0, Answer("either"))
    path = project / "shipping.ledger.yaml"
    second = "  # why d2 was dismissed\n  - { id: d2, clause: c1, outcome: either }\n"
    path.write_text(path.read_text() + second)

    before = path.read_text()

    with pytest.raises(LedgerError, match="comment"):
        remove_decision(project, "shipping.md", "d1")

    assert path.read_text() == before


def test_answer_question_given_a_day_dates_the_decision_with_it(project):
    answer_question(project, "shipping.md", "c1", 0, Answer("either"), today=datetime.date(2026, 1, 2))

    assert ledger_of(project).decisions[0].fields["at"] == "2026-01-02"
