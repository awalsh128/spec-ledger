"""The failures file, beyond the owner-approved oracle tests."""

import pytest
from projects import SECOND_EXAMPLE

from spec_ledger.judging.failures import FailuresError, load_failures
from spec_ledger.review.confirm import confirm_removed_check
from spec_ledger.runners.runner import RunnerOutput
from support import (
    BINDING,
    DEMO_EXAMPLE,
    INVARIANT,
    RIGHT_REPLY,
    FunctionRunner,
    HashedRunner,
    Project,
    double,
    right,
    wrong,
)


def test_check_failed_replay_restarts_the_count_of_passing_runs(tmp_path):
    project = Project(tmp_path / "project")
    project.write(examples="", binding=BINDING, more=INVARIANT)
    calls = []

    def first_call_right():
        calls.clear()
        return lambda n: n * 2 + bool(calls.append(n) or len(calls) > 1)

    project.check(FunctionRunner(make=first_call_right))
    project.check(FunctionRunner(double))
    (entry,) = load_failures(project.failures)
    stored = {int(case["n"]) for sequence in entry.replay["i1"] for case in sequence["cases"]}

    project.check(FunctionRunner(lambda n: n * 2 + (n in stored)))

    (entry,) = load_failures(project.failures)
    assert entry.passes == {"i1": 0}


@pytest.mark.parametrize(
    "sequence", ["{ seeds: { random: 1, hash: 1 }, cases: [] }", "{ seeds: 1, cases: [1] }"]
)
def test_load_failures_unusable_replay_is_a_damaged_file(tmp_path, sequence):
    project = Project(tmp_path / "project")
    project.write(examples="", binding=BINDING, more=INVARIANT)
    project.check(FunctionRunner(lambda n: n))
    text = project.failures.read_text().split("  replay:")[0]
    project.failures.write_text(f"{text}  replay: {{ i1: [ {sequence} ] }}\n", encoding="utf-8")

    with pytest.raises(FailuresError):
        load_failures(project.failures)


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def duplicated_entry(text):
    head, _, entry = text.partition("failures:\n")
    return f"{head}failures:\n{entry}{entry}"


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(duplicated_entry, id="two-entries-for-one-clause"),
        pytest.param(lambda text: "version: 1\nfailures:\n", id="entries-lost"),
        pytest.param(lambda text: "version: 1\nfailures: {}\n", id="mapping"),
        pytest.param(lambda text: text + "failures: []\n", id="duplicate-key"),
    ],
)
def test_load_failures_merge_damage_is_an_error_not_fewer_failures(project, damage):
    project.check(wrong())
    project.failures.write_text(damage(project.failures.read_text()), encoding="utf-8")

    with pytest.raises(FailuresError):
        load_failures(project.failures)


class SometimesBroken(HashedRunner):
    """The first run answers, the second dies."""

    def run(self, requests, seeds):
        output = super().run(requests, seeds)
        if len(self.seeds) == 2:
            return RunnerOutput((), "exited with status 1")
        return output


def test_check_intermittent_error_needs_twenty_passing_runs(project):
    project.check(SometimesBroken(RIGHT_REPLY))

    project.check(right())

    (entry,) = load_failures(project.failures)
    assert (entry.result, entry.failed, entry.flaky) == ("error", ("e1",), ("e1",))


STALE_E2 = "  - { id: e2, clause: c1, given: { tier: gold, subtotal: 200.00, coupon_pct: 21 }, "
STALE_E2 += "expect: { total: 143.00, discount: 57.00 }, source: 'decision:d1' }\n"
STALE_PICK = "decisions:\n  - { id: d1, clause: c1, outcome: picked, witness: e2, stale: 'true' }\n"


def test_check_stale_example_reusing_a_deleted_id_leaves_the_deleted_mark(project):
    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE)
    project.check(wrong())
    project.write(examples=DEMO_EXAMPLE)
    project.check(right())

    project.write(examples=DEMO_EXAMPLE + STALE_E2, more=STALE_PICK)
    project.check(right())

    (entry,) = load_failures(project.failures)
    assert entry.deleted == ("e2",)


def test_confirm_removed_check_of_a_stale_example_restored_since_the_last_check_is_refused(project):
    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE)
    project.check(wrong())
    project.write(examples=DEMO_EXAMPLE)
    project.check(right())
    project.write(examples=DEMO_EXAMPLE + STALE_E2, more=STALE_PICK)

    with pytest.raises(ValueError, match="e2"):
        confirm_removed_check(project.root, "pricing.md", "c1", "e2")
