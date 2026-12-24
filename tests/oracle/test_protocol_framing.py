"""D-214 PR 1: one framing for every kit. One request line per case, one reply line per case, and a
process that dies takes its whole batch with it.

The wire form of values does not change in PR 1, so the approved oracle tests keep passing unedited.
"""

import json

from spec_ledger.protocol import request_line

CALL = "pricing:price"


def test_request_line_has_exactly_the_id_call_and_inputs_fields():
    # Arrange
    inputs = {"n": {"type": "int", "value": "21"}}

    # Act
    line = request_line("1", CALL, inputs)

    # Assert
    assert json.loads(line) == {"id": "1", "call": CALL, "inputs": inputs}
    assert "\n" not in line
