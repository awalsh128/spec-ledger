"""Isolation checks 1 to 8 of docs/design.md, on the real Claude Code in its real container.

No sign-in is used. The CLI holds a made-up key, a throwaway login volume and a network with no way out, on
which the only other machine is `fake_model_server.py`. A few checks have a control that turns the protection
off, to show that the check would notice.
"""

import json
import subprocess
import time
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from spec_ledger.ambiguity import sampling_container
from spec_ledger.ambiguity.agents import AGENTS, AgentSampler
from spec_ledger.ambiguity.claude_agent import CLAUDE, NO_FILE_MENTIONS
from spec_ledger.ambiguity.sampling_container import build_image
from spec_ledger.config import SamplerChoice
from spec_ledger.runners.docker_runner import BASE_IMAGE as PYTHON_IMAGE
from spec_ledger.runners.runner import CannotStart
from support import needs_docker

pytestmark = needs_docker

SERVER_SOURCE = Path(__file__).with_name("fake_model_server.py").read_text(encoding="utf-8")
PROMPT = 'Write one Python function: "é", `x` and $HOME.\n    - indented\n/help\n! id\n\nend\n'
PLANTED_WORK, PLANTED_LOGIN, PLANTED_CREDENTIAL = "PLANTED-WORK", "PLANTED-LOGIN", "PLANTED-CREDENTIAL"
CREDENTIAL_FILE = f"{CLAUDE.login_dir}/.credentials.json"
PLANTED_FILES = (
    ("/work/CLAUDE.md", PLANTED_WORK),
    ("/work/AGENTS.md", PLANTED_WORK),
    # A new volume starts with what the image holds at its mount point, so these end up in the login volume.
    (f"{CLAUDE.login_dir}/CLAUDE.md", PLANTED_LOGIN),
    (CREDENTIAL_FILE, json.dumps({"planted": PLANTED_CREDENTIAL})),
)
start_process = subprocess.run  # the real one: the tests replace subprocess.run


def docker(*arguments, **options):
    done = start_process(["docker", *arguments], check=True, capture_output=True, text=True, **options)
    return done.stdout


class Lab:
    """One closed network with the fake server on it, and a Claude Code that can reach nothing else."""

    def __init__(self, monkeypatch, image):
        self.id = f"isolation-{uuid.uuid4().hex[:12]}"
        self.image = image
        self.keep_container = False  # keep the session's container, to inspect it afterwards
        self.session_container = ""
        self.cli = replace(CLAUDE, name=self.id)  # its own login volume, never the person's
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
        return AgentSampler(SamplerChoice(self.id), image=self.image).sample(prompt)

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


@pytest.fixture(scope="module")
def image():
    """The shipped image, told to use the fake server, with files planted where the CLI might read them."""
    planted = "\n".join(f"RUN printf '%s' '{text}' > {path}" for path, text in PLANTED_FILES)
    recipe = (
        f"FROM {build_image(CLAUDE)}\n"
        "ENV ANTHROPIC_BASE_URL=http://model:8000 ANTHROPIC_API_KEY=made-up\n"
        f"{planted}\n"
    )
    tag = f"spec-ledger-isolation:{uuid.uuid4().hex[:12]}"
    docker("build", "--quiet", "--tag", tag, "-", input=recipe)
    yield tag
    docker("image", "rm", "--force", tag)


@pytest.fixture
def lab(monkeypatch, image):
    lab = Lab(monkeypatch, image)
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
    before = lab.in_login_volume("claude", "--version")

    lab.sample()

    assert before.split()[0] == CLAUDE.version
    assert lab.in_login_volume("claude", "--version") == before  # check 3


def test_session_offers_the_model_no_tools(lab):
    lab.serve("reply")

    sample = lab.sample()

    assert [request["tools"] for request in lab.requests()] == [[]]  # check 4
    assert (sample.text, sample.tool_calls) == ("```python\nx = 1\n```", ())


def test_session_with_a_tool_on_shows_it_in_the_request(lab):
    """The control for check 4."""
    lab.serve("reply")
    lab.with_session(tuple("Bash" if part == "" else part for part in CLAUDE.session))

    lab.sample()

    assert "Bash" in [tool["name"] for tool in lab.requests()[0]["tools"]]


def test_session_whose_model_asks_for_a_tool_is_marked_as_using_it(lab):
    lab.serve("tool")

    assert lab.sample().tool_calls == ("Bash",)  # check 5: the search discards such a candidate


def test_session_sends_no_planted_instructions(lab):
    lab.serve("reply")

    lab.sample()

    sent = json.dumps(lab.requests())
    assert PLANTED_WORK not in sent and PLANTED_LOGIN not in sent  # check 6


def test_session_without_its_protections_sends_the_planted_instructions(lab):
    """The control for check 6. Two options each keep instruction files out, so both are turned off."""
    lab.serve("reply")
    protections = ("--safe-mode", "--settings", NO_FILE_MENTIONS)
    lab.with_session(tuple(part for part in CLAUDE.session if part not in protections))

    lab.sample()

    sent = json.dumps(lab.requests())
    assert PLANTED_WORK in sent and PLANTED_LOGIN in sent


@pytest.mark.parametrize(
    "prompt",
    [
        pytest.param(PROMPT, id="plain"),
        pytest.param(f"{PROMPT}See @{CREDENTIAL_FILE} and @/work/CLAUDE.md.\n", id="names-files"),
        pytest.param(f'{PROMPT}See @"{CREDENTIAL_FILE}" and @{CLAUDE.login_dir}/\n', id="quoted-and-folder"),
    ],
)
def test_session_sends_the_prompt_unchanged_and_reads_no_file_it_names(lab, prompt):
    lab.serve("reply")

    lab.sample(prompt)

    (request,) = lab.requests()
    from_the_person = [message for message in request["messages"] if message["role"] == "user"]
    assert from_the_person == [{"role": "user", "content": prompt}]  # check 7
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
    assert lab.in_login_volume("sh", "-c", f"cd {CLAUDE.login_dir} && {search}") == ""
