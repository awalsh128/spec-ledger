"""Choosing an agent and running its sessions. The fake stands where `docker` stands."""

import subprocess
from dataclasses import replace

import pytest

from spec_ledger.ambiguity.agents import AGENTS, AgentSampler, caveats, choose_agent, sign_in_command
from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.sampling_container import OUTPUT_LIMIT
from spec_ledger.config import ConfigError, SamplerChoice
from spec_ledger.runners.runner import CannotStart

CLAUDE = SamplerChoice("claude")
REPLY = b"a reply"


@pytest.fixture
def plain_output(monkeypatch):
    """Claude Code, with its output taken as the reply so a test can choose any."""
    monkeypatch.setitem(AGENTS, "claude", replace(AGENTS["claude"], read=Sample))


@pytest.fixture
def docker(monkeypatch, plain_output):
    """Records every process started. Each one prints REPLY."""
    started = []

    def fake_run(command, **options):
        started.append((command, options))
        return subprocess.CompletedProcess(command, 0, REPLY, b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return started


def test_sample_runs_the_cli_only_inside_a_container_without_mounting_the_repository(docker):
    AgentSampler(CLAUDE, image="sampling-image").sample("write it")

    ((command, options),) = docker
    assert command[:2] == ["docker", "run"]
    mounts = [command[i + 1] for i, part in enumerate(command) if part in ("--volume", "-v", "--mount")]
    assert [mount.split(":")[0] for mount in mounts] == ["spec-ledger-claude-login"]
    for flag in ("--print", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
        assert flag in command
    assert command[command.index("--tools") + 1] == ""
    assert options["input"] == b"write it"


def test_sample_without_an_image_builds_it_once(docker):
    sampler = AgentSampler(CLAUDE)

    sampler.sample("one")
    sampler.sample("two")

    assert [command[1] for command, _ in docker] == ["build", "run", "run"]


@pytest.mark.parametrize(
    ("model", "passed"),
    [("", []), ("m", ["--model=m"]), ("--yolo", ["--model=--yolo"])],
    ids=["none", "named", "looks-like-a-flag"],
)
def test_sample_passes_the_model_as_one_word(docker, model, passed):
    AgentSampler(SamplerChoice("claude", model), image="image").sample("p")

    ((command, _),) = docker
    assert [part for part in command if "model" in part or part == "--yolo"] == passed


def test_sample_failed_session_says_how_to_sign_in(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda c, **_: subprocess.CompletedProcess(c, 1, b"", b"Not logged in\n")
    )

    with pytest.raises(CannotStart) as raised:
        AgentSampler(CLAUDE, image="image").sample("p")

    assert "Not logged in" in str(raised.value)
    assert sign_in_command("claude") in str(raised.value)


@pytest.mark.parametrize(
    ("spare", "refused"), [(-1, True), (0, False), (1, False)], ids=["over", "at", "under"]
)
def test_sample_output_longer_than_the_cap_cannot_be_checked(docker, spare, refused):
    sampler = AgentSampler(CLAUDE, image="image", output_limit=len(REPLY) + spare)

    if refused:
        with pytest.raises(CannotStart, match="too much"):
            sampler.sample("p")
        return
    assert sampler.sample("p").text == REPLY.decode()


@pytest.mark.parametrize(
    ("stop", "raised"),
    [(subprocess.TimeoutExpired("docker", 1), CannotStart), (KeyboardInterrupt(), KeyboardInterrupt)],
    ids=["timed-out", "interrupted"],
)
def test_sample_stopped_session_container_is_removed(monkeypatch, stop, raised):
    commands = []

    def fake_run(command, **options):
        commands.append(command)
        if command[1] == "run":
            raise stop
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(raised):
        AgentSampler(CLAUDE, image="image").sample("p")

    name = commands[0][commands[0].index("--name") + 1]
    assert commands[-1] == ["docker", "rm", "--force", name]


def test_output_limit_shipped_value():
    assert OUTPUT_LIMIT == 8 * 1024 * 1024


def test_agent_sampler_identity_changes_with_the_options_passed(monkeypatch):
    before = AgentSampler(CLAUDE).identity
    changed = replace(AGENTS["claude"], session=(*AGENTS["claude"].session, "--another-option"))
    monkeypatch.setitem(AGENTS, "claude", changed)

    assert AgentSampler(CLAUDE).identity != before


def test_choose_agent_naming_another_agent_drops_the_configured_model(monkeypatch):
    monkeypatch.setitem(AGENTS, "other", replace(AGENTS["claude"], name="other"))
    configured = SamplerChoice("claude", "claude-model")

    assert choose_agent(configured, agent="other") == SamplerChoice("other")
    assert choose_agent(configured, agent="claude") == configured


def test_choose_agent_unknown_agent_is_an_error_naming_the_known_ones():
    with pytest.raises(ConfigError, match="unknown agent nobody: expected one of claude"):
        choose_agent(SamplerChoice("nobody"))


@pytest.mark.parametrize("named", ["configured", "flag"])
def test_choose_agent_that_needs_a_model_takes_it_from_either_place(named):
    configured = SamplerChoice("copilot", "m" if named == "configured" else "")

    assert choose_agent(configured, model="m" if named == "flag" else "") == SamplerChoice("copilot", "m")


@pytest.mark.parametrize("agent", ["copilot", "codex"])
def test_choose_agent_that_needs_a_model_without_one_is_an_error(agent):
    with pytest.raises(ConfigError, match=f"{agent} needs a model"):
        choose_agent(SamplerChoice("claude", "claude-model"), agent=agent)


def test_caveats_name_only_the_untried_agents():
    for label in ("GitHub Copilot CLI", "Codex CLI"):
        assert f"{label} is not yet tried with a real account." in caveats()
    assert "Claude Code" not in caveats()


@pytest.mark.parametrize(
    ("failure", "hinted"),
    [
        (subprocess.CompletedProcess([], 1, b"", b"Invalid API key"), True),
        (subprocess.TimeoutExpired("docker", 300), False),
        (FileNotFoundError("docker"), False),
    ],
    ids=["session-failed", "timed-out", "no-docker"],
)
def test_sample_failed_session_names_the_sign_in_only_when_it_may_help(monkeypatch, failure, hinted):
    def run(command, **options):
        if command[:2] == ["docker", "rm"]:
            return subprocess.CompletedProcess(command, 0, b"", b"")
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(subprocess, "run", run)

    with pytest.raises(CannotStart) as raised:
        AgentSampler(CLAUDE, image="sampling-image").sample("write it")

    assert ("If you have not signed in, do it once with: " in str(raised.value)) == hinted
