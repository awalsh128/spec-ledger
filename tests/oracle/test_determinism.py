"""Two fresh runs per example: runs that agree pass, and runs that disagree are flaky and never verified.

Pins today's behaviour (Q-393: keep flaky and seeds). Not approved yet: written for owner approval before
any code.
"""

import json

import pytest
from conftest import RIGHT_REPLY, RUN_ROOT, decimal, record, value_reply

from spec_ledger.judging.checks import check_clause
from spec_ledger.runners.runner import RunnerOutput

WRONG_REPLY = value_reply(record(total=decimal("140.00"), discount=decimal("60.00")))


class RecordingRunner:
    """Answers each request with the next reply and counts the processes it starts."""

    run_root = RUN_ROOT
    source_modules = ("pricing", "rounding")

    def __init__(self, *replies):
        self.replies = list(replies)
        self.processes = 0

    def run(self, requests, seeds):
        self.processes += 1
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        line = json.dumps({"id": "1", "modules": {"pricing": f"{RUN_ROOT}/pricing.py"}, **reply})
        return RunnerOutput(lines=(line,), failure=None)


def test_two_fresh_processes_that_agree_pass(make_ledger):
    runner = RecordingRunner(RIGHT_REPLY)

    check = check_clause(make_ledger(), "c1", runner)

    assert check.result == "pass"
    assert runner.processes == 2


@pytest.mark.parametrize(
    "replies",
    [
        pytest.param((RIGHT_REPLY, WRONG_REPLY), id="right-then-wrong"),
        pytest.param((WRONG_REPLY, RIGHT_REPLY), id="wrong-then-right"),
    ],
)
def test_runs_that_disagree_are_flaky(make_ledger, replies):
    check = check_clause(make_ledger(), "c1", RecordingRunner(*replies))

    assert check.result == "flaky"


def test_a_flaky_clause_is_never_verified(make_ledger):
    check = check_clause(make_ledger(), "c1", RecordingRunner(RIGHT_REPLY, WRONG_REPLY))

    assert check.result != "pass"
