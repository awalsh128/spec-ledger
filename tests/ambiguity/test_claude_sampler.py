"""The Claude Code adapter, over hand-written streams. No real session has been recorded or run."""

import json
import subprocess

import pytest

from spec_ledger.ambiguity.claude_sampler import OUTPUT_LIMIT, ClaudeSampler, read_stream, sign_in_command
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


def test_sample_runs_the_cli_only_inside_a_container_without_mounting_the_repository(monkeypatch):
    commands = []

    def fake_run(command, **options):
        commands.append((command, options))
        return subprocess.CompletedProcess(command, 0, stream(INIT, DONE).encode(), b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    sampler = ClaudeSampler(image="sampling-image")

    sampler.sample("write it")

    ((command, options),) = commands
    assert command[:2] == ["docker", "run"]
    mounts = [command[i + 1] for i, part in enumerate(command) if part in ("--volume", "-v", "--mount")]
    assert [mount.split(":")[0] for mount in mounts] == ["spec-ledger-claude-login"]
    for flag in ("--print", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
        assert flag in command
    assert command[command.index("--tools") + 1] == ""
    assert options["input"] == b"write it"


def test_sign_in_command_is_for_the_person_to_run():
    command = sign_in_command("sampling-image")

    assert command.startswith("docker run")
    assert "-it" in command
    assert "spec-ledger-claude-login" in command


@pytest.mark.parametrize(
    ("spare", "refused"), [(-1, True), (0, False), (1, False)], ids=["over", "at", "under"]
)
def test_sample_output_longer_than_the_cap_cannot_be_checked(monkeypatch, spare, refused):
    output = stream(INIT, DONE)
    monkeypatch.setattr(
        subprocess, "run", lambda c, **o: subprocess.CompletedProcess(c, 0, output.encode(), b"")
    )
    sampler = ClaudeSampler(image="image", output_limit=len(output) + spare)

    if refused:
        with pytest.raises(CannotStart, match="too much"):
            sampler.sample("p")
        return
    assert sampler.sample("p").text == DONE["result"]


def test_sample_timed_out_session_container_is_removed(monkeypatch):
    commands = []

    def fake_run(command, **options):
        commands.append(command)
        if command[1] == "run":
            raise subprocess.TimeoutExpired(command, 1)
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    sampler = ClaudeSampler(image="image")

    with pytest.raises(CannotStart):
        sampler.sample("p")

    name = commands[0][commands[0].index("--name") + 1]
    assert commands[-1] == ["docker", "rm", "--force", name]


def test_output_limit_shipped_value():
    assert OUTPUT_LIMIT == 8 * 1024 * 1024
