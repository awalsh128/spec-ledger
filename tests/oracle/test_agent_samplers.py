"""Sampling with an agent CLI other than Claude Code. No test signs in, starts a CLI or needs Docker: the
fake stands where `docker` stands.

The Codex and Copilot events are written by hand from their published types, not recorded. The recorded
request and the owner's trial (isolation checks 4 and 9) confirm them before either agent is called supported.

New public surface these tests pin:
  config.SamplerChoice(agent, model), read from the `sampler` key of spec-ledger.yaml
  ambiguity.agents: AGENTS (name -> AgentCli), AgentSampler(choice, image=None), choose_agent, sign_in_command
  main(["search", PROJECT, "--agent", NAME, "--model", MODEL]) and main(["sign-in", PROJECT, "--agent", NAME])
"""

import json
import subprocess
from itertools import combinations

import pytest
from projects import Project

from spec_ledger.ambiguity.agents import AGENTS, AgentSampler, choose_agent, sign_in_command
from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.search import search_project
from spec_ledger.cli import main
from spec_ledger.config import ConfigError, SamplerChoice, load_config
from spec_ledger.doctor import CommandResult, has_blocking_failure, run_doctor
from spec_ledger.runners.runner import CannotStart

NAMES = ("claude", "codex", "copilot")
TEXT = "no code here"  # discarded before any candidate is run, so no runner container is needed


def usage(tools=0):
    return {"type": "assistant.usage", "data": {"model": "model-x", "availableToolCount": tools}}


def codex_item(kind, **fields):
    return {"type": "item.completed", "item": {"id": "item_1", "type": kind, **fields}}


CODEX_END = {"type": "turn.completed", "usage": {}}
COPILOT_MESSAGE = {"type": "assistant.message", "data": {"content": TEXT, "messageId": "m1"}}
COPILOT_END = {"type": "result", "exitCode": 0}
CLEAN = {
    "claude": (
        {"type": "system", "subtype": "init", "tools": [], "model": "model-x"},
        {"type": "result", "subtype": "success", "is_error": False, "result": TEXT},
    ),
    "codex": (
        {"type": "thread.started", "thread_id": "t1"},
        {"type": "turn.started"},
        codex_item("reasoning", text="thinking"),
        codex_item("agent_message", text=TEXT),
        CODEX_END,
    ),
    "copilot": ({"type": "session.start", "data": {}}, COPILOT_MESSAGE, usage(), COPILOT_END),
}


def stream(events):
    return "".join(json.dumps(event) + "\n" for event in events)


def choice(name, model="model-x"):
    return SamplerChoice(name, model)


