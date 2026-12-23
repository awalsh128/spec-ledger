"""Reading an OpenAI Codex CLI session. The events are shortened from sessions of the pinned version with the
fake model server. No session with a real account has been recorded or run."""

import json

import pytest

from spec_ledger.ambiguity.codex_agent import read_events
from spec_ledger.runners.runner import CannotStart

REPLY = "```\nx\n```"
START = {"type": "turn.started"}
MESSAGE = {"type": "item.completed", "item": {"type": "agent_message", "text": REPLY}}
END = {"type": "turn.completed", "usage": {}}


def stream(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


def tool_call(event, tool):
    return {"type": event, "item": {"type": "tool_call", "tool": tool}}


def test_read_events_gives_the_last_message_and_no_model():
    earlier = {"type": "item.completed", "item": {"type": "agent_message", "text": "thinking"}}

    sample = read_events(stream(START, earlier, MESSAGE, END))

    assert (sample.text, sample.tool_calls, sample.model) == (REPLY, (), "")


@pytest.mark.parametrize(
    "event",
    [
        pytest.param({"type": "error", "message": "Reconnecting... 2/5"}, id="reconnecting"),
        pytest.param(
            {"type": "item.completed", "item": {"type": "error", "message": "Falling back"}}, id="fallback"
        ),
    ],
)
def test_read_events_lost_connection_in_a_completed_turn_is_no_tool(event):
    assert read_events(stream(START, event, MESSAGE, END)).tool_calls == ()


@pytest.mark.parametrize(
    ("events", "calls"),
    [
        pytest.param(
            (tool_call("item.started", "exec"), tool_call("item.completed", "exec")), ("exec",), id="one-call"
        ),
        pytest.param((tool_call("item.started", "exec"),), ("exec",), id="unfinished-call"),
        pytest.param(
            (tool_call("item.completed", "wait"), tool_call("item.completed", "apply_patch")),
            ("wait", "apply_patch"),
            id="two-tools",
        ),
        pytest.param(({"type": "item.completed", "item": {"type": "new"}},), ("new",), id="unknown-item"),
        pytest.param(({"type": "new.event"},), ("new.event",), id="unknown-event"),
    ],
)
def test_read_events_reports_tools_used(events, calls):
    assert read_events(stream(START, *events, MESSAGE, END)).tool_calls == calls


@pytest.mark.parametrize(
    "output",
    [
        pytest.param("", id="empty"),
        pytest.param("not json\n", id="unreadable"),
        pytest.param("[]\n", id="not-an-event"),
        pytest.param(stream(START, MESSAGE), id="no-end"),
        pytest.param(stream(START, MESSAGE, {"type": "turn.failed"}, END), id="failed"),
        pytest.param(stream(START, END), id="no-message"),
        pytest.param(stream(START, {"type": "item.completed"}, MESSAGE, END), id="item-event-without-item"),
    ],
)
def test_read_events_session_that_cannot_be_checked_cannot_start(output):
    with pytest.raises(CannotStart):
        read_events(output)
