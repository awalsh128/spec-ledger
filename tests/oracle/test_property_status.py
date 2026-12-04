"""O4.12, O4.13 and O4.15: replaying a property failure, and the property-checked status.

O4.14 (a confirmed binding change dropping a stored case) needs confirmations, which arrive in M7.
"""

import pytest
from functions import BINDING, INVARIANT, FunctionRunner, Refused, double, wrong_above
from projects import Project

EXAMPLE = "  - { id: e1, clause: c1, given: { n: 1 }, expect: { out: 2 }, source: human }\n"
SECOND_INVARIANT = "  - { id: i2, clause: c1, text: out < 0 }\n"


@pytest.fixture
def project(tmp_path):
    project = Project(tmp_path / "project")
    project.write(examples="", binding=BINDING, more=INVARIANT)
    return project


def check(project, function):
    return project.check(FunctionRunner(function))


def status(project):
    return project.status(FunctionRunner(double))


def property_entry(project):
    return next((entry for entry in project.recorded() if entry["kind"] == "property"), None)


def stored_inputs(project):
    return {int(case["n"]) for sequence in property_entry(project)["replay"]["i1"] for case in sequence["cases"]}


def test_report_passing_invariant_with_no_examples_is_property_checked(project):
    check(project, double)

    found = status(project)

    assert found.headline == "property_checked"  # O4.15
    for part in ("property-checked", "i1", "cases", "0 examples", "authorship is not established"):
        assert part in found.line


def test_report_one_invariant_without_a_pass_is_not_property_checked(project):
    project.write(examples=EXAMPLE, binding=BINDING, more=INVARIANT + SECOND_INVARIANT)

    check(project, double)

    assert status(project).headline == "failing"


def test_check_property_failure_is_recorded_with_the_cases_to_replay(project):
    check(project, wrong_above(10))

    entry = property_entry(project)

    assert (entry["result"], entry["failed"]) == ("fail", ["i1"])
    assert any(n > 10 for n in stored_inputs(project))


def test_check_failure_stays_while_a_stored_case_still_fails(project):
    check(project, wrong_above(10))
    failing = max(stored_inputs(project))

    # Wrong on that one input only, which a new seed is unlikely to draw.
    check(project, lambda n: n * 2 + (n == failing))

    assert property_entry(project)["failed"] == ["i1"]  # O4.12
    assert status(project).headline == "failing"


def test_check_replay_that_passes_with_a_failing_new_pass_stays(project):
    check(project, wrong_above(10))
    stored = stored_inputs(project)

    check(project, lambda n: n * 2 + (n not in stored and n > 10))

    assert property_entry(project)["failed"] == ["i1"]  # O4.13


def test_check_replay_and_a_full_pass_clear_the_failure(project):
    check(project, wrong_above(10))

    check(project, double)

    assert property_entry(project) is None
    assert status(project).headline == "property_checked"


def test_check_replayed_case_that_now_raises_a_listed_error_does_not_clear(project):
    # Q-152: a case the code now refuses has not been evaluated.
    check(project, wrong_above(10))
    stored = stored_inputs(project)

    def refuses_stored(n):
        if n in stored:
            raise Refused
        return n * 2

    check(project, refuses_stored)

    assert property_entry(project)["failed"] == ["i1"]
