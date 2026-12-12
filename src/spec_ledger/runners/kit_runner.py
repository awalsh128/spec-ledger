"""The `docker run` command that runs a language kit's adapter. Every kit gets the same isolation: no
network, a read-only root, capped memory and processes, no capabilities, and the source copy and kit mounted
read-only."""

from pathlib import Path

from spec_ledger.config import Limits
from spec_ledger.kits import Kit

RUN_DIR = "/run/spec-ledger"
PROXY_VARIABLES = ("http_proxy", "https_proxy", "ftp_proxy", "no_proxy", "all_proxy")


def kit_run_command(
    kit: Kit,
    *,
    image: str,
    source: Path,
    name: str,
    limits: Limits | None = None,
    environment: dict[str, str] | None = None,
) -> list[str]:
    """The command that starts one container for `kit` on the run copy `source`. The kit's run command ends
    the list; the caller appends any arguments the adapter takes. `environment` adds variables to the
    container, on top of the proxy variables, which are always blanked."""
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
        image, *kit.run.split(),
    ]  # fmt: skip
    return command


def _blank_proxies() -> list[str]:
    """Docker can pass the user's proxy settings, credentials included, into a container."""
    arguments = []
    for name in PROXY_VARIABLES:
        arguments += ["--env", f"{name}=", "--env", f"{name.upper()}="]
    return arguments
