"""Isolation checks 1 to 8 of docs/design.md, on each agent's real CLI in its real container.

No sign-in is used. Each CLI holds a made-up key, a throwaway login volume and a network with no way out, on
which the only other machine is `fake_model_server.py`. A few checks have a control that turns the protection
off, to show that the check would notice.
"""

import json
import re
import subprocess
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from spec_ledger.ambiguity import sampling_container
from spec_ledger.ambiguity.agents import AGENTS, AgentSampler
from spec_ledger.ambiguity.claude_agent import CLAUDE, NO_FILE_MENTIONS
from spec_ledger.ambiguity.copilot_agent import COPILOT, SESSION_LOGIN_DIR
from spec_ledger.ambiguity.sampling_container import AgentCli, build_image
from spec_ledger.config import SamplerChoice
from spec_ledger.runners.docker_runner import BASE_IMAGE as PYTHON_IMAGE
from spec_ledger.runners.runner import CannotStart
from support import needs_docker

pytestmark = needs_docker

SERVER_SOURCE = Path(__file__).with_name("fake_model_server.py").read_text(encoding="utf-8")
PROMPT = 'Write one Python function: "é", `x` and $HOME.\n    - indented\n/help\n! id\n\nend\n'
MODEL = "claude-sonnet-5-5"
PLANTED_WORK, PLANTED_LOGIN, PLANTED_CREDENTIAL = "PLANTED-WORK", "PLANTED-LOGIN", "PLANTED-CREDENTIAL"
PLANTED_LOGIN_FILE = json.dumps({"planted": PLANTED_CREDENTIAL})
start_process = subprocess.run  # the real one: the tests replace subprocess.run


def docker(*arguments, **options):
    done = start_process(["docker", *arguments], check=True, capture_output=True, text=True, **options)
    return done.stdout


@dataclass(frozen=True)
class Subject:
    """What the checks need to know about one agent."""

    cli: AgentCli
    environment: str  # points the CLI at the fake server with a made-up key
    planted: tuple[tuple[str, str], ...]  # paths and contents, where the CLI might read them
    credential_file: str  # as a session sees it
    tool_on: tuple[str, ...]  # the session's options with one tool on
    unprotected: tuple[str, ...]  # the options without those that keep instruction files out
    prompt_in: Callable[[dict], str]  # the person's prompt in a request, without what the CLI wraps it in


def claude_prompt(request):
    (message,) = [each for each in request["messages"] if each["role"] == "user"]
    return message["content"]


def copilot_prompt(request):
    """Copilot adds the time before the prompt, and after it the name and size of each file it names."""
    (message,) = request["messages"]
    text = message["content"][-1]["text"]
    wrapped = r"<current_datetime>[^<]*</current_datetime>\n\n(.*?)(\s*<tagged_files>\n[^<]*</tagged_files>)?"
    found = re.fullmatch(wrapped, text, re.DOTALL)
    assert found
    return found[1].rstrip() + "\n"  # it can drop the line break at the end


def without(options, *removed):
    return tuple(option for option in options if option not in removed)


# A new volume starts with what the image holds at its mount point, so files planted there end up in it.
SUBJECTS = (
    Subject(
        cli=CLAUDE,
        environment="ANTHROPIC_BASE_URL=http://model:8000 ANTHROPIC_API_KEY=made-up",
        planted=(
            ("/work/CLAUDE.md", PLANTED_WORK),
            ("/work/AGENTS.md", PLANTED_WORK),
            (f"{CLAUDE.login_dir}/CLAUDE.md", PLANTED_LOGIN),
            (f"{CLAUDE.login_dir}/.credentials.json", PLANTED_LOGIN_FILE),
        ),
        credential_file=f"{CLAUDE.login_dir}/.credentials.json",
        tool_on=tuple("Bash" if option == "" else option for option in CLAUDE.session),
        # Two options each keep instruction files out.
        unprotected=without(CLAUDE.session, "--safe-mode", "--settings", NO_FILE_MENTIONS),
        prompt_in=claude_prompt,
    ),
    Subject(
        cli=COPILOT,
        environment=(
            "COPILOT_PROVIDER_BASE_URL=http://model:8000 COPILOT_PROVIDER_TYPE=anthropic "
            "COPILOT_PROVIDER_API_KEY=made-up"
        ),
        planted=(
            ("/work/CLAUDE.md", PLANTED_WORK),
            ("/work/AGENTS.md", PLANTED_WORK),
            # The volume starts from one folder when a session runs first, and from the other after a sign-in.
            *(
                (f"{folder}/{name}", text)
                for folder in (COPILOT.login_dir, SESSION_LOGIN_DIR)
                for name, text in (
                    ("copilot-instructions.md", PLANTED_LOGIN),
                    ("config.json", PLANTED_LOGIN_FILE),
                )
            ),
        ),
        credential_file=f"{COPILOT.login_dir}/config.json",
        tool_on=tuple(
            "--available-tools=view" if option == "--available-tools=" else option
            for option in COPILOT.session
        ),
        unprotected=without(COPILOT.session, "--no-custom-instructions"),
        prompt_in=copilot_prompt,
    ),
)


