"""M8: items of design.md "Tests that could show this design wrong" that no earlier oracle test covers."""

import pytest
from conftest import DEMO_EXAMPLE
from functions import BINDING, INVARIANT, FunctionRunner, double
from projects import SECOND_EXAMPLE, Project, right, wrong

from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.review.confirm import confirm_removed_check
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.ambiguity.questions import Question, store_search
from spec_ledger.spec.records import record_errors

WITNESS = {"tier": "gold", "subtotal": "200.00", "coupon_pct": "21"}
OTHER_WITNESS = {"tier": "gold", "subtotal": "200.00", "coupon_pct": "22"}
LOWER = {"total": "142.00", "discount": "58.00"}
HIGHER = {"total": "143.00", "discount": "57.00"}


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def search(project, *questions):
    store_search(project.root, "pricing.md", "c1", load_ledger(project.ledger), questions)


def test_report_after_one_answer_the_question_the_same_candidates_split_on_stays_open(project):
    search(project, Question(WITNESS, (LOWER, HIGHER), (2, 1)), Question(OTHER_WITNESS, (LOWER, HIGHER), (2, 1)))

    answer_question(project.root, "pricing.md", "c1", 0, Answer("picked", reading=0))

    status = project.status()
    assert [question.settled for question in status.questions] == [True, False]
    assert status.headline == "ambiguous"


def test_answer_question_spec_already_says_writes_the_example_and_is_not_recorded_as_a_pick(project):
    search(project, Question(WITNESS, (LOWER, HIGHER)))

    answer_question(project.root, "pricing.md", "c1", 0, Answer("in_spec", reading=1))

    ledger = load_ledger(project.ledger)
    (decision,) = ledger.decisions
    assert decision.outcome == "in_spec"
    assert [(e.expect, e.source) for e in ledger.examples[1:]] == [(HIGHER, f"decision:{decision.id}")]
    assert record_errors(ledger) == []


def test_check_deleted_failing_check_stays_through_another_failure_and_its_clearing(project):
    failing_too = SECOND_EXAMPLE.replace("144.00, discount: 56.00", "1.00, discount: 1.00")
    project.write(examples=DEMO_EXAMPLE + failing_too)
    project.check(wrong())
    project.write(examples=failing_too)
    project.check(right())

    project.write(examples=SECOND_EXAMPLE)  # the other check now passes
    project.check(right())

    assert [entry["failed"] for entry in project.recorded()] == [["e1"]]
    assert project.status().headline == "failing"
    confirm_removed_check(project.root, "pricing.md", "c1", "e1")
    assert project.recorded() == []


def test_report_property_checked_clause_reads_out_of_date_after_the_code_changes(project):
    project.write(examples="", binding=BINDING, more=INVARIANT)
    project.check(FunctionRunner(double))
    changed = FunctionRunner(double)
    changed.code_hash = "2" * 64

    status = project.status(changed)

    assert status.headline == "unchecked"
    assert "out of date" in status.line
