"""The failures file, beyond the owner-approved oracle tests."""

import pytest
from support import BINDING, INVARIANT, RIGHT_REPLY, FunctionRunner, HashedRunner, Project, double, right, wrong

from spec_ledger.failures import FailuresError, load_failures
from spec_ledger.runner import RunnerOutput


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


@pytest.mark.parametrize("sequence", ["{ seeds: { random: 1, hash: 1 }, cases: [] }", "{ seeds: 1, cases: [1] }"])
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
