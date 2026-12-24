"""Run an agent CLI in a container of its own. It is never started on the host.

Every agent runs under the rules written here. The container gets an empty working directory and the login
volume the person filled by signing in once; neither the repository nor any record is mounted. The tool never
sees the credential.
"""

import hashlib
import json
import shlex
import subprocess
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from pathlib import Path

from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.runners.runner import CannotStart

BASE_IMAGE = "node:22-slim"
SESSION_SECONDS = 300
OUTPUT_LIMIT = 8 * 1024 * 1024  # bytes
# The caveat of an agent built and checked only against the fake model server.
UNTRIED = "not yet tried with a real account"


@dataclass(frozen=True)
class AgentCli:
    """What the container needs to know about one agent CLI."""

    name: str  # as written in spec-ledger.yaml
    label: str  # as shown to the person
    package: str  # on npm
    version: str
    login_dir: str  # holds the login inside the container
    login_dir_variable: str  # the environment variable that tells the CLI about it
    sign_in: tuple[str, ...]
    session: tuple[str, ...]  # one session, with the prompt on stdin
    tools_claim: str  # what a search may say about tools, going by what this CLI reports
    read: Callable[[str], Sample]  # raises CannotStart for output that cannot show whether a tool was used
    needs_model: bool = False  # the person must name a model
    image_setup: str = ""  # more Dockerfile lines, run as root
    session_login: str = (
        ""  # where a session mounts the login volume, with `:ro` for read-only, if not `login_dir`
    )
    caveat: str = ""  # shown wherever the agent is offered; empty once the agent has been tried

    @property
    def login_volume(self) -> str:
        return f"spec-ledger-{self.name}-login"

    @property
    def dockerfile(self) -> str:
        return f"""\
FROM {BASE_IMAGE}
RUN npm install -g {self.package}@{self.version}
{self.image_setup}RUN mkdir -p {self.login_dir} /work && chown node:node {self.login_dir} /work
USER node
ENV {self.login_dir_variable}={self.login_dir}
WORKDIR /work
"""

    @property
    def image(self) -> str:
        return f"spec-ledger-sampling:{hashlib.sha256(self.dockerfile.encode()).hexdigest()[:12]}"

    @property
    def session_login_mount(self) -> str:
        """The `--volume` value of a session."""
        return f"{self.login_volume}:{self.session_login or self.login_dir}"

    @property
    def sign_in_command(self) -> str:
        """For the person to run in their own terminal, once the image is built."""
        volume = f"{self.login_volume}:{self.login_dir}"
        return f"docker run --rm -it --volume {volume} {self.image} {shlex.join(self.sign_in)}"


def log_reader(read: Callable[[list[dict]], Sample]) -> Callable[[str], Sample]:
    """Lets a CLI's reader of session events take the log as text, one JSON event on each line. Raises
    CannotStart for a log that is not in the form the reader expects."""

    @wraps(read)
    def read_log(output: str) -> Sample:
        try:
            return read([json.loads(line) for line in output.splitlines() if line.strip()])
        except (ValueError, LookupError, TypeError, AttributeError, StopIteration) as error:
            raise CannotStart(f"the session log cannot be read: {type(error).__name__}") from error

    return read_log


def script_lines(path: str, script: str) -> str:
    """The Dockerfile line that writes a script to `path` in the image. For `AgentCli.image_setup`."""
    lines = " ".join(shlex.quote(line) for line in script.splitlines())
    return f"RUN printf '%s\\n' {lines} > {path} && chmod +x {path}\n"


def login_folder(path: str) -> str:
    """The Dockerfile line that creates the folder a session mounts the login volume on. A session that runs
    before the sign-in creates the volume from it, owner included. For `AgentCli.image_setup`."""
    return f"RUN mkdir {path} && chown node:node {path}\n"


def build_image(cli: AgentCli) -> str:
    """Needs the network, to fetch the base image and the pinned CLI. Raises CannotStart."""
    with tempfile.TemporaryDirectory() as context:
        (Path(context) / "Dockerfile").write_text(cli.dockerfile, encoding="utf-8")
        _docker(["docker", "build", "--quiet", "--tag", cli.image, context])
    return cli.image


def run_session(cli: AgentCli, image: str, model: str, prompt: str, output_limit: int = OUTPUT_LIMIT) -> str:
    """What the CLI printed in one session. An empty model leaves the choice to the CLI. Raises CannotStart
    when the session fails or wrote more than `output_limit` bytes. The limit is on what is read as a reply:
    the whole output is held in memory first."""
    name = f"spec-ledger-sampling-{uuid.uuid4().hex}"
    command = [
        "docker", "run", "--rm", "-i", "--name", name,
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--volume", cli.session_login_mount,
        image, *cli.session,
    ]  # fmt: skip
    if model:
        # One word, so that a model name starting with a dash cannot be read as another flag.
        command.append(f"--model={model}")
    try:
        output = _docker(command, input=prompt.encode(), timeout=SESSION_SECONDS)
    except CannotStart as error:
        _remove_container(name)
        if isinstance(error.__cause__, (OSError, subprocess.TimeoutExpired)):
            raise  # a session that ran out of time, or never ran, says nothing of the login
        raise CannotStart(
            f"{error}\nIf you have not signed in, do it once with: {cli.sign_in_command}"
        ) from error
    except BaseException:
        _remove_container(name)
        raise
    if len(output) > output_limit:
        raise CannotStart("the session wrote too much to be checked")
    return output.decode(errors="replace")


def _remove_container(name: str) -> None:
    """Stopping the client leaves the container running, with its network and login."""
    subprocess.run(["docker", "rm", "--force", name], check=False, capture_output=True)


def _docker(command: list[str], **options) -> bytes:
    try:
        finished = subprocess.run(command, check=False, capture_output=True, **options)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CannotStart(f"the sampling container failed: {error}") from error
    if finished.returncode != 0:
        detail = (finished.stderr or finished.stdout).decode(errors="replace").strip().splitlines()
        reason = detail[-1] if detail else f"exit status {finished.returncode}"
        raise CannotStart(f"the sampling container failed: {reason}")
    return finished.stdout
