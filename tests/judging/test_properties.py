"""Property checks, beyond the owner-approved oracle tests."""

import datetime
import random
from decimal import Decimal

import pytest

from spec_ledger.judging.properties import SHRINK_RUNS, check_properties
from spec_ledger.runners.runner import CannotStart, RunnerOutput
from support import BINDING, INVARIANT, FunctionRunner, double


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
            "{ type: optional, of: { type: float, places: 2 } }",
            -0.004,
            "out >= 0",
            "fail",
            id="nested-float",
        ),
        pytest.param("{ type: datetime }", EARLIER, "out == out", "pass", id="datetime-is-not-text"),
        pytest.param("{ type: bool }", True, "out != 'true'", "error", id="bool-against-text"),
        pytest.param("{ type: int }", 0, "out != '0'", "error", id="number-against-text"),
    ],
)
def test_check_properties_invariant_sees_what_the_function_returned(
    make_ledger, output, returned, text, result
):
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
    assert result.sequence is not None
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
    assert result.sequence is not None
    assert result.sequence["cases"]


@pytest.mark.parametrize(
    ("binding", "function"),
    [
        pytest.param(
            BINDING.replace("type: int, min: 0, max: 1000000", "type: decimal, min: 1e999999999"),
            double,
            id="huge-bound",
        ),
        pytest.param(BINDING.replace("min: 0, max: 1000000", f"min: {10**400}"), lambda n: 0, id="huge-int"),
    ],
)
def test_check_properties_extreme_domain_does_not_crash(make_ledger, binding, function):
    ledger = make_ledger(binding=binding, examples=f"  []\n{INVARIANT}")

    found = check_properties(ledger, "c1", FunctionRunner(function), seed=1)

    assert found.result in ("fail", "error")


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
def test_check_properties_number_written_beside_a_float_is_read_as_a_float(
    make_ledger, returned, text, result
):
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


HUGE = 10**400  # larger than a float can hold


@pytest.mark.parametrize(
    ("declared", "wrong", "shown"),
    [
        pytest.param("{ type: int, min: 0, max: 10000 }", lambda n: n > 100, 126, id="int"),
        pytest.param("{ type: int, min: -1000000000, max: 0 }", lambda n: n < -50, -59, id="negative-int"),
        pytest.param("{ type: float }", lambda n: n > 100, 500.0, id="float"),
        pytest.param("{ type: decimal, places: 2, min: 5.25 }", lambda n: True, Decimal(6), id="decimal-min"),
        pytest.param(
            "{ type: date, min: 2030-01-01 }", lambda n: True, datetime.date(2030, 1, 1), id="date-min"
        ),
        pytest.param(
            "{ type: decimal, places: 2, min: 0, max: 10000 }", lambda n: n > 100, Decimal(500), id="decimal"
        ),
        pytest.param(
            "{ type: list, items: { type: int, min: 0, max: 9 } }", lambda n: 7 in n, [7], id="list"
        ),
        pytest.param("{ type: date }", lambda n: n.year > 2020, datetime.date(2069, 1, 1), id="date"),
        pytest.param("{ type: optional, of: { type: int } }", lambda n: True, None, id="optional"),
        pytest.param(
            "{ type: optional, of: { type: int, min: 5, max: 1000 } }",
            lambda n: n is not None and n > 3,
            8,  # 4 fails too, but is below the minimum
            id="optional-min",
        ),
        pytest.param("{ type: enum, values: [a, b, c] }", lambda n: n != "a", "b", id="enum"),
        pytest.param("{ type: bool }", lambda n: True, False, id="bool"),
        pytest.param("{ type: str }", lambda n: True, "", id="str"),
        pytest.param(f"{{ type: int, min: {HUGE} }}", lambda n: True, HUGE, id="int-past-a-float"),
    ],
)
def test_check_properties_shows_a_simple_input_that_still_fails(make_ledger, declared, wrong, shown):
    binding = BINDING.replace("{ type: int, min: 0, max: 1000000 }", declared)
    ledger = make_ledger(binding=binding, examples=f"  []\n{invariant('out == 0')}")

    found = check_properties(ledger, "c1", FunctionRunner(lambda n: int(wrong(n))), seed=1)

    assert found.result == "fail"
    assert found.invariants[0].failing_case == {"n": shown}


def shown_input(found):
    """The input `n` of the failing case shown for the first invariant."""
    case = found.invariants[0].failing_case
    assert case is not None
    return case["n"]


def test_check_properties_does_not_try_a_text_that_sorts_before_the_minimum(make_ledger):
    binding = BINDING.replace("{ type: int, min: 0, max: 1000000 }", "{ type: str, min: b }")
    ledger = make_ledger(binding=binding, examples=f"  []\n{invariant('out == 0')}")
    runner = FunctionRunner(lambda n: int(n > "b" and len(n) > 1))

    found = check_properties(ledger, "c1", runner, seed=1)

    tried = [batch[0]["n"] for batch in runner.batches[3:]]
    assert tried and min(tried) >= "b"  # neither "" nor "a", the first two for any other text
    assert shown_input(found) >= "b"


def test_check_properties_shrinks_the_whole_number_before_another_input_uses_the_runs(make_ledger):
    binding = BINDING.replace(
        "n: { type: int, min: 0, max: 1000000 }",
        "price: { type: decimal, places: 2 }\n        n: { type: int, min: 0, max: 1000000000 }",
    )
    ledger = make_ledger(binding=binding, examples=f"  []\n{invariant('out == 0')}")
    runner = FunctionRunner(lambda price, n: int(n > 100))

    found = check_properties(ledger, "c1", runner, seed=1, shrink_runs=3)

    ((original,), *tried) = runner.batches[2:]  # after the two orders, the failing case alone
    price, n = original["price"], original["n"]
    assert tried == [[{"price": price, "n": each}] for each in (0, n // 2, n // 4)]
    assert shown_input(found) == n // 4


def test_check_properties_that_keeps_finding_simpler_inputs_stops_at_the_shipped_cap(make_ledger):
    binding = BINDING.replace("max: 1000000", f"max: {HUGE}")
    ledger = make_ledger(binding=binding, examples=f"  []\n{invariant('out == 0')}")
    limit = 10**300  # hundreds of halvings below the first failing input
    runner = FunctionRunner(lambda n: int(n > limit))

    found = check_properties(ledger, "c1", runner, seed=1)

    assert len(runner.batches) == 3 + SHRINK_RUNS
    assert shown_input(found) > 2 * limit + 1  # could still be halved


# The shrink cap at three points. Over the whole domain 0..3 only 3 is wrong, so shrinking has two
# simpler values to try, 0 and 1, after the two orders and the repeat alone.
@pytest.mark.parametrize(("cap", "tried"), [(1, 1), (2, 2), (3, 2)], ids=["below", "at", "above"])
def test_check_properties_shrinks_with_no_more_than_the_runs_allowed(make_ledger, cap, tried):
    ledger = make_ledger(binding=BINDING.replace("max: 1000000", "max: 3"), examples=f"  []\n{INVARIANT}")
    runner = FunctionRunner(lambda n: n * 2 + (n >= 3))

    check_properties(ledger, "c1", runner, seed=1, shrink_runs=cap)

    assert len(runner.batches) == 3 + tried


def test_shrink_runs_shipped_value():
    assert SHRINK_RUNS == 30
