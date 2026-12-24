"""What only the person's confirmation may change."""

import re

import pytest

from shipping_project import (
    CHANGED,
    declare_total,
    file_dismissal_under_a_second_clause_of_the_function,
    ledger_of,
    questions_of,
)
from spec_ledger.judging.failures import PROPERTY, Failure, failures_path, load_failures, update_failures
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.review.confirm import confirm_binding, confirm_text


def test_confirm_binding_other_than_the_one_shown_is_refused(project):
    with pytest.raises(ValueError, match="shown"):
        confirm_binding(project, "shipping.md", "c1", seen="another")


@pytest.mark.parametrize(
    ("declared", "fits", "does_not_fit"),
    [
        pytest.param("{ type: int, max: 10 }", "10", "11", id="number"),
        pytest.param("{ type: list, items: { type: int, max: 10 } }", ["10"], ["1", "11"], id="list"),
        pytest.param(
            "{ type: record, fields: { n: { type: int, min: 0 } } }", {"n": "0"}, {"n": "-1"}, id="record"
        ),
        pytest.param("{ type: optional, of: { type: int, max: 10 } }", "null", "11", id="optional"),
        pytest.param("{ type: decimal, places: 2 }", "1.25", "1.255", id="places"),
        pytest.param("{ type: int }", "1", "1.5", id="not-of-the-type"),
    ],
)
def test_confirm_binding_drops_stored_inputs_that_break_a_limit_at_any_depth(
    project, declared, fits, does_not_fit
):
    declare_total(project, declared)
    store_failing_inputs(project, fits, does_not_fit)

    confirm_binding(project, "shipping.md", "c1")

    (entry,) = load_failures(failures_path(project, "shipping.md"))
    assert [case["total"] for case in entry.replay["i1"][0]["cases"]] == [fits]


def store_failing_inputs(project, *values):
    """A recorded failure of the invariant i1, seen with each of `values` as the total."""
    failure = Failure(
        clause="c1",
        kind=PROPERTY,
        result="fail",
        failed=("i1",),
        deleted=(),
        flaky=(),
        detail="",
        binding_hash="",
        code_hash="",
        check_hash="",
        env_hash="",
        oracle_version="",
        recorded_at="2026-01-01T00:00:00+00:00",
        replay={"i1": [{"seeds": {"random": 1, "hash": 1}, "cases": [{"total": each} for each in values]}]},
    )
    update_failures(failures_path(project, "shipping.md"), lambda entries: (failure,))


@pytest.mark.parametrize("keep", [(), ("d1",)], ids=["unticked", "ticked"])
def test_confirm_text_dismissal_silences_only_if_ticked_again(project, keep):
    answer_question(project, "shipping.md", "c1", 0, Answer("either"))
    (project / "shipping.md").write_text(CHANGED, encoding="utf-8")

    confirm_text(project, "shipping.md", ["c1"], keep=keep)

    assert [question.settled for question in questions_of(project)] == [bool(keep)]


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
