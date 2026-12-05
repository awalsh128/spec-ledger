"""Cases found in review of M4, beyond the owner-approved oracle tests."""

import datetime
import random

import pytest
from support import BINDING, INVARIANT, FunctionRunner, NeverStartsFirst, Project, double, make_ledger  # noqa: F401

from spec_ledger import cli
from spec_ledger.failures import FailuresError, load_failures
from spec_ledger.properties import check_properties
from spec_ledger.runner import CannotStart, RunnerOutput


def invariant(text):
    return INVARIANT.replace("out == n * 2", text)


def check(make_ledger, function, text, output="{ type: int }", runner=None):
    binding = BINDING.replace("out: { type: int }", f"out: {output}")
    ledger = make_ledger(binding=binding, examples=f"  []\n{invariant(text)}")
    return check_properties(ledger, "c1", runner or FunctionRunner(function), seed=1)


EARLIER = datetime.datetime(2026, 1, 1, 10, tzinfo=datetime.timezone(datetime.timedelta(hours=5)))


@pytest.mark.parametrize(
    ("output", "returned", "text", "result"),
    [
        pytest.param("{ type: float, places: 2 }", -0.004, "out >= 0", "fail", id="unrounded-float"),
        pytest.param(
            "{ type: optional, of: { type: float, places: 2 } }", -0.004, "out >= 0", "fail", id="nested-float"
        ),
        pytest.param("{ type: datetime }", EARLIER, "out == out", "pass", id="datetime-is-not-text"),
        pytest.param("{ type: bool }", True, "out != 'true'", "error", id="bool-against-text"),
        pytest.param("{ type: int }", 0, "out != '0'", "error", id="number-against-text"),
    ],
)
def test_check_properties_invariant_sees_what_the_function_returned(make_ledger, output, returned, text, result):
    found = check(make_ledger, lambda n: returned, text, output)

    assert found.result == result


class DiesOn(FunctionRunner):
    """The whole process dies when a batch holds a marked input."""

    def run(self, requests, seeds):
        output = super().run(requests, seeds)
        if any(case["n"] % 50 == 7 for case in self.batches[-1]):
            return RunnerOutput((), "the process exited with status 1")
        return output


def test_check_properties_process_failure_stores_the_whole_sequence(make_ledger):
    runner = DiesOn(double)

    found = check(make_ledger, double, "out == n * 2", runner=runner)

    (result,) = found.invariants
    assert (result.result, len(result.sequence["cases"])) == ("error", len(runner.batches[0]))


class StopsAfter(FunctionRunner):
    """Starts only the first `runs` runs."""

    def __init__(self, function, runs):
        super().__init__(function)
        self.runs = runs

    def run(self, requests, seeds):
        if len(self.batches) == self.runs:
            raise CannotStart("Docker went away")
        return super().run(requests, seeds)


def test_check_properties_failure_found_before_the_runner_stops_is_kept_with_its_sequence(make_ledger):
    runner = StopsAfter(None, runs=2)
    runner.make = lambda: lambda n: n * 2 + 1

    found = check(make_ledger, None, "out == n * 2", runner=runner)

    (result,) = found.invariants
    assert result.result == "fail"
    assert result.sequence["cases"]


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


@pytest.mark.parametrize(
    ("binding", "function"),
    [
        pytest.param(BINDING.replace("type: int, min: 0, max: 1000000", "type: decimal, min: 1e999999999"), double, id="huge-bound"),
        pytest.param(BINDING.replace("min: 0, max: 1000000", f"min: {10**400}"), lambda n: 0, id="huge-int"),
    ],
)
def test_check_properties_extreme_domain_does_not_crash(make_ledger, binding, function):
    ledger = make_ledger(binding=binding, examples=f"  []\n{INVARIANT}")

    found = check_properties(ledger, "c1", FunctionRunner(function), seed=1)

    assert found.result in ("fail", "error")


def test_main_check_strict_fails_when_accepted_examples_did_not_run(tmp_path):
    project = Project(tmp_path / "project")
    example = "  - { id: e1, clause: c1, given: { n: 1 }, expect: { out: 2 }, source: human }\n"
    project.write(examples=example, binding=BINDING, more=INVARIANT)

    exit_code = cli.main(["check", str(project.root), "--strict"], runner=NeverStartsFirst(double))

    assert exit_code == 1


@pytest.mark.parametrize(
    ("returned", "text", "result"),
    [
        pytest.param(0.1, "out == 0.1", "pass", id="equal"),
        pytest.param(0.1, "out > 0.1", "fail", id="not-greater"),
        pytest.param(0.1, "0.1 <= out <= 0.1", "pass", id="literal-first"),
        pytest.param(-0.1, "out == -0.1", "pass", id="negated-literal"),
        pytest.param(0.1, "out == 1 / 10", "pass", id="literal-arithmetic"),
        pytest.param(0.1, "abs(out) == abs(-0.1)", "pass", id="literals-through-functions"),
    ],
)
def test_check_properties_number_written_beside_a_float_is_read_as_a_float(make_ledger, returned, text, result):
    found = check(make_ledger, lambda n: returned, text, "{ type: float, places: 2 }")

    assert found.result == result


@pytest.mark.parametrize("text", ["out + 0.5 > 0", "out * 2 > 0"], ids=["add", "multiply"])
def test_check_properties_float_arithmetic_with_a_literal_is_still_an_error(make_ledger, text):
    found = check(make_ledger, lambda n: 0.1, text, "{ type: float, places: 2 }")

    assert found.result == "error"


@pytest.mark.parametrize(
    ("returned", "text", "result"),
    [
        pytest.param(0.1, "min(out, 0.1) < out", "fail", id="min-is-not-below"),
        pytest.param(0.1, "out == max(0, min(out, 0.1))", "pass", id="clamp"),
        pytest.param(0.1, "out < 1e400", "error", id="too-large"),
        pytest.param(0.0, "out >= 1e-400", "error", id="too-small"),
        pytest.param(0.0, "out == 0", "pass", id="written-zero"),
    ],
)
def test_check_properties_written_number_inside_min_max_or_out_of_range(make_ledger, returned, text, result):
    quoted = f"'{text}'"

    found = check(make_ledger, lambda n: returned, quoted, "{ type: float, places: 2 }")

    assert found.result == result


def test_check_properties_given_a_seeded_random_source_repeats_its_cases_and_seeds(make_ledger):
    ledger = make_ledger(binding=BINDING, examples=f"  []\n{INVARIANT}")
    first, second = FunctionRunner(double), FunctionRunner(double)

    for runner in (first, second):
        check_properties(ledger, "c1", runner, rng=random.Random(7))

    assert (first.batches, first.seeds) == (second.batches, second.seeds)


# The shrink cap at three points. Over the whole domain 0..3 only 3 is wrong, so shrinking has two
# simpler values to try, 0 and 1, after the two orders and the repeat alone.
@pytest.mark.parametrize(("cap", "tried"), [(1, 1), (2, 2), (3, 2)], ids=["below", "at", "above"])
def test_check_properties_shrinks_with_no_more_than_the_runs_allowed(make_ledger, cap, tried):
    ledger = make_ledger(binding=BINDING.replace("max: 1000000", "max: 3"), examples=f"  []\n{INVARIANT}")
    runner = FunctionRunner(lambda n: n * 2 + (n >= 3))

    check_properties(ledger, "c1", runner, seed=1, shrink_runs=cap)

    assert len(runner.batches) == 3 + tried