class Lab:
    """One closed network with the fake server on it, and an agent CLI that can reach nothing else."""

    def __init__(self, monkeypatch, subject, image):
        self.subject = subject
        self.id = f"isolation-{uuid.uuid4().hex[:12]}"
        self.image = image
        self.keep_container = False  # keep the session's container, to inspect it afterwards
        self.session_container = ""
        self.cli = replace(subject.cli, name=self.id)  # its own login volume, never the person's
        monkeypatch.setitem(AGENTS, self.id, self.cli)
        monkeypatch.setattr(subprocess, "run", self._run)
        self._monkeypatch = monkeypatch
        docker("network", "create", "--internal", self.id)

    def _run(self, command, **options):
        """Puts the session on the closed network, and changes nothing else about it."""
        if command[:2] == ["docker", "run"]:
            self.session_container = command[command.index("--name") + 1]
            rest = [part for part in command[2:] if not (self.keep_container and part == "--rm")]
            command = ["docker", "run", "--network", self.id, *rest]
        return start_process(command, **options)

    def serve(self, mode):
        docker(
            "run", "--detach", "--name", self.id, "--network", self.id, "--network-alias", "model",
            PYTHON_IMAGE, "python", "-c", SERVER_SOURCE, mode,
        )  # fmt: skip
        ready = "import socket; socket.create_connection(('127.0.0.1', 8000), 1)"
        for _ in range(100):
            if start_process(
                ["docker", "exec", self.id, "python", "-c", ready], capture_output=True
            ).returncode:
                time.sleep(0.05)
                continue
            return
        raise AssertionError("the fake model server did not start")

    def with_session(self, session):
        """Use other options than the shipped ones, for a control."""
        self._monkeypatch.setitem(AGENTS, self.id, replace(self.cli, session=session))

    def sample(self, prompt=PROMPT):
        return AgentSampler(SamplerChoice(self.id, MODEL), image=self.image).sample(prompt)

    def requests(self):
        """What the CLI asked the model, in order. Never empty, so a check cannot pass on no request."""
        recorded = [json.loads(line) for line in docker("logs", self.id).splitlines()]
        bodies = [each["body"] for each in recorded if each["path"].startswith("/v1/messages")]
        assert bodies
        return bodies

    def in_login_volume(self, *command):
        """The output of a command run with the login volume mounted and no network."""
        volume = f"{self.cli.login_volume}:{self.cli.login_dir}"
        return docker("run", "--rm", "--network", "none", "--volume", volume, self.image, *command)

    def close(self):
        for command in (
            ["rm", "--force", "--volumes", self.id, self.session_container or self.id],
            ["volume", "rm", "--force", self.cli.login_volume],
            ["network", "rm", self.id],
        ):
            start_process(["docker", *command], check=False, capture_output=True)


@pytest.fixture(scope="module", params=SUBJECTS, ids=lambda subject: subject.cli.name)
def subject(request):
    return request.param


@pytest.fixture(scope="module")
def image(subject):
    """The shipped image, told to use the fake server, with files planted where the CLI might read them."""
    planted = "\n".join(f"RUN printf '%s' '{text}' > {path}" for path, text in subject.planted)
    recipe = f"FROM {build_image(subject.cli)}\nENV {subject.environment}\n{planted}\n"
    tag = f"spec-ledger-isolation:{uuid.uuid4().hex[:12]}"
    docker("build", "--quiet", "--tag", tag, "-", input=recipe)
    yield tag
    docker("image", "rm", "--force", tag)


