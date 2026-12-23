"""`doctor`: check that this machine can run spec-ledger, and print the exact command that fixes each failure.

It reads the machine and runs no project code. Everything that leaves the process (commands, the network) goes
through a `Probe`, so tests replace it.
"""

import socket
import subprocess
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal, Protocol

from spec_ledger.ambiguity.agents import agent_named
from spec_ledger.config import CONFIG_NAME, ConfigError, load_config
from spec_ledger.detect import kits_used
from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.runners.cpp_glue import refused_build_file, refused_build_files
from spec_ledger.runners.docker_runner import BASE_IMAGE
from spec_ledger.runners.go_glue import GO_MODULE_FILE

MINIMUM_PYTHON = (3, 12)
REGISTRY_HOST = "registry-1.docker.io"
COMMAND_TIMEOUT = 10  # seconds
CONNECT_TIMEOUT = 5  # seconds

Status = Literal["ok", "failed", "skipped"]


@dataclass(frozen=True)
class CommandResult:
    """What a finished command said."""

    returncode: int
    stderr: str


class Probe(Protocol):
    """The machine, as `doctor` sees it."""

    def run(self, command: list[str]) -> CommandResult | None:
        """Run the command, or return None when it cannot be started or times out."""
        ...

    def can_reach(self, host: str, port: int) -> bool:
        """Whether a TCP connection to the host opens."""
        ...


