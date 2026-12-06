"""Q-184: a failure recorded for a pick that then went stale is shown as a stale pick and kept.

Q-186: a stale pick's example is not held to the binding's format.
"""

import pytest
from conftest import DEMO_EXAMPLE
from projects import Project, right
from test_stale_picks import PICKED_EXAMPLE, decision

from spec_ledger.review.confirm import confirm_removed_check
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.records import record_errors

# `tier` is not one of the binding's values.
MISFIT_EXAMPLE = PICKED_EXAMPLE.replace("tier: gold", "tier: bronze")


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def write(project, stale, examples=DEMO_EXAMPLE + PICKED_EXAMPLE):
    project.write(examples=examples, more=decision(stale))


@pytest.fixture
def failed_then_stale(project):
    """e2 fails while its pick stands; then the pick goes stale and a check sees it."""
    write(project, stale=False)
    project.check(right())
    write(project, stale=True)
    project.check(right())
    return project


def failed_names(project):
    return [(entry["failed"], entry.get("deleted") or []) for entry in project.recorded()]


def test_report_failure_of_a_stale_pick_is_shown_as_stale_not_deleted(failed_then_stale):
    status = failed_then_stale.status()

    assert status.headline == "failing"
    assert "stale pick: e2" in status.line
    assert "deleted" not in status.line
    assert failed_names(failed_then_stale) == [(["e2"], [])]


def test_confirm_removed_check_of_a_stale_pick_still_in_the_ledger_is_refused(failed_then_stale):
    with pytest.raises(ValueError, match="e2"):
        confirm_removed_check(failed_then_stale.root, "pricing.md", "c1", "e2")

    assert failed_names(failed_then_stale) == [(["e2"], [])]


def test_check_failure_of_a_stale_pick_clears_once_ticked_again_and_passing(failed_then_stale):
    write(failed_then_stale, stale=False, examples=DEMO_EXAMPLE + PICKED_EXAMPLE.replace(
        "total: 143.00, discount: 57.00", "total: 144.00, discount: 56.00"
    ))  # the expectation the code meets  # fmt: skip

    failed_then_stale.check(right())

    assert failed_then_stale.recorded() == []


def test_check_stale_pick_example_deleted_from_the_ledger_can_be_confirmed_gone(failed_then_stale):
    write(failed_then_stale, stale=True, examples=DEMO_EXAMPLE)
    failed_then_stale.check(right())

    confirm_removed_check(failed_then_stale.root, "pricing.md", "c1", "e2")

    assert failed_then_stale.recorded() == []


@pytest.mark.parametrize(("stale", "refused"), [(False, True), (True, False)], ids=["standing", "stale"])
def test_record_errors_an_example_outside_the_binding_counts_only_until_stale(project, stale, refused):
    write(project, stale, examples=DEMO_EXAMPLE + MISFIT_EXAMPLE)

    errors = record_errors(load_ledger(project.ledger))

    assert bool(errors) is refused


def test_check_with_a_stale_example_outside_the_binding_still_judges_the_rest(project):
    write(project, stale=True, examples=DEMO_EXAMPLE + MISFIT_EXAMPLE)

    (check,) = project.check(right())

    assert check.result == "pass"
