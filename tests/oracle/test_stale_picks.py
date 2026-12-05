"""Q-176: a pick that went stale no longer settles its question, and stays out of sampling prompts.

Its decision and example stay in the ledger.
"""

import pytest
from conftest import DEMO_EXAMPLE
from projects import SECOND_EXAMPLE, Project

from spec_ledger.ledger import load_ledger
from spec_ledger.questions import Question, store_search
from spec_ledger.sampler import build_prompt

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
