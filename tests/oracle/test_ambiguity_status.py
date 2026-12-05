"""O6.1 to O6.3: an open question makes a clause ambiguous until the records settle it.

A search is recorded the way `search` records one, in the disposable state directory. Settled means an
accepted example fixes the output at the question's input, or the records rule out all but one reading
(Q-161).
"""

import shutil

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE
from projects import CODE_1, SECOND_EXAMPLE, Project, right, wrong

from spec_ledger.spec.ledger import load_ledger
from spec_ledger.ambiguity.questions import Question, store_search

WITNESS = {"tier": "gold", "subtotal": "200.00", "coupon_pct": "21"}
LOWER = {"total": "142.00", "discount": "58.00"}
HIGHER = {"total": "143.00", "discount": "57.00"}
QUESTION = Question(inputs=WITNESS, readings=(LOWER, HIGHER))


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def search(project, *questions):
    store_search(project.root, "pricing.md", "c1", load_ledger(project.ledger), questions)


def at_witness(expect):
    return SECOND_EXAMPLE.replace("expect: { total: 144.00, discount: 56.00 }", f"expect: {expect}")


def test_report_open_question_is_ambiguous_with_the_current_tier_under_it(project):
    project.check(right())
    search(project, QUESTION)

    status = project.status()

    assert status.headline == "ambiguous"  # O6.1
    for part in ("ambiguous", "example-verified", "1 of 1", CODE_1[:12]):
        assert part in status.line
    assert [question.settled for question in status.questions] == [False]


def test_report_open_question_without_evidence_is_ambiguous_and_not_checked(project):
    search(project, QUESTION)

    status = project.status()

    assert status.headline == "ambiguous"
    assert "not checked" in status.line


def test_report_recorded_failure_outranks_an_open_question(project):
    project.check(wrong())
    search(project, QUESTION)

    assert project.status().headline == "failing"


@pytest.mark.parametrize(
    "records",
    [
        pytest.param({"examples": DEMO_EXAMPLE + SECOND_EXAMPLE}, id="example-fixes-the-output"),
        pytest.param(
            {"more": "invariants:\n  - { id: i1, clause: c1, text: discount != 58 }\n"},
            id="invariant-leaves-one-reading",
        ),
    ],
)
def test_report_question_the_records_settle_is_listed_but_not_ambiguous(project, records):
    search(project, QUESTION)

    project.write(**records)
    project.check(right())

    status = project.status()
    assert status.headline != "ambiguous"  # O6.2
    assert [question.settled for question in status.questions] == [True]


def test_report_example_that_does_not_fix_the_differing_fields_leaves_it_open(project):
    three_way = Question(inputs=WITNESS, readings=(LOWER, HIGHER, {"total": "143.00", "discount": "56.00"}))
    search(project, three_way)

    # Fixes the total, on which two readings agree.
    project.write(examples=DEMO_EXAMPLE + at_witness("{ total: 143.00 }"))
    project.check(right())

    assert [question.settled for question in project.status().questions] == [False]


def test_report_records_that_rule_out_every_reading_leave_it_open(project):
    search(project, QUESTION)

    project.write(more="invariants:\n  - { id: i1, clause: c1, text: discount < 57 }\n")

    assert [question.settled for question in project.status().questions] == [False]


def test_report_search_line_follows_what_is_known(project):
    assert "not searched" in project.status().line

    search(project)
    searched = project.status().line
    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE)
    stale = project.status().line
    shutil.rmtree(project.root / ".spec-ledger")

    assert "searched" in searched and "not searched" not in searched
    assert "searched before records changed" in stale
    assert "not searched" in project.status().line  # O6.3


def test_report_every_clause_sharing_the_binding_shows_the_open_question(project):
    second = (
        "  - id: c2\n    text: Coupons apply on top.\n"
        "    anchor: { file: pricing.md, headings: [Pricing], hash: x }\n    binding: c1\n"
    )
    project.write(binding=DEMO_BINDING)
    text = project.ledger.read_text().replace("examples:\n", f"{second}examples:\n")
    project.ledger.write_text(text, encoding="utf-8")

    search(project, QUESTION)

    assert [len(status.questions) for status in project.report().clauses] == [1, 1]


def dismissed(outcome):
    """An "either is fine" or "not a real question" answer on WITNESS, as the ledger records it."""
    return f"""\
decisions:
  - id: d1
    clause: c1
    outcome: {outcome}
    question: How do the discounts combine?
    witness: {{ given: {{ tier: gold, subtotal: 200.00, coupon_pct: 21 }} }}
    readings:
      - {{ name: lower, output: {{ total: 142.00, discount: 58.00 }} }}
      - {{ name: higher, output: {{ total: 143.00, discount: 57.00 }} }}
"""


@pytest.mark.parametrize("outcome", ["either", "not_real"])
def test_report_dismissed_question_found_again_is_not_ambiguous(project, outcome):
    project.write(more=dismissed(outcome))
    project.check(right())

    search(project, QUESTION)

    status = project.status()
    assert status.headline != "ambiguous"
    assert [question.settled for question in status.questions] == [True]


@pytest.mark.parametrize(
    "question",
    [
        pytest.param(
            Question(WITNESS, ({"total": "142.00", "discount": "58.00"}, {"total": "144.00", "discount": "56.00"})),
            id="different-amounts",
        ),
        pytest.param(
            Question(WITNESS, ({"total": "142.00", "discount": "58.00"}, {"total": "143.00", "discount": "58.00"})),
            id="different-fields",
        ),
        pytest.param(
            Question({**WITNESS, "coupon_pct": "22"}, (LOWER, HIGHER)),
            id="different-input",
        ),
    ],
)  # fmt: skip
def test_report_question_unlike_the_dismissed_one_is_ambiguous(project, question):
    project.write(more=dismissed("either"))
    project.check(right())

    search(project, question)

    assert project.status().headline == "ambiguous"
