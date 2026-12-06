"""Q-208: what an unreadable spec blocks, and that a missing one is not the same thing.

Follows test_unreadable_spec.py (Q-199) and test_unreadable_spec_effects.py (Q-206). While a spec cannot be
read, nothing can be said about its clauses, so the person's confirmations and answers wait. A spec that is
gone from disk is different: its clauses may be confirmed as meant to go.
"""

import os

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE
from projects import SECOND_EXAMPLE, Project, right, wrong

from spec_ledger.ambiguity.questions import Question, store_search
from spec_ledger.cli import main
from spec_ledger.judging.report import report_project
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.review.confirm import confirm_binding, confirm_removed_check, confirm_removed_clause
from spec_ledger.review.pages import Page
from spec_ledger.spec.ledger import load_ledger

WITNESS = {"tier": "gold", "subtotal": "200.00", "coupon_pct": "21"}
LOWER = {"total": "142.00", "discount": "58.00"}
HIGHER = {"total": "143.00", "discount": "57.00"}


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def not_utf_8(project):
    project.spec.write_bytes(b"# Pricing\n\n\xff\xfe not UTF-8\n")


def no_permission(project):
    project.spec.chmod(0)
    if os.geteuid() == 0:
        pytest.skip("root reads a file whatever its mode")


DAMAGE = pytest.mark.parametrize("damage", [not_utf_8, no_permission], ids=["not-utf-8", "not-readable"])


def deleted_failure(project):
    """e1 and e2 fail, then e1 is deleted and a check sees it gone."""
    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE)
    project.check(wrong())
    project.write(examples=SECOND_EXAMPLE)
    project.check(wrong())


@DAMAGE
def test_confirm_binding_unreadable_spec_refuses_and_changes_nothing(project, damage):
    project.check(wrong())
    project.write(binding=DEMO_BINDING.replace("max: 10000", "max: 20000"))
    failures, ledger = project.recorded(), project.ledger.read_text(encoding="utf-8")

    damage(project)

    with pytest.raises(ValueError, match="cannot be read"):
        confirm_binding(project.root, "pricing.md", "c1")
    assert project.recorded() == failures
    assert project.ledger.read_text(encoding="utf-8") == ledger


@DAMAGE
def test_confirm_removed_check_unreadable_spec_refuses_and_keeps_the_failure(project, damage):
    deleted_failure(project)
    failures = project.recorded()

    damage(project)

    with pytest.raises(ValueError, match="cannot be read"):
        confirm_removed_check(project.root, "pricing.md", "c1", "e1")
    assert project.recorded() == failures


@DAMAGE
def test_answer_question_unreadable_spec_refuses_and_writes_nothing(project, damage):
    store_search(project.root, "pricing.md", "c1", load_ledger(project.ledger), [Question(WITNESS, (LOWER, HIGHER))])
    ledger = project.ledger.read_text(encoding="utf-8")

    damage(project)

    with pytest.raises(ValueError, match="cannot be read"):
        answer_question(project.root, "pricing.md", "c1", 0, Answer("picked", reading=0))
    assert project.ledger.read_text(encoding="utf-8") == ledger


@DAMAGE
def test_page_unreadable_spec_ledger_view_offers_no_confirmation(project, damage):
    deleted_failure(project)
    project.write(examples=SECOND_EXAMPLE, binding=DEMO_BINDING.replace("max: 10000", "max: 20000"))
    offered = Page(project.root, "token", right()).render("/")
    assert "/confirm/removed-check" in offered
    assert "/confirm/binding" in offered

    damage(project)

    body = Page(project.root, "token", right()).render("/")
    assert "/confirm/" not in body


@DAMAGE
def test_report_unreadable_spec_with_no_ledger_is_an_error_and_exits_non_zero(project, damage):
    project.ledger.unlink()

    damage(project)

    report = report_project(project.root, runner=right())
    assert report.exit_code != 0
    assert any(error.startswith(str(project.spec)) and "cannot be read" in error for error in report.errors)


@DAMAGE
def test_check_unreadable_spec_with_no_ledger_exits_non_zero(project, damage, capsys):
    project.ledger.unlink()

    damage(project)

    code = main(["check", str(project.root)], runner=right())

    assert code != 0
    assert "cannot be read" in capsys.readouterr().out


def test_confirm_removed_clause_spec_gone_from_disk_is_allowed_and_drops_the_failure(project):
    project.check(wrong())

    project.spec.unlink()

    confirm_removed_clause(project.root, "pricing.md", "c1")

    assert project.recorded() == []
