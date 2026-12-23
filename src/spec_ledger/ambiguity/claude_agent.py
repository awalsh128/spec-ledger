"""Claude Code as a sampling agent.

The options and the stream format are checked against a fake model server
(tests/ambiguity/test_isolation_checks.py). No session with a real sign-in has been run with this version.
"""

import json

from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.sampling_container import AgentCli
from spec_ledger.runners.runner import CannotStart


def read_stream(output: str) -> Sample:
    """The final text, with every tool the session says it had or used.

    A stream without both its opening and its result cannot show that no tool was used.
    """
    try:
        events = [json.loads(line) for line in output.splitlines() if line.strip()]
        init = next(e for e in events if e.get("type") == "system" and e.get("subtype") == "init")
        result = next(e for e in events if e.get("type") == "result")
        if result.get("is_error") or not isinstance(result.get("result"), str):
            raise CannotStart(f"the session reported an error: {result.get('subtype')}")
        calls = [f"available: {name}" for name in init["tools"]]
        replies = (event for event in events if event.get("type") == "assistant")
        calls += [call for reply in replies for call in _tools_used(reply["message"]["content"])]
    except (
        json.JSONDecodeError,
        StopIteration,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        raise CannotStart(
            f"the session log cannot be read: {type(error).__name__}",
        ) from error
    return Sample(result["result"], tuple(calls), str(init.get("model", "")))


def _tools_used(content: list) -> list[str]:
    """Every part of a reply that is neither text nor thinking."""
    return [
        str(part.get("name") or part.get("type"))
        for part in content
        if part.get("type") != "text" and part.get("type") != "thinking"
    ]


# Even with every tool off, Claude Code reads a file the prompt names as @path, sends it to the model and
# shows no tool call for it. The prompt holds spec text, which could name the login's own credential file.
NO_FILE_MENTIONS = json.dumps(
    {"env": {"CLAUDE_CODE_DISABLE_ATTACHMENTS": "1"}, "permissions": {"deny": ["Read"]}},
)

CLAUDE = AgentCli(
    name="claude",
    label="Claude Code",
    package="@anthropic-ai/claude-code",
    version="2.1.337",
    login_dir="/home/node/.claude",
    login_dir_variable="CLAUDE_CONFIG_DIR",
    sign_in=("claude",),
    session=(
        "claude", "--print", "--output-format", "stream-json", "--verbose", "--tools", "",
        "--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--settings", NO_FILE_MENTIONS,
    ),
    tools_claim="off as reported by the CLI",
    read=read_stream,
)  # fmt: skip
