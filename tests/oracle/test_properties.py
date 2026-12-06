"""O4.4 to O4.11: generated cases, what counts as a pass, and the generator's determinism."""

import json
import subprocess
import sys

import pytest
from functions import (
    BINDING,
    INVARIANT,
    SMALL_BINDING,
    FunctionRunner,
    Refused,
    double,
    evaluates_only,
    wrong_above,
)

from spec_ledger.judging.generator import generate_cases
from spec_ledger.judging.properties import check_properties


@pytest.fixture
def check(make_ledger):
    def run(function=None, binding=BINDING, invariants=INVARIANT, runner=None, seed=1):
        ledger = make_ledger(binding=binding, examples=f"  []\n{invariants}")
        return check_properties(ledger, "c1", runner or FunctionRunner(function), seed=seed)

    return run


def only(result):
    (invariant,) = result.invariants
    return invariant


def test_check_properties_right_function_passes_with_its_count_and_two_orders(check):
    runner = FunctionRunner(double)

    result = check(runner=runner)

    invariant = only(result)
    assert (result.result, invariant.result, invariant.whole_domain) == ("pass", "pass", False)
    assert invariant.evaluated >= 100
    first, second = runner.batches[0], runner.batches[1]
    assert first != second
    assert sorted(case["n"] for case in first) == sorted(case["n"] for case in second)
    assert len({case["n"] for case in first}) == len(first)


def test_check_properties_wrong_case_fails_and_names_it(check):
    result = check(wrong_above(10))

    assert (result.result, only(result).result) == ("fail", "fail")
    assert only(result).failing_case["n"] > 10


def test_check_properties_invariant_that_cannot_be_evaluated_on_one_case_is_an_error(check):
    text = "invariants:\n  - { id: i1, clause: c1, text: 1 / (n - 1) < 2 }\n"

    result = check(double, binding=SMALL_BINDING, invariants=text)

    assert result.result == "error"  # O4.4


def test_check_properties_nan_output_is_not_a_pass(check):
    binding = BINDING.replace("out: { type: int }", "out: { type: float, places: 2 }")
    text = "invariants:\n  - { id: i1, clause: c1, text: not (out < 0) }\n"

    result = check(lambda n: float("nan"), binding=binding, invariants=text)

    assert result.result == "fail"  # O4.5


def test_check_properties_listed_error_skips_the_case_and_counts_it(check):
    def refuses_odd(n):
        if n % 2:
            raise Refused
        return n * 2

    result = check(refuses_odd)

    assert only(result).skipped > 0  # O4.6


def test_check_properties_unlisted_exception_is_an_error(check):
    def breaks(n):
        raise ValueError

    assert check(breaks).result == "error"


@pytest.mark.parametrize(("count", "expected"), [(99, "too_few"), (100, "pass"), (101, "pass")])
def test_check_properties_needs_a_hundred_evaluated_cases(check, count, expected):
    result = check(evaluates_only(count))

    assert result.result == expected  # O4.7


def test_check_properties_small_domain_all_evaluated_passes_as_the_whole_domain(check):
    result = check(double, binding=SMALL_BINDING)

    invariant = only(result)
    assert (result.result, invariant.evaluated, invariant.whole_domain) == ("pass", 3, True)  # O4.8


def test_check_properties_small_domain_with_a_refused_input_is_too_few(check):
    result = check(evaluates_only(2), binding=SMALL_BINDING)

    assert result.result == "too_few"


@pytest.mark.parametrize(
    "binding",
    [
        pytest.param(BINDING.replace("type: int, min: 0, max: 1000000", "type: string"), id="unlistable"),
        pytest.param(BINDING.replace("min: 0, max: 1000000", "min: 5, max: 4"), id="empty"),
    ],
)
def test_check_properties_unlistable_or_empty_domain_short_of_cases_is_not_a_pass(check, binding):
    def refuses(n):
        raise Refused

    result = check(refuses, binding=binding, invariants=INVARIANT.replace("out == n * 2", "True"))

    assert result.result != "pass"  # O4.9


SEEDED = """
import json, sys
from spec_ledger.judging.generator import generate_cases
from spec_ledger.spec.ledger import load_ledger
binding = load_ledger(__import__("pathlib").Path(sys.argv[1])).clauses[0].binding
print(json.dumps(generate_cases(binding, seed=7, count=150), default=str))
"""


def test_generate_cases_same_seed_gives_the_same_cases_in_another_process(make_ledger, tmp_path):
    binding = make_ledger(examples="").clauses[0].binding
    here = json.dumps(generate_cases(binding, seed=7, count=150), default=str)

    for hash_seed in ("1", "2"):
        there = subprocess.run(
            [sys.executable, "-c", SEEDED, str(tmp_path / "pricing.ledger.yaml")],
            env={"PYTHONHASHSEED": hash_seed, "PYTHONPATH": ":".join(sys.path)},
            capture_output=True, text=True, check=True,
        ).stdout.strip()  # fmt: skip
        assert there == here  # O4.10


def test_generate_cases_different_seed_gives_different_cases(make_ledger):
    binding = make_ledger(examples="").clauses[0].binding

    assert generate_cases(binding, seed=1, count=50) != generate_cases(binding, seed=2, count=50)


def test_check_properties_unrelated_code_change_keeps_the_cases(check):
    before, after = FunctionRunner(double), FunctionRunner(double)
    after.code_hash = "2" * 64

    check(runner=before)
    check(runner=after)

    assert before.batches[0] == after.batches[0]


def offset_after_first_call():
    calls = []

    def function(n):
        calls.append(n)
        return n * 2 + (len(calls) > 1)

    return function


def test_check_properties_result_that_depends_on_earlier_calls_is_flaky(check):
    result = check(runner=FunctionRunner(make=offset_after_first_call))

    assert result.result == "flaky"  # O4.11


def test_check_properties_passing_outputs_that_differ_between_orders_are_flaky(check):
    # Q-153: the invariant holds either way, so only comparing the two orders can show this.
    result = check(
        runner=FunctionRunner(make=offset_after_first_call),
        invariants=INVARIANT.replace("out == n * 2", "out >= n * 2"),
    )

    assert result.result == "flaky"
