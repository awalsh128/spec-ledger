"""Run repository code in a container with no network, on a read-only copy of the source roots."""

import json
import shutil
import subprocess
import tempfile
import tomllib
import uuid
from pathlib import Path

from spec_ledger.config import Config
from spec_ledger.runner import CannotStart, RunnerOutput, Seeds

BASE_IMAGE = "python:3.12-slim"
RUN_DIR = "/run/spec-ledger"
CONTAINER_SCRIPT = Path(__file__).with_name("container_runner.py")
DOCKER_FAILED = 125  # docker itself could not run the container
NOT_COPIED = ("*.ledger.yaml", "*.failures.yaml", "__pycache__", ".git", ".spec-ledger", ".venv")


class DockerRunner:
    """Takes the run copy and builds the image once, on first use."""

    run_root = f"{RUN_DIR}/source"

    def __init__(self, project: Path, config: Config):
        self.project = project.resolve()
        self.config = config
        self.source_modules: tuple[str, ...] = ()
        self._image: str | None = None

    def __enter__(self) -> "DockerRunner":
        self._workspace = tempfile.TemporaryDirectory(prefix="spec-ledger-")
        self._copy = Path(self._workspace.name) / "source"
        self._copy.mkdir()
        modules = set()
        for number, source_root in enumerate(self.config.source_roots):
            target = self._copy / str(number)
            self._copy_source(self.project / source_root, target)
            for path in target.iterdir():
                if path.is_dir() or path.suffix == ".py":
                    modules.add(path.stem)
        self.source_modules = tuple(sorted(modules))
        # The container's user is not ours, so the copy must be readable by anyone.
        for path in (self._copy, *self._copy.rglob("*")):
            path.chmod(0o755 if path.is_dir() else 0o644)
        return self

    def __exit__(self, *exc_info) -> None:
        self._workspace.cleanup()

    def _copy_source(self, source: Path, target: Path) -> None:
        if not source.is_dir():
            raise CannotStart(f"source root not found: {source}")
        records = shutil.ignore_patterns(*NOT_COPIED)

        def ignore(directory: str, names: list[str]) -> set[str]:
            skipped = set(records(directory, names))
            for name in names:
                path = Path(directory) / name
                # A link could carry a ledger, or a host file, into the container.
                if path.is_symlink():
                    skipped.add(name)
            return skipped

        shutil.copytree(source, target, ignore=ignore)

    def run(self, requests: list[str], seeds: Seeds) -> RunnerOutput:
        image = self._built_image()
        name = f"spec-ledger-{uuid.uuid4().hex}"
        limits = self.config.limits
        roots = [f"{self.run_root}/{number}" for number in range(len(self.config.source_roots))]
        settings = {
            "roots": roots,
            "source_modules": self.source_modules,
            "case_seconds": limits.case_seconds,
            "random_seed": seeds.random,
        }
        command = [
            "docker", "run", "--rm", "-i", "--name", name, "--pull", "never",
            "--network", "none", "--read-only", "--tmpfs", "/tmp",
            "--memory", f"{limits.memory_mb}m", "--pids-limit", "64",
            "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--workdir", "/tmp",
            "--env", f"PYTHONHASHSEED={seeds.hash}", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--env", "TZ=UTC", "--env", "LC_ALL=C.UTF-8",
            "--volume", f"{self._copy}:{self.run_root}:ro",
            "--volume", f"{CONTAINER_SCRIPT}:{RUN_DIR}/runner.py:ro",
            image, "python", f"{RUN_DIR}/runner.py", json.dumps(settings),
        ]  # fmt: skip
        stdin = "".join(f"{request}\n" for request in requests)
        try:
            process = subprocess.run(
                command, input=stdin.encode(), capture_output=True, timeout=limits.process_seconds
            )
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "--force", name], capture_output=True)
            return RunnerOutput((), "the process exceeded the time limit")
        except OSError as error:
            raise CannotStart(f"Docker cannot be run: {error}") from error

        if process.returncode == DOCKER_FAILED:
            raise CannotStart(f"the container did not start: {_last_line(process.stderr)}")
        lines = tuple(process.stdout.decode(errors="replace").splitlines())
        if process.returncode != 0:
            return RunnerOutput(lines, f"the process exited with status {process.returncode}")
        if len(lines) == 1:
            _raise_if_cannot_start(lines[0])
        return RunnerOutput(lines, None)

    def _built_image(self) -> str:
        """The base image with the project's dependencies, never the project itself."""
        if self._image is not None:
            return self._image
        requirements = _requirements(self.project)
        if not requirements:
            self._image = BASE_IMAGE
            return self._image

        context = Path(self._workspace.name) / "image"
        context.mkdir()
        (context / "requirements.txt").write_text("\n".join(requirements) + "\n", encoding="utf-8")
        (context / "Dockerfile").write_text(
            f"FROM {BASE_IMAGE}\nCOPY requirements.txt /deps.txt\nRUN pip install -r /deps.txt\n",
            encoding="utf-8",
        )
        try:
            build = subprocess.run(["docker", "build", "--quiet", str(context)], capture_output=True)
        except OSError as error:
            raise CannotStart(f"Docker cannot be run: {error}") from error
        if build.returncode != 0:
            raise CannotStart(f"the image did not build: {_last_line(build.stderr)}")
        self._image = build.stdout.decode().strip()
        return self._image


def _requirements(project: Path) -> list[str]:
    """Lines to install: `requirements*.txt` and the dependencies in `pyproject.toml`."""
    lines = []
    for path in sorted(project.glob("requirements*.txt")):
        lines.extend(path.read_text(encoding="utf-8").splitlines())
    pyproject = project / "pyproject.toml"
    if pyproject.is_file():
        declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        lines.extend(declared.get("project", {}).get("dependencies", []))
    return [line for line in lines if line.strip() and not line.lstrip().startswith("#")]


def _raise_if_cannot_start(line: str) -> None:
    try:
        reply = json.loads(line)
    except json.JSONDecodeError:
        return
    if isinstance(reply, dict) and "cannot_start" in reply:
        raise CannotStart(str(reply["cannot_start"]))


def _last_line(output: bytes) -> str:
    lines = output.decode(errors="replace").strip().splitlines()
    return lines[-1] if lines else "no message"
