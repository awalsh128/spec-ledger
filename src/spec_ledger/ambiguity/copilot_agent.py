"""GitHub Copilot CLI as a sampling agent.

The options and the events are checked against a fake model server (tests/ambiguity/test_isolation_checks.py).
No session with a real account has been run, so other kinds of event may still turn up. Each one makes the
reader discard its candidate.
"""

import json
import shlex

from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.sampling_container import UNTRIED, AgentCli
from spec_ledger.runners.runner import CannotStart

# Copilot saves every chat beside its login and has no option against it. A session therefore mounts the login
# volume read-only, here, and copies in only the file that holds the token.
SESSION_LOGIN_DIR = "/login"

# How many tools a model call offered is only in the saved chat, so the wrapper prints those records after the
# CLI's own output. A prompt or reply cannot forge one: its quotes are escaped there.
WRAPPER = f"""\
#!/bin/sh
cp {SESSION_LOGIN_DIR}/config.json "$COPILOT_HOME/" || exit 1
"$@"
status=$?
grep -h '^{{"type":"session.usage_record"' "$COPILOT_HOME"/session-state/*/events.jsonl
exit $status"""

# Events that show no tool. Any other kind counts as a tool, so an update that adds one cannot go unnoticed.
HARMLESS_EVENTS = frozenset({
    "session.start", "session.custom_agents_updated", "session.skills_loaded", "session.info",
    "session.warning", "session.mcp_servers_loaded", "session.tools_updated", "session.model_change",
    "session.usage_checkpoint", "session.usage_record", "instruction.update", "user.message",
    "model.call_start", "model.call_finished", "model.call_final_result", "assistant.turn_start",
    "assistant.reasoning", "assistant.reasoning_delta", "assistant.message_start", "assistant.message_delta",
    "assistant.message", "assistant.usage", "assistant.turn_end", "assistant.idle", "result",
})  # fmt: skip


def read_events(output: str) -> Sample:
    """The last message, with every tool the session offered or used.

    A session that did not finish, or has a model call whose tools were not counted, cannot show that no tool
    was used.
    """
    try:
        events = [json.loads(line) for line in output.splitlines() if line.strip()]
        ends = [event["exitCode"] for event in events if event["type"] == "result"]
        if ends != [0]:
            raise CannotStart("the session reported an error or did not finish")
        messages = [event["data"] for event in events if event["type"] == "assistant.message"]
        usages = [_usage(event) for event in events if event["type"] in USAGE_EVENTS]
        if not usages:
            raise CannotStart("the session did not say how many tools it offered")
        offered = max(int(usage["availableToolCount"]) for usage in usages)
        calls = [f"available: {offered} tools"] if offered else []
        calls += [_tool_name(event) for event in events if event["type"] not in HARMLESS_EVENTS]
        calls += [request["name"] for message in messages for request in message.get("toolRequests") or ()]
        return Sample(messages[-1]["content"], tuple(dict.fromkeys(calls)), str(usages[-1]["model"]))
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise CannotStart(f"the session log cannot be read: {type(error).__name__}") from error


# The published event, and the saved one that wraps the same fields.
USAGE_EVENTS = ("assistant.usage", "session.usage_record")


def _usage(event: dict) -> dict:
    data = event["data"]
    return data["usage"] if event["type"] == "session.usage_record" else data


def _tool_name(event: dict) -> str:
    return str((event.get("data") or {}).get("toolName") or event["type"])


def _write_wrapper(path: str) -> str:
    """The Dockerfile line that writes WRAPPER to `path`."""
    lines = " ".join(shlex.quote(line) for line in WRAPPER.splitlines())
    return f"RUN printf '%s\\n' {lines} > {path} && chmod +x {path}\n"


COPILOT = AgentCli(
    name="copilot",
    label="GitHub Copilot CLI",
    package="@github/copilot",
    version="1.0.129",
    login_dir="/home/node/.copilot",
    login_dir_variable="COPILOT_HOME",
    sign_in=("copilot", "login", "--device-code"),
    session=(
        "with-login", "copilot", "--output-format=json", "--available-tools=", "--disable-builtin-mcps",
        "--no-ask-user", "--no-custom-instructions", "--no-auto-update", "--disable-client-telemetry",
    ),
    tools_claim="off as counted by the CLI",
    read=read_events,
    needs_model=True,
    image_setup=(
        f"{_write_wrapper('/usr/local/bin/with-login')}"
        # A session that runs before the sign-in creates the volume from this folder, owner included.
        f"RUN mkdir {SESSION_LOGIN_DIR} && chown node:node {SESSION_LOGIN_DIR}\n"
    ),
    session_login_dir=SESSION_LOGIN_DIR,
    caveat=UNTRIED,
)  # fmt: skip
