"""Reading a Claude Code session, over hand-written streams. No real session has been recorded or run."""

import json

import pytest

from spec_ledger.ambiguity.claude_agent import read_stream
from spec_ledger.runners.runner import CannotStart


def stream(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


INIT = {"type": "system", "subtype": "init", "tools": [], "model": "model-x"}


TEXT = {"type": "assistant", "message": {"content": [{"type": "text", "text": "```\nx\n```"}]}}


TOOL = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read"}]}}


DONE = {"type": "result", "subtype": "success", "is_error": False, "result": "```\nx\n```"}


def test_read_stream_gives_the_result_text_and_model():
    sample = read_stream(stream(INIT, TEXT, DONE))

    assert (sample.text, sample.tool_calls, sample.model) == ("```\nx\n```", (), "model-x")


@pytest.mark.parametrize(
    ("events", "calls"),
    [
        pytest.param((INIT, TOOL, DONE), ("Read",), id="called"),
        pytest.param(({**INIT, "tools": ["Bash"]}, DONE), ("available: Bash",), id="offered"),
    ],
)
def test_read_stream_reports_tools_offered_or_used(events, calls):
    assert read_stream(stream(*events)).tool_calls == calls


@pytest.mark.parametrize(
    "output",
    [
        pytest.param("", id="empty"),
        pytest.param("not json\n", id="unreadable"),
        pytest.param(stream(INIT), id="no-result"),
        pytest.param(stream(INIT, {**DONE, "is_error": True}), id="error-result"),
        pytest.param(stream(DONE), id="no-init"),
    ],
)
def test_read_stream_session_that_cannot_be_checked_cannot_start(output):
    with pytest.raises(CannotStart):
        read_stream(output)
