"""Run repository code in a container with no network, on a read-only copy of the source roots."""

import hashlib
import json
import shutil
import subprocess
import tempfile
import threading
import tomllib
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from spec_ledger.config import Config
from spec_ledger.runners.runner import CannotStart, RunnerOutput, Seeds

BASE_IMAGE = "python:3.12-slim"
RUN_DIR = "/run/spec-ledger"
CONTAINER_SCRIPT = Path(__file__).with_name("container_runner.py")
STARTED = '{"started": true}'  # the container script's first line
OUTPUT_LIMIT = 8 * 1024 * 1024  # bytes of replies kept in memory
PROXY_VARIABLES = ("http_proxy", "https_proxy", "ftp_proxy", "no_proxy", "all_proxy")
MODULE_SUFFIXES = (".py", ".pyc", ".so", ".pyd")
PYPI = "https://pypi.org/simple"
DEPENDENCY_FILES = ("pyproject.toml", "requirements*.txt", "uv.lock", "poetry.lock", "Pipfile.lock")
NOT_COPIED = ("*.ledger.yaml", "*.failures.yaml", "__pycache__", ".git", ".spec-ledger", ".venv")
IMAGE_REPOSITORY = "spec-ledger-deps"  # the name `check` tags its dependency images with


class DockerRunner:
    """Takes the run copy and builds the image once, on first use.

    With `build` False the runner never builds: it only looks up the image an earlier building runner
    tagged for the same dependency files, and raises CannotStart when there is none. A report uses that, so
    a status never starts a `docker build` (D-183).
    """

    run_root = f"{RUN_DIR}/source"

    def __init__(self, project: Path, config: Config, output_limit: int = OUTPUT_LIMIT, build: bool = True):
        self.project = project.resolve()
        self.config = config
        self.output_limit = output_limit
        self.build = build
        self.source_modules: tuple[str, ...] = ()
        self._image: str | None = None
        self._image_failure: CannotStart | None = None

    def unavailable(self) -> str | None:
        """Why Docker cannot be reached, or None. Only asks the daemon: it never builds the image, so a
        status report costs one quick call."""
        try:
            found = subprocess.run(
                ["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, timeout=10
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"Docker cannot be run: {error}"
        return None if found.returncode == 0 else f"Docker cannot be run: {_last_line(found.stderr)}"

    def __enter__(self) -> "DockerRunner":
        self._workspace = tempfile.TemporaryDirectory(prefix="spec-ledger-")
        try:
            self._prepare(Path(self._workspace.name))
        except (OSError, shutil.Error) as error:
            self._workspace.cleanup()
            raise CannotStart(f"the run copy could not be made: {error}") from error
        except CannotStart:
            self._workspace.cleanup()
            raise
        return self

    def _prepare(self, workspace: Path) -> None:
        self._script = workspace / "runner.py"
        shutil.copyfile(CONTAINER_SCRIPT, self._script)
        self._script.chmod(0o644)
        self._copy = workspace / "source"
        self._copy.mkdir()
        modules = set()
        for number, source_root in enumerate(self.config.source_roots):
            source = self.project / source_root
            self._copy_source(source, self._copy / str(number))
            # Named from the original tree: a module left out of the copy must still not load elsewhere.
            modules.update(_module_names(source))
        self.source_modules = tuple(sorted(modules))
        self._dependency_hash = _hash_dependencies(self.project)
        roots = [[name, _hash_tree(self._copy / str(n))] for n, name in enumerate(self.config.source_roots)]
        content = json.dumps([roots, self._dependency_hash])
        self.code_hash = hashlib.sha256(content.encode()).hexdigest()
        # The container's user is not ours, so the copy must be readable by anyone.
        for path in (self._copy, *self._copy.rglob("*")):
            path.chmod(0o755 if path.is_dir() else 0o644)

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

    def environment_hash(self) -> str:
        """The image identifier, which also fixes its Python and installed distributions, and the limits.

        A pass under one set of limits says nothing about another (Q-149).
        """
        image = self._built_image()
        try:
            found = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", image], capture_output=True)
        except OSError as error:
            raise CannotStart(f"Docker cannot be run: {error}") from error
        if found.returncode != 0:
            raise CannotStart(f"the image cannot be inspected: {_last_line(found.stderr)}")
        content = json.dumps([found.stdout.decode().strip(), asdict(self.config.limits)])
        return hashlib.sha256(content.encode()).hexdigest()

    def run(self, requests: list[str], seeds: Seeds) -> RunnerOutput:
        """Run the requests in a new container. Raises CannotStart when Docker cannot be run,
        the image cannot be built, the container does not start, or a lone reply says the function
        was not found; in that last case the module has already been imported."""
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
            "--memory", f"{limits.memory_mb}m", "--memory-swap", f"{limits.memory_mb}m",
            "--pids-limit", "64", "--log-driver", "none",
            "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--workdir", "/tmp",
            "--env", f"PYTHONHASHSEED={seeds.hash}", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--env", "TZ=UTC", "--env", "LC_ALL=C.UTF-8",
            *_blank_proxies(),
            "--volume", f"{self._copy}:{self.run_root}:ro",
            "--volume", f"{self._script}:{RUN_DIR}/runner.py:ro",
            image, "python", f"{RUN_DIR}/runner.py", json.dumps(settings),
        ]  # fmt: skip
        stdin = "".join(f"{request}\n" for request in requests).encode()
        try:
            finished = _run_capped(command, stdin, limits.process_seconds, self.output_limit)
        except OSError as error:
            raise CannotStart(f"Docker cannot be run: {error}") from error
        if finished.stopped:
            subprocess.run(["docker", "rm", "--force", name], capture_output=True)

        lines = tuple(finished.stdout.decode(errors="replace").splitlines())
        started = lines[:1] == (STARTED,)
        replies = lines[1:] if started else lines
        if finished.stopped:
            return RunnerOutput((), finished.stopped)
        if not started and finished.status != 0:
            raise CannotStart(f"the container did not start: {_last_line(finished.stderr)}")
        if not started:
            return RunnerOutput(replies, "the runner did not report that it started")
        if finished.status != 0:
            return RunnerOutput(replies, f"the process exited with status {finished.status}")
        if len(replies) == 1:
            _raise_if_cannot_start(replies[0])
        return RunnerOutput(replies, None)

    def _built_image(self) -> str:
        """The base image with the project's dependencies, never the project itself."""
        if self._image_failure is not None:
            raise self._image_failure
        if self._image is None:
            try:
                self._image = self._build_image() if self.build else self._find_image()
            except CannotStart as error:
                self._image_failure = error
                raise
        return self._image

    def _build_image(self) -> str:
        requirements = dependency_lines(self.project)
        # Dependencies are read from the project itself, so they must still be what was hashed.
        if _hash_dependencies(self.project) != self._dependency_hash:
            raise CannotStart("a dependency file changed during the run")
        if not requirements:
            return BASE_IMAGE

        context = Path(self._workspace.name) / "image"
        context.mkdir()
        (context / "requirements.txt").write_text("\n".join(requirements) + "\n", encoding="utf-8")
        (context / "Dockerfile").write_text(
            # The label makes any change to a dependency file install again instead of reusing a layer.
            f"FROM {BASE_IMAGE}\nLABEL spec-ledger.dependencies={self._dependency_hash}\n"
            "COPY requirements.txt /deps.txt\nRUN pip install -r /deps.txt\n",
            encoding="utf-8",
        )
        command = ["docker", "build", "--quiet", "--tag", self._image_tag(), str(context)]
        try:
            build = subprocess.run(command, capture_output=True)
        except OSError as error:
            raise CannotStart(f"Docker cannot be run: {error}") from error
        if build.returncode != 0:
            raise CannotStart(f"the image did not build: {_last_line(build.stderr)}")
        return build.stdout.decode().strip()

    def _find_image(self) -> str:
        """The image a building runner tagged for these dependency files; never builds or pulls one."""
        if not dependency_lines(self.project):
            return BASE_IMAGE
        tag = self._image_tag()
        try:
            found = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", tag], capture_output=True)
        except OSError as error:
            raise CannotStart(f"Docker cannot be run: {error}") from error
        if found.returncode != 0:
            raise CannotStart("no check image is built for the current dependency files; run check")
        return tag

    def _image_tag(self) -> str:
        """Names the image by the base image and the dependency files it was built from."""
        digest = hashlib.sha256(json.dumps([BASE_IMAGE, self._dependency_hash]).encode()).hexdigest()
        return f"{IMAGE_REPOSITORY}:{digest}"


def _hash_dependencies(project: Path) -> str:
    files = {path for pattern in DEPENDENCY_FILES for path in project.glob(pattern) if path.is_file()}
    return _hash_files(project, files)


def _hash_tree(directory: Path) -> str:
    """Of every file's path and contents."""
    return _hash_files(directory, {path for path in directory.rglob("*") if path.is_file()})


def _hash_files(base: Path, files: set[Path]) -> str:
    entries = [
        [path.relative_to(base).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()] for path in sorted(files)
    ]
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def _module_names(source: Path) -> set[str]:
    names = set()
    for path in source.iterdir():
        if path.name in NOT_COPIED:
            continue
        if path.is_dir() or path.suffix in MODULE_SUFFIXES:
            names.add(path.name.partition(".")[0])
    return names


def dependency_lines(project: Path) -> list[str]:
    """Requirement lines to install: from `uv.lock` when there is one (Q-144), else as declared."""
    if (project / "uv.lock").is_file():
        return _installable(_locked_lines(project))
    lines = []
    for path in sorted(project.glob("requirements*.txt")):
        lines.extend(_read_dependency_file(path).splitlines())
    pyproject = project / "pyproject.toml"
    if pyproject.is_file():
        try:
            declared = tomllib.loads(_read_dependency_file(pyproject))
        except tomllib.TOMLDecodeError as error:
            raise CannotStart(f"pyproject.toml cannot be read: {error}") from error
        lines.extend(declared.get("project", {}).get("dependencies", []))
    return _installable(lines)


def _locked_lines(project: Path) -> list[str]:
    """The runtime versions the lock pins, exported by uv without touching the network."""
    _refuse_other_sources(project)
    # --locked refuses a lock that no longer matches pyproject.toml.
    command = ["uv", "export", "--locked", "--offline", "--no-dev", "--no-emit-project", "--no-hashes"]
    try:
        export = subprocess.run([*command, "--project", str(project)], capture_output=True)
    except OSError as error:
        raise CannotStart(f"uv.lock needs uv, which cannot be run: {error}") from error
    if export.returncode != 0:
        raise CannotStart(f"uv.lock cannot be exported: {_last_line(export.stderr)}")
    return export.stdout.decode().splitlines()


def _refuse_other_sources(project: Path) -> None:
    """The export names no index, so pip would fetch a same-named package from PyPI instead."""
    try:
        lock = tomllib.loads(_read_dependency_file(project / "uv.lock"))
    except tomllib.TOMLDecodeError as error:
        raise CannotStart(f"uv.lock cannot be read: {error}") from error
    for package in lock.get("package", []):
        source = package.get("source", {})
        if source.get("registry", PYPI) != PYPI or "git" in source or "url" in source:
            raise CannotStart(f"uv.lock: only packages from PyPI are supported, not {package.get('name')}")


def _installable(lines: list[str]) -> list[str]:
    wanted = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
    for line in wanted:
        # The build sees only these lines, so an include or a local path could not be followed.
        if line.lstrip().startswith(("-", ".", "/")):
            raise CannotStart(f"requirement line is not supported: {line.strip()}")
    return wanted


def _read_dependency_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise CannotStart(f"{path.name} cannot be read: {error}") from error


def _blank_proxies() -> list[str]:
    """Docker can pass the user's proxy settings, credentials included, into a container."""
    arguments = []
    for name in PROXY_VARIABLES:
        arguments += ["--env", f"{name}=", "--env", f"{name.upper()}="]
    return arguments


@dataclass(frozen=True)
class _Finished:
    status: int
    stdout: bytes
    stderr: bytes
    stopped: str | None  # why the process was killed


def _run_capped(command: list[str], stdin: bytes, seconds: int, limit: int) -> _Finished:
    """Run with a time limit, keeping no more than `limit` bytes of either stream."""
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    kept = {"stdout": bytearray(), "stderr": bytearray()}
    stopped: list[str] = []

    def stop(reason: str) -> None:
        stopped.append(reason)
        process.kill()

    def drain(name: str) -> None:
        stream = getattr(process, name)
        while chunk := stream.read(65536):
            if len(kept[name]) + len(chunk) > limit:
                stop("the process wrote too much output")
                break
            kept[name] += chunk

    readers = [threading.Thread(target=drain, args=(name,)) for name in kept]
    for reader in readers:
        reader.start()
    timer = threading.Timer(seconds, stop, args=("the process exceeded the time limit",))
    timer.start()
    try:
        process.stdin.write(stdin)
        process.stdin.close()
    except BrokenPipeError:
        pass
    for reader in readers:
        reader.join()
    status = process.wait()
    timer.cancel()
    for stream in (process.stdout, process.stderr):
        stream.close()
    reason = stopped[0] if stopped else None
    return _Finished(status, bytes(kept["stdout"]), bytes(kept["stderr"]), reason)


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