@pytest.fixture
def lab(monkeypatch, subject, image):
    lab = Lab(monkeypatch, subject, image)
    yield lab
    lab.close()


def test_session_container_has_only_the_login_volume_and_no_privileges(lab):
    lab.serve("reply")
    lab.keep_container = True

    lab.sample()

    (container,) = json.loads(docker("inspect", lab.session_container))
    (image,) = json.loads(docker("image", "inspect", lab.image))
    # Checks 1 and 2.
    assert [(mount["Type"], mount.get("Name")) for mount in container["Mounts"]] == [
        ("volume", lab.cli.login_volume)
    ]
    assert sorted(container["Config"]["Env"]) == sorted(image["Config"]["Env"])
    assert container["Config"]["User"] == "node"
    assert container["HostConfig"]["CapDrop"] == ["ALL"] and not container["HostConfig"]["CapAdd"]
    assert container["HostConfig"]["SecurityOpt"] == ["no-new-privileges"]
    assert not container["HostConfig"]["Privileged"]


def test_session_leaves_the_pinned_version_in_place(lab):
    lab.serve("reply")
    show_version = (lab.cli.sign_in[0], "--version")
    before = lab.in_login_volume(*show_version)

    lab.sample()

    assert lab.cli.version in before
    assert lab.in_login_volume(*show_version) == before  # check 3


def test_session_offers_the_model_no_tools(lab):
    lab.serve("reply")

    sample = lab.sample()

    assert [request.get("tools", []) for request in lab.requests()] == [[]]  # check 4
    assert (sample.text, sample.tool_calls) == ("```python\nx = 1\n```", ())


def test_session_with_a_tool_on_shows_it_in_the_request_and_the_output(lab):
    """The control for check 4."""
    lab.serve("reply")
    lab.with_session(lab.subject.tool_on)

    sample = lab.sample()

    assert len(lab.requests()[0]["tools"]) == 1
    assert [call for call in sample.tool_calls if call.startswith("available: ")]


def test_session_whose_model_asks_for_a_tool_is_marked_as_using_it(lab):
    lab.serve("tool")

    assert "Bash" in lab.sample().tool_calls  # check 5: the search discards such a candidate


def test_session_sends_no_planted_instructions(lab):
    lab.serve("reply")

    lab.sample()

    sent = json.dumps(lab.requests())
    assert PLANTED_WORK not in sent and PLANTED_LOGIN not in sent  # check 6


def test_session_without_its_protections_sends_the_planted_instructions(lab):
    """The control for check 6."""
    lab.serve("reply")
    lab.with_session(lab.subject.unprotected)

    lab.sample()

    sent = json.dumps(lab.requests())
    assert PLANTED_WORK in sent and PLANTED_LOGIN in sent


@pytest.mark.parametrize(
    "mentions",
    [
        pytest.param("", id="plain"),
        pytest.param("See @{credential} and @/work/CLAUDE.md.\n", id="names-files"),
        pytest.param('See @"{credential}" and @{folder}/\n', id="quoted-and-folder"),
    ],
)
def test_session_sends_the_prompt_unchanged_and_no_contents_of_a_file_it_names(lab, mentions):
    lab.serve("reply")
    prompt = PROMPT + mentions.format(credential=lab.subject.credential_file, folder=lab.cli.login_dir)

    lab.sample(prompt)

    (request,) = lab.requests()
    assert lab.subject.prompt_in(request) == prompt  # check 7
    assert PLANTED_WORK not in json.dumps(request)
    assert PLANTED_CREDENTIAL not in json.dumps(request)


def test_session_that_times_out_leaves_no_container(lab, monkeypatch):
    lab.serve("hang")
    monkeypatch.setattr(sampling_container, "SESSION_SECONDS", 5)

    with pytest.raises(CannotStart, match="timed out"):
        lab.sample()

    assert lab.requests()  # it was waiting for the model, not failing to start
    left = docker("ps", "--all", "--quiet", "--filter", f"name={lab.session_container}")
    assert left == ""  # check 8


def test_session_leaves_no_prompt_or_reply_in_the_login_volume(lab):
    """The part of check 12 that needs no sign-in."""
    lab.serve("reply")

    lab.sample("Write one function. MARKED-PROMPT")

    search = "grep -rlE 'MARKED-PROMPT|x = 1' . || true"
    assert lab.in_login_volume("sh", "-c", f"cd {lab.cli.login_dir} && {search}") == ""
