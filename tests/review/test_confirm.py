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


INT = "{ type: int, min: 0, max: 10 }"
MONEY = "{ type: decimal, places: 2, min: 0, max: 10 }"


@pytest.mark.parametrize(
    ("declared", "kept", "dropped"),
    [
        pytest.param(INT, ["0", "1", "9", "10"], ["-1", "11"], id="int"),
        pytest.param(MONEY, ["0", "0.01", "9.99", "10"], ["-0.01", "10.01", "1.255"], id="decimal"),
        pytest.param(
            f"{{ type: list, items: {INT} }}",
            [[], ["0", "10"], ["1", "9"]],
            [["1", "-1"], ["1", "11"]],
            id="list-of-int",
        ),
        pytest.param(
            f"{{ type: record, fields: {{ n: {MONEY} }} }}",
            [{"n": "0"}, {"n": "0.01"}, {"n": "9.99"}, {"n": "10"}],
            [{"n": "-0.01"}, {"n": "10.01"}, {"n": "1.255"}],
            id="record-of-decimal",
        ),
        pytest.param(
            f"{{ type: optional, of: {INT} }}", ["null", "0", "1", "9", "10"], ["-1", "11"], id="optional-int"
        ),
        pytest.param(
            f"{{ type: list, items: {MONEY} }}",
            [["0"], ["0.01"], ["9.99"], ["10"]],
            [["-0.01"], ["10.01"]],
            id="list-of-decimal",
        ),
        pytest.param(
            "{ type: record, fields: { n: { type: int, min: few }, m: { type: int, max: 10 } } }",
            [{"n": "5", "m": "10"}],
            [{"n": "5", "m": "50"}],
            id="beside-a-limit-that-cannot-be-read",
        ),
        pytest.param(
            "{ type: int, min: few, max: 10 }",
            ["9", "10"],
            ["11", "50"],
            id="limit-after-one-that-cannot-be-read",
        ),
        pytest.param("{ type: int }", ["1"], ["1.5", ["1"]], id="not-of-the-type"),
    ],
)
def test_confirm_binding_drops_only_stored_inputs_that_break_a_limit_at_any_depth(
    project, declared, kept, dropped
):
    declare_total(project, declared)
    store_failing_inputs(project, *kept, *dropped)

    confirm_binding(project, "shipping.md", "c1")

    assert stored_inputs(project) == kept


SET, SMALL = "b: { type: set }", "a: { type: int, max: 10 }"


@pytest.mark.parametrize(
    ("declared", "stored"),
    [
        *(
            pytest.param(
                f"{{ type: record, fields: {{ {fields} }} }}", {"b": "x", "a": a}, id=f"type-{place}-{a}"
            )
            for place, fields in (("first", f"{SET}, {SMALL}"), ("last", f"{SMALL}, {SET}"))
            for a in ("abc", "50")
        ),
        pytest.param("{ type: int, max: lots }", "5", id="limit"),
        pytest.param("{ type: set }", "5", id="type"),
        pytest.param("{ type: optional, of: { type: int, max: lots } }", "5", id="limit-in-an-optional"),
        pytest.param("{ type: list, items: { type: set } }", ["5"], id="type-in-a-list"),
        pytest.param(
            "{ type: record, fields: { n: { type: int, min: few } } }", {"n": "5"}, id="limit-in-a-record"
        ),
    ],
)
def test_confirm_binding_that_cannot_be_read_keeps_the_stored_inputs(project, declared, stored):
    """The person can still mend the binding, and the failure must then be replayed."""
    declare_total(project, declared)
    store_failing_inputs(project, stored)

    confirm_binding(project, "shipping.md", "c1")

    assert stored_inputs(project) == [stored]


def stored_inputs(project):
    """The totals still to be replayed for the invariant i1."""
    (entry,) = load_failures(failures_path(project, "shipping.md"))
    return [case["total"] for sequence in entry.replay.get("i1", []) for case in sequence["cases"]]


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
