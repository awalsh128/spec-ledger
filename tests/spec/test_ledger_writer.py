"""Editing a ledger without losing what is in it."""

import pytest

from shipping_project import QUESTION, ledger_of
from spec_ledger.ambiguity.questions import store_search
from spec_ledger.judging.failures import EXAMPLES, Failure, FailuresError, failures_path, update_failures
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.review.examples import add_example
from spec_ledger.review.proposals import accept_proposal, proposed
from spec_ledger.spec.ledger import LedgerError
from spec_ledger.spec.ledger_writer import edit_ledger

SPEC_NAME = "shipping.md"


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


def add_an_example(project):
    return add_example(project, SPEC_NAME, "c1", {"total": "50"}, {"fee": "0"}).example


def answer_the_question(project):
    answer_question(project, SPEC_NAME, "c1", 0, Answer("picked", reading=0))
    return ledger_of(project).examples[-1].id


def accept_a_clause(project):
    (block,) = proposed(project, SPEC_NAME)
    return accept_proposal(project, SPEC_NAME, block.hash)


@pytest.mark.parametrize("write", [add_an_example, answer_the_question])
def test_new_example_id_after_a_gap_is_the_highest_plus_one(project, write):
    path = project / "shipping.ledger.yaml"
    kept = "  - { id: %s, clause: c1, given: { total: %d }, expect: { fee: 0 }, source: human }\n"
    examples = "examples:\n" + kept % ("e1", 1) + kept % ("e3", 3)
    path.write_text(path.read_text(encoding="utf-8") + examples, encoding="utf-8")
    store_search(project, SPEC_NAME, "c1", ledger_of(project), [QUESTION])

    assert write(project) == "e4"


def test_new_clause_id_after_a_gap_is_the_highest_plus_one(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(
        path.read_text(encoding="utf-8") + "  - { id: i9, clause: c5, text: fee >= 0 }\n", encoding="utf-8"
    )

    assert accept_a_clause(project) == "c6"


def test_new_id_is_never_a_check_a_failure_lists_as_deleted(project):
    failure = Failure(
        clause="c1", kind=EXAMPLES, result="fail", failed=("e6",), deleted=("e7",), flaky=(), detail="",
        binding_hash="", code_hash="", check_hash="", env_hash="", oracle_version="",
        recorded_at="2026-01-01T00:00:00+00:00",
    )  # fmt: skip
    update_failures(failures_path(project, SPEC_NAME), lambda _: (failure,))

    assert answer_the_question(project) == "e8"


@pytest.mark.parametrize("write", [add_an_example, answer_the_question, accept_a_clause])
def test_new_id_with_an_unreadable_failures_file_is_refused_and_names_the_file(project, write):
    failures_path(project, SPEC_NAME).write_text("<<<<<<< HEAD\n", encoding="utf-8")
    ledger = (project / "shipping.ledger.yaml").read_text(encoding="utf-8")

    with pytest.raises(FailuresError, match=r"shipping\.failures\.yaml"):
        write(project)

    assert (project / "shipping.ledger.yaml").read_text(encoding="utf-8") == ledger
