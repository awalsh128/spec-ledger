"""OpenAI Codex CLI as a sampling agent.

Codex cannot turn every tool off and does not say which ones it offers. It does report each call, so a session
that made one is discarded. The options and the events are checked against a fake model server
(tests/ambiguity/test_isolation_checks.py). No session with a real account has been run.
"""

import json

from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.sampling_container import UNTRIED, AgentCli, login_folder, script_lines
from spec_ledger.runners.runner import CannotStart

# Codex writes databases beside its login and reads instruction files there. A session therefore mounts the
# login volume here and gets a new Codex home that holds only a link to the login. The link stays writable,
# because Codex rewrites a ChatGPT login when it refreshes it.
SESSION_LOGIN_DIR = "/login"
WRAPPER = f"""\
#!/bin/sh
[ -s {SESSION_LOGIN_DIR}/auth.json ] || {{ echo "not signed in" >&2; exit 1; }}
ln -sf {SESSION_LOGIN_DIR}/auth.json "$CODEX_HOME/auth.json" && exec "$@\""""

# `codex login --with-api-key` refuses a terminal, and piping a key in would leave it in the shell's history.
SAVE_API_KEY = """\
#!/bin/bash
read -rsp "OpenAI API key (not shown as you type): " key && echo
printf "%s" "$key" | codex login --with-api-key"""

# Events and items that show no tool. Any other kind counts as one, so an update that adds a kind cannot go
# unnoticed. An error in a turn that still completed is a lost connection that Codex made again.
HARMLESS_EVENTS = frozenset({"thread.started", "turn.started", "turn.completed", "error"})
HARMLESS_ITEMS = frozenset({"agent_message", "reasoning", "error"})


def read_events(output: str) -> Sample:
    """The last message, with every tool the session used. Codex does not say which model answered.

    A session whose turn did not complete cannot show that no tool was used.
    """
    try:
        events = [json.loads(line) for line in output.splitlines() if line.strip()]
        kinds = {event["type"] for event in events}
        if "turn.completed" not in kinds or "turn.failed" in kinds:
            raise CannotStart("the session reported an error or did not finish")
        unknown = [event for event in events if event["type"] not in HARMLESS_EVENTS]
        items = [event["item"] for event in unknown if "item" in event]
        calls = [event["type"] for event in unknown if "item" not in event]
        calls += [item.get("tool") or item["type"] for item in items if item["type"] not in HARMLESS_ITEMS]
        finished = [event["item"] for event in events if event["type"] == "item.completed"]
        messages = [item["text"] for item in finished if item["type"] == "agent_message"]
        return Sample(messages[-1], tuple(dict.fromkeys(calls)))
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise CannotStart(f"the session log cannot be read: {type(error).__name__}") from error


CODEX = AgentCli(
    name="codex",
    label="Codex CLI",
    package="@openai/codex",
    version="0.179.0",
    login_dir="/home/node/.codex",
    login_dir_variable="CODEX_HOME",
    sign_in=("save-api-key",),
    session=(
        "with-login", "codex", "exec", "-", "--json", "--ephemeral", "--skip-git-repo-check",
        "--ignore-user-config", "--ignore-rules", "--sandbox", "read-only", "-c", 'approval_policy="never"',
        # Tools that have a switch.
        "--disable", "shell_tool", "--disable", "view_image", "--disable", "sleep_tool",
        "--disable", "model_catalog_lookup", "--disable", "image_generation", "--disable", "goals",
        "--disable", "apps", "--disable", "plugins", "--no-subagents", "-c", 'web_search="disabled"',
        # Instructions that a session has no use for, and usage reports.
        "-c", "project_doc_max_bytes=0", "-c", "skills.include_instructions=false",
        "-c", "include_permissions_instructions=false", "-c", "analytics.enabled=false",
    ),
    tools_claim="some offered by the CLI; none used, as reported by the CLI",
    read=read_events,
    needs_model=True,
    image_setup=(
        script_lines("/usr/local/bin/with-login", WRAPPER)
        + script_lines("/usr/local/bin/save-api-key", SAVE_API_KEY)
        + login_folder(SESSION_LOGIN_DIR)
    ),
    session_login=SESSION_LOGIN_DIR,
    caveat=UNTRIED,
)  # fmt: skip
