"""O2.13 to O2.16, O2.20, O2.21 and O2.23: running a clause's examples and what counts as no result."""

import json

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE, RIGHT_REPLY, RUN_ROOT, FakeRunner, decimal, record, value_reply

from spec_ledger.judging.checks import binding_hash, check_clause
from spec_ledger.runners.runner import CannotStart, RunnerOutput

WRONG_REPLY = value_reply(record(total=decimal("140.00"), discount=decimal("60.00")))


def test_check_clause_right_outcome_passes_after_two_fresh_runs_with_different_seeds(make_ledger):
    runner = FakeRunner(RIGHT_REPLY)

    check = check_clause(make_ledger(), "c1", runner)

    assert check.result == "pass"
    assert len(runner.seeds) == 2
    assert runner.seeds[0].random != runner.seeds[1].random
    assert runner.seeds[0].hash != runner.seeds[1].hash


@pytest.mark.parametrize(
    "replies",
    [pytest.param((RIGHT_REPLY, WRONG_REPLY), id="right-then-wrong"),
     pytest.param((WRONG_REPLY, RIGHT_REPLY), id="wrong-then-right")],
)
def test_check_clause_runs_that_differ_are_flaky(make_ledger, replies):
    check = check_clause(make_ledger(), "c1", FakeRunner(*replies))  # O2.13

    assert check.result == "flaky"


def test_check_clause_one_failing_example_among_passing_ones_fails(make_ledger):
    second = DEMO_EXAMPLE.replace("id: e1", "id: e2").replace("coupon_pct: 20", "coupon_pct: 21")
    runner = FakeRunner(RIGHT_REPLY, RIGHT_REPLY, WRONG_REPLY)

    check = check_clause(make_ledger(examples=DEMO_EXAMPLE + second), "c1", runner)

    assert check.result == "fail"


class BrokenRunner(FakeRunner):
    """Alters the reply lines, or reports that the process ended badly."""

    def __init__(self, alter, failure=None):
        super().__init__()
        self.alter = alter
        self.failure = failure

    def run(self, requests, seeds):
        output = super().run(requests, seeds)
        return RunnerOutput(lines=tuple(self.alter(list(output.lines))), failure=self.failure)


def with_id(lines, new_id):
    return [json.dumps({**json.loads(lines[0]), "id": new_id})]


@pytest.mark.parametrize(
    ("alter", "failure"),
    [
        pytest.param(lambda lines: [], None, id="O2.14-missing"),
        pytest.param(lambda lines: lines + with_id(lines, "other"), None, id="O2.14-extra"),
        pytest.param(lambda lines: lines + lines, None, id="O2.14-repeated"),
        pytest.param(lambda lines: ["not json"], None, id="O2.14-unreadable"),
        pytest.param(lambda lines: ["[1]"], None, id="O2.14-not-an-object"),
        pytest.param(lambda lines: with_id(lines, "other"), None, id="O2.14-unknown-id"),
        pytest.param(lambda lines: lines, "exited with status 1", id="O2.15-exits-early"),
        pytest.param(lambda lines: lines, "time limit", id="O2.15-timeout"),
    ],
)
def test_check_clause_broken_runner_is_an_error_never_a_pass(make_ledger, alter, failure):
    check = check_clause(make_ledger(), "c1", BrokenRunner(alter, failure))

    assert check.result == "error"


@pytest.mark.parametrize(
    "modules",
    [
        pytest.param({"pricing": "/usr/lib/python3.12/site-packages/pricing.py"}, id="entry-module"),
        pytest.param(
            {"pricing": f"{RUN_ROOT}/pricing.py", "rounding": "/tmp/rounding.py"}, id="source-root-helper"
        ),
        pytest.param({"pricing": f"{RUN_ROOT}-old/pricing.py"}, id="sibling-directory"),
        pytest.param({"pricing": f"{RUN_ROOT}/../pricing.py"}, id="dot-dot"),
        pytest.param({"rounding": f"{RUN_ROOT}/rounding.py"}, id="entry-not-reported"),
    ],
)
def test_check_clause_module_not_loaded_from_the_run_copy_is_an_error(make_ledger, modules):
    check = check_clause(make_ledger(), "c1", FakeRunner(modules=modules))  # O2.16

    assert check.result == "error"


@pytest.mark.parametrize("confirmation", [None, "0" * 64], ids=["unconfirmed", "stale-hash"])
def test_check_clause_binding_not_confirmed_as_written_gives_no_result(make_ledger, confirmation):
    binding = DEMO_BINDING + (f"      confirmed: {confirmation}\n" if confirmation else "")
    runner = FakeRunner()

    check = check_clause(make_ledger(binding=binding, confirmed=False), "c1", runner)  # O2.20

    assert check.result is None
    assert "confirm" in check.reason
    assert runner.requests == []


def test_check_clause_unsupported_type_gives_no_result(make_ledger):
    binding = DEMO_BINDING.replace("{ type: int, min: 0, max: 100 }", "{ type: set }")

    check = check_clause(make_ledger(binding=binding), "c1", FakeRunner())  # O2.20

    assert check.result is None
    assert "unsupported" in check.reason


class UnstartableRunner(FakeRunner):
    def run(self, requests, seeds):
        raise CannotStart("function not found")


def test_check_clause_runner_that_cannot_start_gives_no_result_and_says_why(make_ledger):
    check = check_clause(make_ledger(), "c1", UnstartableRunner())  # O2.20

    assert check.result is None
    assert "function not found" in check.reason


@pytest.mark.parametrize(
    "examples",
    [pytest.param("", id="none"), pytest.param(DEMO_EXAMPLE.replace("human", "generated"), id="generated-only")],
)
def test_check_clause_without_accepted_examples_gives_no_result(make_ledger, examples):
    runner = FakeRunner()

    check = check_clause(make_ledger(examples=examples), "c1", runner)  # O2.21

    assert check.result is None
    assert "no checks" in check.reason
    assert runner.requests == []


def test_check_clause_request_holds_the_inputs_and_never_the_expected_values(make_ledger):
    runner = FakeRunner()

    check_clause(make_ledger(), "c1", runner)  # O2.23

    request = runner.requests[0]
    assert set(request) == {"id", "call", "inputs", "outputs"}
    assert request["call"] == "pricing:price"
    assert set(request["inputs"]) == {"tier", "subtotal", "coupon_pct"}
    assert "144" not in json.dumps(request) and "56" not in json.dumps(request["inputs"])


def test_binding_hash_changes_with_the_domain_and_not_with_key_order(make_ledger):
    original = make_ledger().clauses[0].binding
    reordered = DEMO_BINDING.replace("{ type: int, min: 0, max: 100 }", "{ max: 100, min: 0, type: int }")
    widened = DEMO_BINDING.replace("max: 100 }", "max: 101 }")

    assert binding_hash(make_ledger(binding=reordered).clauses[0].binding) == binding_hash(original)
    assert binding_hash(make_ledger(binding=widened).clauses[0].binding) != binding_hash(original)
