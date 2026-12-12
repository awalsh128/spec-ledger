"""The `docker run` commands that run a language kit's adapter and its compile step. Every kit gets the same
isolation: no network, a read-only root, capped memory and processes, no capabilities, and the source copy and
kit mounted read-only."""

from pathlib import Path

from spec_ledger.config import Limits
from spec_ledger.kits import Kit

RUN_DIR = "/run/spec-ledger"
PROXY_VARIABLES = ("http_proxy", "https_proxy", "ftp_proxy", "no_proxy", "all_proxy")
# The compile step's user, working directory and memory. A build tool needs more memory than a check: 768 MB
# ran out on the Gradle fixture, 1 GB did not.
COMPILE_USER = "65534:65534"
COMPILE_DIR = "/work"
COMPILE_MEMORY_MB = 2048


def kit_run_command(
    kit: Kit,
    *,
    image: str,
    source: Path,
    name: str,
    limits: Limits | None = None,
    environment: dict[str, str] | None = None,
    output: Path | None = None,
) -> list[str]:
    """The command that starts one container for `kit` on the run copy `source`. The kit's run command ends
    the list; the caller appends any arguments the adapter takes. `environment` adds variables to the
    container, on top of the proxy variables, which are always blanked. `output` is the compile step's output,
    mounted read-only where the kit's run command looks for it."""
    limits = limits or Limits()
    command = [
        "docker", "run", "--rm", "-i", "--name", name, "--pull", "never",
        "--network", "none", "--read-only", "--tmpfs", "/tmp",
        "--memory", f"{limits.memory_mb}m", "--memory-swap", f"{limits.memory_mb}m",
        "--pids-limit", "64", "--log-driver", "none",
        "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--workdir", "/tmp",
    ]  # fmt: skip
    for variable, value in (environment or {}).items():
        command += ["--env", f"{variable}={value}"]
    command += _blank_proxies()
    command += [
        "--volume", f"{source}:{RUN_DIR}/source:ro",
        "--volume", f"{kit.directory}:{RUN_DIR}/kit:ro",
    ]  # fmt: skip
    if output is not None:
        command += ["--volume", f"{output}:{RUN_DIR}/out:ro"]
    return [*command, image, *kit.run.split()]


def kit_compile_command(
    kit: Kit,
    *,
    image: str,
    tree: Path,
    output: Path,
    name: str,
    environment: dict[str, str] | None = None,
    glue: Path | None = None,
) -> list[str]:
    """The command that runs a kit's compile step: no network, a read-only root, and a writable working
    directory and cache of its own, both removed with the container. `tree` holds the source roots at their
    project paths; `output` receives what the step writes to /run/spec-ledger/out. `glue`, when given, is the
    directory of files the core wrote for the bindings, mounted read-only at /run/spec-ledger/glue."""
    command = [
        "docker", "run", "--rm", "-i", "--name", name, "--pull", "never",
        "--network", "none", "--read-only", "--tmpfs", "/tmp",
        "--tmpfs", f"{COMPILE_DIR}:exec,uid=65534,gid=65534,mode=0755",
        "--memory", f"{COMPILE_MEMORY_MB}m", "--memory-swap", f"{COMPILE_MEMORY_MB}m",
        "--pids-limit", "256", "--log-driver", "none",
        "--user", COMPILE_USER, "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--workdir", COMPILE_DIR,
    ]  # fmt: skip
    if kit.compile_cache is not None:
        command += ["--volume", kit.compile_cache]  # an anonymous copy of the image's cache, removed with it
    for variable, value in {**kit.environment, **(environment or {})}.items():
        command += ["--env", f"{variable}={value}"]
    command += _blank_proxies()
    command += [
        "--volume", f"{tree}:{RUN_DIR}/sources:ro",
        "--volume", f"{kit.directory}:{RUN_DIR}/kit:ro",
        "--volume", f"{output}:{RUN_DIR}/out",
    ]  # fmt: skip
    if glue is not None:
        command += ["--volume", f"{glue}:{RUN_DIR}/glue:ro"]
    command += [image, *(kit.compile or "").split()]
    return command


def _blank_proxies() -> list[str]:
    """Docker can pass the user's proxy settings, credentials included, into a container."""
    arguments = []
    for name in PROXY_VARIABLES:
        arguments += ["--env", f"{name}=", "--env", f"{name.upper()}="]
    return arguments