class MachineProbe:
    """The real machine."""

    def run(self, command: list[str]) -> CommandResult | None:
        try:
            found = subprocess.run(command, capture_output=True, text=True, timeout=COMMAND_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return CommandResult(found.returncode, found.stderr)

    def can_reach(self, host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=CONNECT_TIMEOUT):
                return True
        except OSError:
            return False


@dataclass(frozen=True)
class Check:
    """One result. `fix` is the command or step that resolves a failure, empty otherwise. A blocking failure
    means the tool cannot do its work until it is fixed."""

    name: str
    status: Status
    blocking: bool
    detail: str
    fix: str = ""


def run_doctor(
    project: Path, probe: Probe, python_version: tuple[int, int] = sys.version_info[:2]
) -> list[Check]:
    """Every check, in the order a person should fix them. A check that depends on an earlier failure is
    skipped.
    """
    docker = _docker(probe)
    image = _image(probe) if docker.status == "ok" else _skipped("image", "Docker is not reachable")
    network = _network(probe) if image.status == "failed" else _network_not_needed(image)
    kit_images = [_kit_image(name, probe, docker) for name in kits_used(project) if name != "python"]
    return [
        _python(python_version),
        _git(project, probe),
        docker,
        image,
        network,
        *kit_images,
        *_build_system(project),
        *_go_mod(project),
        *_sampling_agent(project, probe, docker),
    ]


def has_blocking_failure(checks: list[Check]) -> bool:
    return any(check.blocking and check.status == "failed" for check in checks)


def checks_as_json(checks: list[Check]) -> dict:
    return {"ok": not has_blocking_failure(checks), "checks": [asdict(check) for check in checks]}


def _build_system(project: Path) -> list[Check]:
    """A C++ project whose build file the kit cannot use is reported here, before a container is started.
    Listed only for such a project.
    """
    try:
        config = load_config(project)
    except (ConfigError, OSError):
        return []
    found = refused_build_files(project, list(config.source_roots))
    if not found or not _has_cpp_source(project, config.source_roots):
        return []
    return [
        Check(
            "build system",
            "failed",
            False,
            f"{refused_build_file(found[0])}, so the C++ bindings cannot start",
        )
    ]


def _go_mod(project: Path) -> list[Check]:
    """Go code is built as a module. Listed only for a project with Go code and no go.mod at its top."""
    if "go" not in kits_used(project) or (project / GO_MODULE_FILE).is_file():
        return []
    return [
        Check(
            GO_MODULE_FILE,
            "failed",
            False,
            "no go.mod at the top of the project, so the Go bindings cannot start",
            "go mod init <module path>",
        )
    ]


def _sampling_agent(project: Path, probe: Probe, docker: Check) -> list[Check]:
    """Whether the configured search agent has its image and a login volume. Listed only for a project that
    names one, and never blocking, because the search is optional. Whether the login still works is not
    checked: that takes a session.
    """
    try:
        choice = load_config(project).sampler
    except (ConfigError, OSError):
        return []
    if choice is None:
        return []
    try:
        cli = agent_named(choice.agent)
    except ConfigError as error:
        return [Check("search agent", "failed", False, str(error), f"edit sampler in {CONFIG_NAME}")]
    fix = f"spec-ledger sign-in --agent {cli.name}"
    image = _exists(f"{cli.label} image", "image", cli.image, fix, probe, docker)
    if cli.caveat:
        image = replace(image, detail=f"{image.detail}; this agent is {cli.caveat}")
    return [
        image,
        _exists(f"{cli.label} login volume", "volume", cli.login_volume, fix, probe, docker),
    ]


def _exists(
    name: str, kind: Literal["image", "volume"], what: str, fix: str, probe: Probe, docker: Check
) -> Check:
    if docker.status != "ok":
        return _skipped(name, "Docker is not reachable")
    found = probe.run(["docker", kind, "inspect", what])
    if found is not None and found.returncode == 0:
        return Check(name, "ok", False, f"{what} exists")
    return Check(name, "failed", False, f"{what} does not exist", fix)


def _has_cpp_source(project: Path, source_roots: tuple[str, ...]) -> bool:
    """Whether a C++ source file exists under the source roots, stopping at the first one found."""
    return any(
        path.suffix in (".cpp", ".cc")
        for root in source_roots
        for path in (project / root).rglob("*")
        if path.is_file()
    )


def _python(version: tuple[int, int]) -> Check:
    found = f"{version[0]}.{version[1]}"
    if version >= MINIMUM_PYTHON:
        return Check("python", "ok", True, f"Python {found}")
    wanted = ".".join(map(str, MINIMUM_PYTHON))
    return Check(
        "python",
        "failed",
        True,
        f"Python {found} is older than {wanted}",
        f"uv run --python {wanted} spec-ledger doctor",
    )


def _git(project: Path, probe: Probe) -> Check:
    found = probe.run(["git", "-C", str(project), "rev-parse", "--is-inside-work-tree"])
    if found is None:
        return Check("git", "failed", False, "git did not run", "install git (https://git-scm.com/downloads)")
    if found.returncode == 0:
        return Check("git", "ok", False, "inside a git repository")
    return Check(
        "git",
        "failed",
        False,
        "not a git repository, so there is nothing to commit the ledger to",
        f"git -C {project} init",
    )


def _docker(probe: Probe) -> Check:
    found = probe.run(["docker", "version", "--format", "{{.Server.Version}}"])
    if found is not None and found.returncode == 0:
        return Check("docker", "ok", True, "Docker is reachable")
    if found is None:
        return Check(
            "docker",
            "failed",
            True,
            "docker did not run (not installed, or too slow to answer)",
            "install Docker (https://docs.docker.com/get-docker/) or wait for it to start, "
            "then run: docker version",
        )
    reason = (
        found.stderr.strip().splitlines()[-1] if found.stderr.strip() else "the Docker daemon did not answer"
    )
    return Check(
        "docker",
        "failed",
        True,
        reason,
        "start Docker (Docker Desktop, or on Linux: sudo systemctl start docker), then run: docker version",
    )


def _image(probe: Probe) -> Check:
    found = probe.run(["docker", "image", "inspect", "--format", "{{.Id}}", BASE_IMAGE])
    if found is not None and found.returncode == 0:
        return Check("image", "ok", False, f"{BASE_IMAGE} is present")
    # Blocking: a project with no dependency files runs on this image with `--pull never`, so nothing else
    # fetches it.
    return Check("image", "failed", True, f"{BASE_IMAGE} is not present", f"docker pull {BASE_IMAGE}")


def _kit_image(name: str, probe: Probe, docker: Check) -> Check:
    """Whether a kit's pinned image is present. The kit runs with `--pull never`: a missing image blocks."""
    kit = load_kit(kit_directory(name))
    label = f"{kit.label} image"
    if docker.status != "ok":
        return _skipped(label, "Docker is not reachable")
    image = kit.image or BASE_IMAGE  # as the kit's runner starts it
    found = probe.run(["docker", "image", "inspect", "--format", "{{.Id}}", image])
    if found is not None and found.returncode == 0:
        return Check(label, "ok", False, f"{image} is present")
    return Check(label, "failed", True, f"{image} is not present", f"docker pull {image}")


def _network(probe: Probe) -> Check:
    """Only asked when the image is missing. Advisory: a proxy or registry mirror can make a direct connection
    fail where `docker pull` works, so the image check, not this one, blocks."""
    if probe.can_reach(REGISTRY_HOST, 443):
        return Check("network", "ok", False, f"{REGISTRY_HOST} is reachable")
    return Check(
        "network",
        "failed",
        False,
        f"{REGISTRY_HOST} is not directly reachable (a proxy or mirror may still work)",
        f"if `docker pull {BASE_IMAGE}` fails, check your connection or proxy",
    )


def _network_not_needed(image: Check) -> Check:
    return _skipped(
        "network", "not needed: the image is present" if image.status == "ok" else "Docker is not reachable"
    )


def _skipped(name: str, reason: str) -> Check:
    return Check(name, "skipped", False, reason)


def format_checks(checks: list[Check]) -> str:
    """The text a person reads: one line per check, a fix line under each failure."""
    marks = {"ok": "ok     ", "failed": "FAILED ", "skipped": "skipped"}
    lines = []
    for check in checks:
        lines.append(f"{marks[check.status]} {check.name}: {check.detail}")
        if check.fix:
            lines.append(f"        fix: {check.fix}")
    return "\n".join(lines)
