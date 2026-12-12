"""D-214 PR 1, proposed: one framing for every kit. One request line per case, one reply line per case, and a
process that dies takes its whole batch with it.

The wire form of values does not change in PR 1, so the approved oracle tests keep passing unedited. Not yet
approved: written for owner approval before code.
"""

import json

from spec_ledger.protocol import replies_for_batch, request_line

CASE_IDS = ("1", "2")
CALL = "pricing:price"


def test_request_line_has_exactly_the_id_call_and_inputs_fields():
    # Arrange
    inputs = {"n": {"type": "int", "value": "21"}}

    # Act
    line = request_line("1", CALL, inputs)

    # Assert
    assert json.loads(line) == {"id": "1", "call": CALL, "inputs": inputs}
    assert "\n" not in line


def test_replies_for_batch_pairs_each_reply_with_its_case_id():
    # Arrange
    lines = [json.dumps({"id": "2", "outcome": "error", "error": "X"}), json.dumps({"id": "1", "outcome": "value"})]

    # Act
    replies = replies_for_batch(CASE_IDS, lines, failure=None)

    # Assert
    assert replies == {"1": {"id": "1", "outcome": "value"}, "2": {"id": "2", "outcome": "error", "error": "X"}}


def test_replies_for_batch_when_the_process_died_gives_every_case_a_crash():
    # Arrange
    lines = [json.dumps({"id": "1", "outcome": "value"})]

    # Act
    replies = replies_for_batch(CASE_IDS, lines, failure="the process exited with status 137")

    # Assert
    assert {case: reply["outcome"] for case, reply in replies.items()} == {"1": "crash", "2": "crash"}


def test_replies_for_batch_case_with_no_reply_is_missing_not_passed():
    # Arrange
    lines = [json.dumps({"id": "1", "outcome": "value"})]

    # Act
    replies = replies_for_batch(CASE_IDS, lines, failure=None)

    # Assert
    assert replies["2"] == {"id": "2", "outcome": "missing"}
