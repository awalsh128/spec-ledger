"""Reading a GitHub Copilot CLI session. The events are shortened from sessions of the pinned version with the
fake model server. No session with a real account has been recorded or run."""

import json

import pytest

from spec_ledger.ambiguity.copilot_agent import read_events
from spec_ledger.runners.runner import CannotStart

REPLY = "```\nx\n```"
START = {"type": "session.start", "data": {"copilotVersion": "1.0.129"}}
MESSAGE = {"type": "assistant.message", "data": {"content": REPLY, "toolRequests": []}}
END = {"type": "result", "exitCode": 0}


def stream(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


def saved_usage(**fields):
    """How the pinned version records a model call, in the chat it saves."""
    return {"type": "session.usage_record", "data": {"usage": {"model": "model-x", **fields}}}


COUNTED = saved_usage(availableToolCount=0)


def test_read_events_gives_the_last_message_and_the_model():
    sample = read_events(stream(START, MESSAGE, END, COUNTED))

    assert (sample.text, sample.tool_calls, sample.model) == (REPLY, (), "model-x")


@pytest.mark.parametrize(
    ("events", "calls"),
    [
        pytest.param(
            (MESSAGE, END, saved_usage(availableToolCount=23)), ("available: 23 tools",), id="offered"
        ),
        pytest.param(
            (MESSAGE, END, saved_usage(availableToolCount=1), COUNTED),
            ("available: 1 tools",),
            id="offered-once",
        ),
        pytest.param(
            ({"type": "tool.execution_start", "data": {"toolName": "bash"}}, MESSAGE, END, COUNTED),
            ("bash",),
            id="used",
        ),
        pytest.param(
            ({"type": "session.error"}, MESSAGE, END, COUNTED), ("session.error",), id="unknown-event"
        ),
    ],
)
def test_read_events_reports_tools_offered_or_used(events, calls):
    assert read_events(stream(*events)).tool_calls == calls


@pytest.mark.parametrize(
    "output",
    [
        pytest.param("", id="empty"),
        pytest.param("not json\n", id="unreadable"),
        pytest.param("[]\n", id="not-an-event"),
        pytest.param(stream(MESSAGE, COUNTED), id="no-result"),
        pytest.param(stream(MESSAGE, {**END, "exitCode": 1}, COUNTED), id="failed"),
        pytest.param(stream(END, COUNTED), id="no-message"),
        pytest.param(stream(MESSAGE, END), id="no-model-call-recorded"),
        pytest.param(stream(MESSAGE, END, COUNTED, saved_usage()), id="one-model-call-not-counted"),
    ],
)
def test_read_events_session_that_cannot_be_checked_cannot_start(output):
    with pytest.raises(CannotStart):
        read_events(output)
