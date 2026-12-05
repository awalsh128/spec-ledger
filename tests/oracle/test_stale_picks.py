"""Q-176 and Q-179: until it is ticked again, a stale pick's example counts for nothing. It does not
settle its question, go into a sampling prompt, get judged or block a different answer.

Its decision and example stay in the ledger, and a failure already recorded for it stays recorded.
"""

import pytest
from conftest import DEMO_EXAMPLE
from projects import SECOND_EXAMPLE, Project, right

from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.ambiguity.questions import Question, store_search
from spec_ledger.spec.records import record_errors
from spec_ledger.ambiguity.sampler import build_prompt

WITNESS = {"tier": "gold", "subtotal": "200.00", "coupon_pct": "21"}
PICKED = {"total": "143.00", "discount": "57.00"}
OTHER = {"total": "142.00", "discount": "58.00"}
PICKED_EXAMPLE = SECOND_EXAMPLE.replace(
    "expect: { total: 144.00, discount: 56.00 }", "expect: { total: 143.00, discount: 57.00 }"
).replace("source: human", "source: 'decision:d1'")


def decision(stale):
    mark = ", stale: 'true'" if stale else ""
    return f"decisions:\n  - {{ id: d1, clause: c1, outcome: picked, witness: e2{mark} }}\n"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


@pytest.mark.parametrize(("stale", "settled"), [(False, True), (True, False)], ids=["standing", "stale"])
def test_report_pick_settles_its_question_only_until_it_goes_stale(project, stale, settled):
    project.write(examples=DEMO_EXAMPLE + PICKED_EXAMPLE, more=decision(stale))
    store_search(project.root, "pricing.md", "c1", load_ledger(project.ledger), [Question(WITNESS, (PICKED, OTHER))])

    status = project.status()

    assert [question.settled for question in status.questions] == [settled]
    assert (status.headline == "ambiguous") is not settled


@pytest.mark.parametrize(("stale", "shown"), [(False, True), (True, False)], ids=["standing", "stale"])
def test_build_prompt_holds_a_picked_example_only_until_the_pick_goes_stale(project, stale, shown):
    project.write(examples=DEMO_EXAMPLE + PICKED_EXAMPLE, more=decision(stale))

    prompt = build_prompt(load_ledger(project.ledger), "c1", variant=0)

    assert ("143.00" in prompt) is shown
    assert "144.00" in prompt  # an example no decision wrote stays


@pytest.mark.parametrize(("stale", "result"), [(False, "fail"), (True, "pass")], ids=["standing", "stale"])
def test_check_judges_a_picked_example_only_until_the_pick_goes_stale(project, stale, result):
    project.write(examples=DEMO_EXAMPLE + PICKED_EXAMPLE, more=decision(stale))

    (check,) = project.check(right())

    assert check.result == result


@pytest.mark.parametrize(("stale", "refused"), [(False, True), (True, False)], ids=["standing", "stale"])
def test_record_errors_a_picked_example_contradicts_only_until_the_pick_goes_stale(project, stale, refused):
    other = SECOND_EXAMPLE.replace("id: e2", "id: e3")  # the same inputs, expecting 144.00
    project.write(examples=PICKED_EXAMPLE + other, more=decision(stale))

    errors = record_errors(load_ledger(project.ledger))

    assert bool(errors) is refused


def test_answer_question_after_a_stale_pick_accepts_a_different_reading(project):
    project.write(examples=DEMO_EXAMPLE + PICKED_EXAMPLE, more=decision(stale=True))
    store_search(project.root, "pricing.md", "c1", load_ledger(project.ledger), [Question(WITNESS, (PICKED, OTHER))])

    answer_question(project.root, "pricing.md", "c1", 0, Answer("picked", reading=1))

    ledger = load_ledger(project.ledger)
    assert [e.id for e in ledger.examples] == ["e1", "e2", "e3"]
    assert ledger.examples[2].expect == OTHER
    assert record_errors(ledger) == []


def test_check_keeps_a_failure_recorded_before_the_pick_went_stale(project):
    project.write(examples=DEMO_EXAMPLE + PICKED_EXAMPLE, more=decision(stale=False))
    project.check(right())

    project.write(examples=DEMO_EXAMPLE + PICKED_EXAMPLE, more=decision(stale=True))
    project.check(right())

    assert [entry["failed"] for entry in project.recorded()] == [["e2"]]
    assert project.status().headline == "failing"