@pytest.fixture
def docker(monkeypatch):
    """Records every process started and answers each session with that agent's clean stream."""
    started = []

    def fake_run(command, **options):
        started.append((command, options))
        name = next((n for n in NAMES if n in command), "claude")
        return subprocess.CompletedProcess(command, 0, stream(CLEAN[name]).encode(), b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return started


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def configure(project, sampler):
    path = project.root / "spec-ledger.yaml"
    path.write_text(f"specs: [pricing.md]\nsource_roots: [src]\nsampler: {sampler}\n", encoding="utf-8")


# Isolation: the same container rules for every agent


def test_agents_are_a_fixed_list():
    assert set(AGENTS) == set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_session_mounts_only_that_agents_login_and_drops_privileges(docker, name):
    AgentSampler(choice(name), image="image").sample("the prompt")

    ((command, options),) = docker
    assert command[:2] == ["docker", "run"]
    arguments = command[: command.index("image")]
    mounts = [arguments[i + 1] for i, part in enumerate(arguments) if part == "--volume"]
    assert [mount.split(":")[0] for mount in mounts] == [f"spec-ledger-{name}-login"]
    assert not any(
        part.startswith(("-v", "-e", "--env", "--mount", "--privileged", "--network", "--cap-add"))
        for part in arguments
    )
    assert arguments[arguments.index("--cap-drop") + 1] == "ALL"
    assert arguments[arguments.index("--security-opt") + 1] == "no-new-privileges"
    assert options["input"] == b"the prompt" and "the prompt" not in command


def test_copilot_session_cannot_write_its_login_volume(docker):
    AgentSampler(choice("copilot"), image="image").sample("p")

    ((command, _),) = docker
    assert command[command.index("--volume") + 1].endswith(":ro")


def test_no_two_agents_share_a_login_volume_or_an_image():
    for one, other in combinations(AGENTS.values(), 2):
        assert one.login_volume != other.login_volume
        assert one.image != other.image


@pytest.mark.parametrize("name", NAMES)
def test_image_pins_the_version_and_runs_unprivileged(name):
    agent = AGENTS[name]

    assert f"@{agent.version}\n" in agent.dockerfile
    assert "\nUSER node\n" in agent.dockerfile


@pytest.mark.parametrize(
    ("name", "flags"),
    [
        ("claude", ("--tools", "--safe-mode", "--strict-mcp-config", "--no-session-persistence")),
        ("codex", ("shell_tool", 'web_search="disabled"', "--ephemeral", "--ignore-user-config")),
        ("copilot", ("--available-tools=", "--disable-builtin-mcps", "--no-custom-instructions")),
    ],
)
def test_session_asks_for_every_tool_the_cli_can_turn_off_to_be_off(name, flags):
    session = AGENTS[name].session

    assert set(flags) <= set(session)
    assert not {"--allow-all", "--allow-all-tools", "--yolo", "danger-full-access"} & set(session)


# Reading a session: anything that is not plainly a reply counts as a tool


@pytest.mark.parametrize("name", NAMES)
def test_clean_session_gives_the_text_and_no_tool_call(name):
    sample = AGENTS[name].read(stream(CLEAN[name]))

    assert (sample.text, sample.tool_calls) == (TEXT, ())


@pytest.mark.parametrize(
    ("name", "event"),
    [
        pytest.param("codex", codex_item("tool_call", tool="exec"), id="codex-exec"),
        pytest.param("codex", codex_item("command_execution", status="declined"), id="codex-declined"),
        pytest.param("codex", codex_item("file_change", status="failed"), id="codex-failed-patch"),
        pytest.param("codex", codex_item("web_search"), id="codex-web"),
        pytest.param("codex", {**codex_item("tool_call", tool="exec"), "type": "item.started"}, id="codex-unfinished"),
        pytest.param("codex", codex_item("a_kind_added_later"), id="codex-unknown-item"),
        pytest.param("codex", {"type": "an.event.added.later"}, id="codex-unknown-event"),
        pytest.param("copilot", {"type": "tool.execution_start", "data": {"toolName": "bash"}}, id="copilot-tool"),
        pytest.param("copilot", {"type": "permission.completed", "data": {}}, id="copilot-denied"),
        pytest.param("copilot", usage(tools=1), id="copilot-tool-offered"),
        pytest.param("copilot", {"type": "event.added.later", "data": {}}, id="copilot-unknown-event"),
        pytest.param(
            "copilot",
            {"type": "assistant.message", "data": {"content": "", "toolRequests": [{"name": "view"}]}},
            id="copilot-tool-request",
        ),
    ],
)
def test_session_with_a_tool_or_an_unknown_event_is_marked_as_using_a_tool(name, event):
    *start, end = CLEAN[name]

    assert AGENTS[name].read(stream([*start, event, end])).tool_calls


@pytest.mark.parametrize(
    ("name", "events"),
    [
        pytest.param("codex", CLEAN["codex"][:-1], id="codex-unfinished"),
        pytest.param("codex", (*CLEAN["codex"][:-1], {"type": "turn.failed", "error": {}}), id="codex-failed"),
        pytest.param("copilot", CLEAN["copilot"][:-1], id="copilot-unfinished"),
        pytest.param("copilot", (*CLEAN["copilot"][:-1], {"type": "result", "exitCode": 1}), id="copilot-failed"),
        pytest.param("copilot", (COPILOT_MESSAGE, COPILOT_END), id="copilot-no-tool-count"),
        pytest.param("codex", (), id="codex-empty"),
        pytest.param("copilot", (), id="copilot-empty"),
    ],
)
def test_session_that_cannot_be_checked_gives_no_sample(name, events):
    with pytest.raises(CannotStart):
        AGENTS[name].read(stream(events))


# Cached samples


def test_identity_differs_by_agent_and_model_and_names_the_version():
    choices = [choice(name, model) for name in NAMES for model in ("model-x", "model-y")]
    identities = [AgentSampler(each).identity for each in choices]

    assert len(set(identities)) == len(identities)
    assert identities == [AgentSampler(each).identity for each in choices]
    for each, identity in zip(choices, identities, strict=True):
        assert AGENTS[each.agent].version in identity and each.model in identity


def test_sample_of_one_agent_is_never_reused_for_another(project):
    class Counting:
        def __init__(self, name):
            self.identity = AgentSampler(choice(name)).identity
            self.sessions = 0

        def sample(self, prompt):
            self.sessions += 1
            return Sample(TEXT)

    first, other, again = Counting("codex"), Counting("copilot"), Counting("codex")
    for sampler in (first, other, again):
        search_project(project.root, sampler, count=2)

    assert (first.sessions, other.sessions, again.sessions) == (2, 2, 0)


# Choosing the agent


@pytest.mark.parametrize(
    ("sampler", "flags", "expected"),
    [
        pytest.param(None, {}, SamplerChoice("claude", ""), id="default"),
        pytest.param("{ agent: codex, model: m }", {}, choice("codex", "m"), id="configured"),
        pytest.param("{ agent: codex, model: m }", {"model": "n"}, choice("codex", "n"), id="model-flag"),
        pytest.param(
            "{ agent: codex, model: m }", {"agent": "copilot", "model": "n"}, choice("copilot", "n"), id="flags"
        ),
        pytest.param(
            "{ agent: codex, model: m }", {"agent": "claude"}, choice("claude", ""), id="model-stays-with-its-agent"
        ),
    ],
)
def test_agent_comes_from_the_flag_then_the_configuration_then_claude(project, sampler, flags, expected):
    if sampler:
        configure(project, sampler)

    assert choose_agent(load_config(project.root).sampler, **flags) == expected


@pytest.mark.parametrize(
    "sampler",
    [
        pytest.param("{ agent: aider, model: m }", id="unknown-agent"),
        pytest.param("{ agent: codex }", id="no-model"),
        pytest.param("{ agent: codex, model: m, image: evil }", id="image"),
        pytest.param("{ agent: codex, model: m, command: evil }", id="command"),
        pytest.param("codex", id="not-a-mapping"),
    ],
)
def test_configuration_cannot_name_an_unknown_agent_an_image_or_a_command(project, docker, sampler):
    configure(project, sampler)

    assert main(["search", str(project.root), "--yes"]) == 1
    assert docker == []


def test_search_names_the_agent_and_starts_nothing_without_a_yes(project, docker, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _: "n")

    assert main(["search", str(project.root), "--agent", "copilot", "--model", "m"]) == 1
    assert "GitHub Copilot CLI" in capsys.readouterr().out
    assert docker == []


@pytest.mark.parametrize(
    ("name", "claim"),
    [
        ("claude", "tools: off as reported by the CLI"),
        ("codex", "tools: some offered by the CLI; none used, as reported by the CLI"),
        ("copilot", "tools: off as counted by the CLI"),
    ],
)
def test_search_result_claims_only_what_that_cli_reports(project, docker, capsys, name, claim):
    main(["search", str(project.root), "--yes", "--agent", name, "--model", "m"])

    assert claim in capsys.readouterr().out


# Sign-in


@pytest.mark.parametrize("name", NAMES)
def test_sign_in_builds_the_image_and_prints_the_command_without_running_it(project, docker, capsys, name):
    assert main(["sign-in", str(project.root), "--agent", name]) == 0

    assert [command[:2] for command, _ in docker] == [["docker", "build"]]
    command = sign_in_command(name)
    assert command in capsys.readouterr().out
    assert command.startswith("docker run --rm -it ")
    assert f"spec-ledger-{name}-login:" in command and AGENTS[name].image in command


# doctor


class Machine:
    def __init__(self, sampler_ready):
        self.sampler_ready = sampler_ready
        self.commands = []

    def run(self, command):
        self.commands.append(command)
        about_sampler = any("spec-ledger-" in part for part in command)
        return CommandResult(int(about_sampler and not self.sampler_ready), "")

    def can_reach(self, host, port):
        return True


@pytest.mark.parametrize(("ready", "status"), [(True, "ok"), (False, "failed")])
def test_doctor_reports_the_configured_agent_without_blocking_or_starting_it(project, ready, status):
    configure(project, "{ agent: codex, model: m }")
    machine = Machine(ready)

    checks = run_doctor(project.root, machine)

    found = [check for check in checks if check.name.startswith("Codex CLI")]
    assert [check.status for check in found] == [status, status]
    assert all("sign-in --agent codex" in check.fix for check in found if check.status == "failed")
    assert not has_blocking_failure(checks)
    assert not any(command[:2] == ["docker", "run"] for command in machine.commands)


def test_doctor_without_a_sampler_key_says_nothing_about_agents(project):
    machine = Machine(sampler_ready=False)

    run_doctor(project.root, machine)

    assert not any("spec-ledger-" in part for command in machine.commands for part in command)


def test_init_says_what_a_search_sends_and_to_whom(tmp_path, capsys):
    (tmp_path / "src").mkdir()
    (tmp_path / "spec.md").write_text("Gold members get 10% off.\n", encoding="utf-8")

    assert main(["init", str(tmp_path), "--spec", "spec.md", "--source", "src"]) == 0

    printed = capsys.readouterr().out
    assert "clause text and records" in printed and "Claude Code" in printed
