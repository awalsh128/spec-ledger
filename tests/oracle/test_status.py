"""O3.4, O3.5, O3.17 to O3.20: the status table and what a status line says."""

from decimal import Decimal

import pytest
from conftest import DEMO_EXAMPLE
from functions import FunctionRunner
from projects import CODE_1, CODE_2, SECOND_EXAMPLE, Project, right, wrong

from spec_ledger.judging.status import Facts, headline

ROWS = (
    "source_changed",
    "failing",
    "ambiguous",
    "property_checked",
    "example_verified",
    "human_confirmed",
)
PICKED = "decisions:\n  - { id: d1, clause: c1, outcome: picked }\n"
PICKED_EXAMPLE = DEMO_EXAMPLE.replace("source: human", "source: 'decision:d1'")


def facts(*true):
    return Facts(**{row: row in true for row in ROWS})


@pytest.mark.parametrize("row", ROWS)
def test_headline_a_row_alone_is_the_headline(row):
    assert headline(facts(row)) == row  # O3.4


@pytest.mark.parametrize(("earlier", "later"), list(zip(ROWS, ROWS[1:])))
def test_headline_the_earlier_of_two_rows_wins(earlier, later):
    assert headline(facts(earlier, later)) == earlier


def test_headline_nothing_is_unchecked():
    assert headline(facts()) == "unchecked"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def test_report_before_any_check_says_not_checked(project):
    status = project.status()

    assert status.headline == "unchecked"
    assert "not checked" in status.line  # O3.5


def test_report_verified_line_names_its_tier_count_and_code_hash(project):
    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE)

    project.check(right())

    status = project.status()
    assert status.headline == "example_verified"
    for part in ("example-verified", "2 of 2", CODE_1[:12]):
        assert part in status.line


def test_report_verified_line_counts_sources_and_disclaims_authorship(project):
    project.write(examples=PICKED_EXAMPLE + SECOND_EXAMPLE, more=PICKED)

    project.check(right())

    line = project.status().line  # O3.20
    for part in ("1 human", "1 from an answer", "authorship is not established", "clock"):
        assert part in line


def test_report_failing_line_names_its_code_hash(project):
    project.check(wrong())

    status = project.status()

    assert status.headline == "failing"
    assert CODE_1[:12] in status.line


def test_report_out_of_date_line_names_the_old_hash_and_the_key_that_changed(project):
    project.check(right())

    status = project.status(right(code=CODE_2))

    for part in ("pass", CODE_1[:12], "code"):
        assert part in status.line


class InvalidCoupon(Exception):
    pass


def only_the_example(tier, subtotal, coupon_pct):
    if (tier, str(subtotal), coupon_pct) != ("gold", "200.00", 20):
        raise InvalidCoupon
    return {"total": Decimal("144.00"), "discount": Decimal("56.00")}


def test_report_invariant_without_a_pass_is_noted_and_not_property_checked(project):
    project.write(more="invariants:\n  - { id: i1, clause: c1, text: total >= 0 }\n")

    project.check(FunctionRunner(only_the_example))

    status = project.status(FunctionRunner(only_the_example))
    assert status.headline == "example_verified"
    assert "i1" in status.line
    assert "too few" in status.line


def test_report_text_changed_in_the_spec_is_source_changed_and_keeps_the_failure_visible(project):
    project.check(wrong())

    project.spec.write_text("# Pricing\n\nGold members get 15% off.\n", encoding="utf-8")

    report = project.report()
    (status,) = report.clauses
    assert status.headline == "source_changed"
    assert "fail" in status.line
    assert report.exit_code != 0


def test_report_picked_decision_with_no_evidence_is_human_confirmed(project):
    project.write(examples=PICKED_EXAMPLE, more=PICKED)

    status = project.status()

    assert status.headline == "human_confirmed"  # O3.17
    assert "not checked" in status.line


def test_report_picked_decision_without_its_example_is_not_human_confirmed(project):
    project.write(examples="", more=PICKED)

    assert project.status().headline == "unchecked"


def test_report_picked_decision_with_out_of_date_evidence_is_not_human_confirmed(project):
    project.write(examples=PICKED_EXAMPLE, more=PICKED)
    project.check(right())

    status = project.status(right(code=CODE_2))

    assert status.headline == "unchecked"
    assert "out of date" in status.line


def test_report_fresh_ignores_a_stored_pass(project):
    project.check(right())

    # Nothing the keys cover has changed, so only running again can show the stored pass is false.
    status = project.status(wrong(), fresh=True)

    assert status.headline == "failing"  # O3.18


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda p: p.ledger.write_text(p.ledger.read_text() + "\n"), id="modified"),
        pytest.param(lambda p: p.spec.write_text(p.spec.read_text() + "\n"), id="spec-modified"),
        pytest.param(lambda p: (p.root / "spec-ledger.yaml").write_text(
            "specs: [pricing.md]\nsource_roots: [src]\n# x\n"), id="configuration"),
        pytest.param(lambda p: p.failures.write_text("version: 1\nfailures: []\n"), id="untracked"),
    ],
)  # fmt: skip
def test_report_uncommitted_record_is_flagged_without_changing_the_headline(project, change):
    project.commit()
    project.check(right())

    change(project)

    status = project.status()  # O3.19
    assert "records not committed" in status.flags
    assert status.headline == "example_verified"


def test_report_committed_records_carry_no_flag(project):
    project.commit()
    project.check(right())

    assert project.status().flags == ()


def test_report_outside_a_repository_says_changes_cannot_be_checked(project):
    project.check(right())

    status = project.status()

    assert "record changes cannot be checked" in status.flags
    assert status.headline == "example_verified"
