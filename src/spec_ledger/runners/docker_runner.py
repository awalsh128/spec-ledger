"""Run repository code in a container with no network, on a read-only copy of the source roots."""

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import tomllib
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from fnmatch import fnmatch
from functools import cached_property
from pathlib import Path

from spec_ledger.config import NOT_SPECS, Config
from spec_ledger.kits import Kit, load_kit, python_kit_directory
from spec_ledger.runners.cpp_glue import cmake_target
from spec_ledger.runners.glue import Glue, generate
from spec_ledger.runners.kit_runner import RUN_DIR, kit_compile_command, kit_run_command
from spec_ledger.runners.runner import CannotStart, RunnerOutput, Seeds

BASE_IMAGE = "python:3.12-slim"
STARTED = '{"started": true}'  # the container script's first line
DOCKER_REFUSED = 125  # what `docker run` exits with when Docker itself cannot start the container
REFUSAL_LINE = "docker: "  # how Docker's own line about that starts
OUTPUT_LIMIT = 8 * 1024 * 1024  # bytes of replies kept in memory
# A compile is not a run of project code: a cold Gradle build on a slow machine takes far longer than a case.
COMPILE_SECONDS = 600
# A kit build fetches its dependencies over the network, which fails now and then. One wait per retry: a
# failure that outlasts back-to-back tries can clear within a minute.
BUILD_RETRY_SECONDS = (15, 45)
KIT_BUILD_ATTEMPTS = len(BUILD_RETRY_SECONDS) + 1
RETRY_RECIPE = "Dockerfile.retry"
RETRY_LABEL = "spec-ledger.retry"  # on an image a retry built, the hash of what it was built from
# How much of Gradle's error a reason keeps. The cause of a refused download is about twelve lines in.
GRADLE_ERROR_LINES = 15
GRADLE_ERROR_CHARACTERS = 1500
MODULE_SUFFIXES = (".py", ".pyc", ".so", ".pyd")
PYPI = "https://pypi.org/simple"
DEPENDENCY_FILES = ("pyproject.toml", "requirements*.txt", "uv.lock", "poetry.lock", "Pipfile.lock")
NOT_COPIED = ("*.ledger.yaml", "*.failures.yaml", "__pycache__", ".git", ".spec-ledger", ".venv")
BUILD_STEP = re.compile(r"^#\d+ \d+(?:\.\d+)?(?: |$)", re.MULTILINE)  # BuildKit's step and time
BLOCK_END = re.compile(r"\* |(#\d+ )?ERROR: |-{6}")  # Gradle's next heading, or Docker's summary
TERMINAL_COLOR = re.compile(r"\x1b\[[0-9;]*m")  # Docker's legacy builder colors what a step prints
# The line a kit's script prints to say why its step failed, which BuildKit may prefix with its step and time.
KIT_MESSAGE = re.compile(r"(?:#\d+ \d+(?:\.\d+)? )?spec-ledger: (.+)")
KIT_IMAGE_DIR = "/opt/spec-ledger/kit"  # where the image build finds the files of a kit with `tools`
ANY_FOLDER = "**/"  # starts a dependency file pattern that applies in every folder of the project
BUILD_TREE_MARKER = "CMakeCache.txt"  # in a folder a build tool generated, whose files are not the project's
IMAGE_REPOSITORY = "spec-ledger-deps"  # the name `check` tags its dependency images with

log = logging.getLogger(__name__)


class DockerRunner:
    """Takes the run copy and builds the image once, on first use.

    With `build` False the runner never builds: it only looks up the image an earlier building runner
    tagged for the same dependency files, and raises CannotStart when there is none. A report uses that, so
    a status never starts a `docker build` (D-183).
    """

    run_root = f"{RUN_DIR}/source"

    def __init__(
        self,
        project: Path,
        config: Config,
        output_limit: int = OUTPUT_LIMIT,
        build: bool = True,
        kit: Kit | None = None,
        compiled: dict[tuple, "_Compiled"] | None = None,
        bindings: tuple = (),
        failed_builds: dict[str, CannotStart] | None = None,
    ):
        self.project = project.resolve()
        self.config = config
        self.output_limit = output_limit
        self.build = build
        self.kit = kit if kit is not None else load_kit(python_kit_directory())
        self._kit = self.kit  # the kit as run: its files copied into the workspace by __enter__
        # Compile outputs by key, shared by the runners of one check so that each project compiles once.
        self._compiled = compiled if compiled is not None else {}
        # Builds that failed: of images, by tag, and of the project's code, by the kit's label. The label also
        # holds Docker's refusal to start any container that runs checks. Shared so that a report knows what
        # its check just tried and does not repeat it.
        self._failed_builds = failed_builds if failed_builds is not None else {}
        # No container that runs checks has got past Docker so far. This runner's own starts are all of its
        # language's, because a command opens one runner for each kit.
        self._every_start_refused = True
        # Of the compiled output the last run used; empty when the kit has no build step or no run has built.
        self.build_hash = ""
        # The ledger's bindings for this kit, which a kit's glue is written from before it compiles.
        self.bindings = tuple(bindings)
        self.source_modules: tuple[str, ...] = ()
        self._image: str | None = None
        self._image_failure: CannotStart | None = None
        self._environment: str | CannotStart | None = None

    @property
    def base_image(self) -> str:
        """The image both containers start from: the kit's pinned image, or the Python base."""
        return self.kit.image or BASE_IMAGE

    def unavailable(self) -> str | None:
        """Why Docker cannot be reached, or None. Only asks the daemon: it never builds the image, so a
        status report costs one quick call.
        """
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
        # The kit is copied, not mounted: a link inside it would point outside the mount.
        kit_copy = workspace / "kit"
        shutil.copytree(self.kit.directory, kit_copy)
        self._kit = replace(self.kit, directory=kit_copy)
        _let_anyone_read(kit_copy)
        self._copy = workspace / "source"
        self._copy.mkdir()
        modules = set()
        suffixes = (*self.kit.extensions, *MODULE_SUFFIXES)
        for number, source_root in enumerate(self.config.source_roots):
            source = self.project / source_root
            self._copy_source(source, self._copy / str(number))
            # Named from the original tree: a module left out of the copy must still not load elsewhere.
            modules.update(_module_names(source, suffixes))
        self.source_modules = tuple(sorted(modules))
        self._dependency_hash = _hash_dependencies(self.project, self._dependency_patterns())
        roots = [[name, _hash_tree(self._copy / str(n))] for n, name in enumerate(self.config.source_roots)]
        # The target decides which of the project's code runs, so choosing another makes the evidence stale.
        chosen = [self.config.cmake_target] if cmake_target(self.kit, self.project, self.config) else []
        content = json.dumps([roots, self._dependency_hash, *chosen])
        self.code_hash = hashlib.sha256(content.encode()).hexdigest()
        _let_anyone_read(self._copy)
        self._build_files = workspace / "build-files"
        self._build_files.mkdir()
        if self.kit.build_file and self._uses_dependency_files():
            shutil.copy2(self.project / self.kit.build_file, self._build_files)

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
        """The image identifier, which also fixes its language tools and installed packages, and the limits.

        A pass under one set of limits says nothing about another (Q-149). Docker is asked once, because one
        runner uses one image throughout. A failure is remembered too.
        """
        if self._environment is None:
            try:
                self._environment = self._read_environment()
            except CannotStart as error:
                self._environment = error
        if isinstance(self._environment, CannotStart):
            raise self._environment
        return self._environment

    def _read_environment(self) -> str:
        found = _inspect_image(self._built_image())
        if found.returncode != 0:
            raise CannotStart(f"the image cannot be inspected: {_last_line(found.stderr)}")
        content = json.dumps([found.stdout.decode().strip(), self.config.limits.to_dict()])
        return hashlib.sha256(content.encode()).hexdigest()

    def run(self, requests: list[str], seeds: Seeds) -> RunnerOutput:
        """Run the requests in a new container. Raises CannotStart when Docker cannot be run,
        the image cannot be built, the container does not start, or a reply says the function
        was not found; in that last case the module has already been imported.
        """
        image = self._built_image()
        output = self._compiled_code(image) if self.kit.compile else None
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
            *kit_run_command(
                self._kit,
                image=image,
                source=self._copy,
                name=name,
                limits=limits,
                environment={
                    "PYTHONHASHSEED": str(seeds.hash),
                    "PYTHONDONTWRITEBYTECODE": "1",
                    "TZ": "UTC",
                    "LC_ALL": "C.UTF-8",
                },
                output=output,
            ),
            json.dumps(settings),
        ]
        stdin = "".join(f"{request}\n" for request in requests).encode()
        with _docker_must_run():
            finished = _run_capped(command, stdin, limits.process_seconds, self.output_limit)
        if finished.stopped:
            subprocess.run(["docker", "rm", "--force", name], capture_output=True)

        lines = tuple(finished.stdout.decode(errors="replace").splitlines())
        started = lines[:1] == (STARTED,)
        replies = lines[1:] if started else lines
        refusal = None if started or finished.stopped else _refusal(finished)
        if not refusal:
            self._note_not_refused()
        if finished.stopped:
            return RunnerOutput((), finished.stopped)
        if not started and finished.status != 0:
            error = CannotStart(f"the container did not start: {refusal or _last_line(finished.stderr)}")
            if refusal and self._every_start_refused:
                self._failed_builds[self.kit.label] = error
            raise error
        if not started:
            return RunnerOutput(replies, "the runner did not report that it started")
        if finished.status != 0:
            return RunnerOutput(replies, f"the process exited with status {finished.status}")
        for reply in replies:
            _raise_if_cannot_start(reply)
        return RunnerOutput(replies, None)

    def _note_not_refused(self) -> None:
        """Docker can start this language's containers, so a refusal, before or after, is its clause's alone.
        The code was built for this run, so the only failure the label can hold is an earlier refusal."""
        self._every_start_refused = False
        self._failed_builds.pop(self.kit.label, None)

    def _compiled_code(self, image: str) -> Path:
        """The directory with the project's compiled code. A failure is noted for the report that follows."""
        try:
            output, self.build_hash = self._compiled_output(image)
        except CannotStart as error:
            self._failed_builds[self.kit.label] = error
            raise
        return output

    def _compiled_output(self, image: str) -> tuple[Path, str]:
        """The directory the kit's compile step wrote for this project, with its hash, compiling first if no
        runner has. A compile that failed is not tried again: every clause of the check shares its reason."""
        key = (image, self.code_hash, self.kit.compile, self._glue)
        if key not in self._compiled:
            try:
                output = self._compile(image, self._glue)
                self._compiled[key] = _Compiled(output, _hash_tree(output))
            except CannotStart as error:
                self._compiled[key] = _Compiled(failure=error)
        compiled = self._compiled[key]
        if compiled.failure is not None:
            raise compiled.failure
        assert compiled.output is not None  # a compile without a failure wrote its output
        return compiled.output, compiled.hash

    @cached_property
    def _tree(self) -> Path:
        """What a compile reads: the source roots at their project paths, and the kit's build file. Made from
        the copy that was hashed, because the project may have changed since."""
        tree = Path(self._workspace.name) / "tree"
        shutil.copytree(self._build_files, tree)
        for number, source_root in enumerate(self.config.source_roots):
            # One root may sit inside another (`.`, `src`).
            shutil.copytree(self._copy / str(number), tree / source_root, dirs_exist_ok=True)
        _let_anyone_read(tree)
        return tree

    @cached_property
    def _glue(self) -> Glue | None:
        """The glue for this runner's bindings, which parses the code they call."""
        return generate(self.kit, self._tree, list(self.config.source_roots), self.bindings)

    def _compile(self, image: str, glue: Glue | None) -> Path:
        """Compiles the source roots in a container with no network. Its output stays in this runner's
        workspace until the runner closes, so every runner sharing the output closes after it is used."""
        work = Path(self._workspace.name)
        output = work / f"out-{uuid.uuid4().hex}"
        output.mkdir()
        output.chmod(0o777)  # the compile container's user writes here
        glue_dir = None
        if glue is not None:
            glue_dir = work / f"glue-{uuid.uuid4().hex}"
            glue_dir.mkdir()
            (glue_dir / glue.file_name).write_text(glue.source, encoding="utf-8")
            (glue_dir / "roots.txt").write_text(glue.roots, encoding="utf-8")
            _let_anyone_read(glue_dir)
        name = f"spec-ledger-compile-{uuid.uuid4().hex}"
        command = kit_compile_command(
            self._kit,
            image=image,
            tree=self._tree,
            output=output,
            name=name,
            environment={"SPEC_LEDGER_CMAKE_TARGET": cmake_target(self.kit, self._tree, self.config)},
            glue=glue_dir,
        )
        with _docker_must_run():
            finished = _run_capped(command, b"", COMPILE_SECONDS, self.output_limit)
        if finished.stopped:
            subprocess.run(["docker", "rm", "--force", name], capture_output=True)
            raise CannotStart(f"the code did not compile: {finished.stopped}")
        if finished.status != 0:
            raise CannotStart(f"the code did not compile: {_compile_failure(finished)}")
        return output

    def _dependency_patterns(self) -> tuple[str, ...]:
        if not self._uses_dependency_files():
            return ()
        return self.kit.dependency_files or DEPENDENCY_FILES

    def _uses_dependency_files(self) -> bool:
        """False for a kit that needs a build file in the project's top folder, when there is none."""
        return not self.kit.build_file or (self.project / self.kit.build_file).is_file()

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
        # Dependencies are read from the project itself, so they must still be what was hashed.
        if _hash_dependencies(self.project, self._dependency_patterns()) != self._dependency_hash:
            raise CannotStart("a dependency file changed during the run")
        if self.kit.dependency_files:
            return self._build_kit_image()
        requirements = dependency_lines(self.project)
        if not requirements:
            return self.base_image

        context = Path(self._workspace.name) / "image"
        context.mkdir()
        (context / "requirements.txt").write_text("\n".join(requirements) + "\n", encoding="utf-8")
        (context / "Dockerfile").write_text(
            # The label makes any change to a dependency file install again instead of reusing a layer.
            f"FROM {self.base_image}\nLABEL spec-ledger.dependencies={self._dependency_hash}\n"
            "COPY requirements.txt /deps.txt\nRUN pip install -r /deps.txt\n",
            encoding="utf-8",
        )
        return self._docker_build(context)

    def _build_kit_image(self) -> str:
        """The kit's image with its `build` run under /run/spec-ledger, where the code's imports look up."""
        files = _dependency_paths(self.project, self._dependency_patterns())
        if not files:
            return self.base_image
        context = Path(self._workspace.name) / "image"
        context.mkdir()
        for path in files:
            # Kept at their project paths: a wrapper's jar sits in a subfolder the build reads from.
            target = context / "project" / path.relative_to(self.project)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        environment = "".join(f'ENV {name}="{value}"\n' for name, value in self.kit.environment.items())
        tools = ""
        if self.kit.tools:
            shutil.copytree(self._kit.directory, context / "kit")
            # Before the label, so projects and later builds of this one share the installed tools.
            tools = f"COPY kit {KIT_IMAGE_DIR}/\nRUN {self.kit.tools}\n"
        setup = (
            f"FROM {self.base_image}\n{tools}LABEL spec-ledger.dependencies={self._dependency_hash}\n"
            f"{environment}WORKDIR {RUN_DIR}\nCOPY project {RUN_DIR}/\n"
        )
        build = f"RUN {self.kit.build}\n"
        (context / "Dockerfile").write_text(setup + build, encoding="utf-8")
        if self.kit.retry_files:
            retry_hash = self._write_retry_recipe(context, setup, build)
            if self._is_built_by_retry(retry_hash):
                return self._image_tag()
        return self._docker_build(context, attempts=KIT_BUILD_ATTEMPTS)

    def _write_retry_recipe(self, context: Path, setup: str, build: str) -> str:
        """Writes the recipe a retry builds from, which adds the kit's `retry_files` before its `build`.
        Returns the hash of the recipe and those files, which the image it builds is labelled with."""
        retry_files = context / "retry"
        retry_files.mkdir()
        copies = ""
        for name, target in self.kit.retry_files.items():
            shutil.copy2(self._kit.directory / name, retry_files / name)
            copies += f"COPY retry/{name} {target}\n"
        recipe = setup + copies + build
        retry_hash = hashlib.sha256((recipe + _hash_tree(retry_files)).encode()).hexdigest()
        (context / RETRY_RECIPE).write_text(f"{recipe}LABEL {RETRY_LABEL}={retry_hash}\n", encoding="utf-8")
        return retry_hash

    def _is_built_by_retry(self, retry_hash: str) -> bool:
        """Whether the image is there already, built by a retry from the same files. It is kept: building it
        again from the first recipe would give another image, and with it make the stored evidence stale."""
        found = _inspect_image(self._image_tag(), f'{{{{index .Config.Labels "{RETRY_LABEL}"}}}}')
        return found.returncode == 0 and found.stdout.decode().strip() == retry_hash

    def _docker_build(self, context: Path, attempts: int = 1) -> str:
        """Builds the image under its tag, trying again up to `attempts` times, each retry after its wait in
        BUILD_RETRY_SECONDS and from the retry recipe when the context has one, and returns that tag. The
        last failure is the one reported, with the first error the build printed. With a retry recipe it is
        the first failure, because a retry can fail on a source the project never named. Output is not
        quieted, because --quiet would hide the step output that holds it."""
        tag = self._image_tag()
        if tag in self._failed_builds:
            raise self._failed_builds[tag]
        command = ["docker", "build", "--tag", tag, str(context)]
        retry_recipe = context / RETRY_RECIPE
        retries_differ = retry_recipe.is_file()
        reasons: list[str] = []
        for attempt in range(attempts):
            if attempt:
                time.sleep(BUILD_RETRY_SECONDS[attempt - 1])
                if retries_differ:
                    command = ["docker", "build", "--tag", tag, "--file", str(retry_recipe), str(context)]
            with _docker_must_run():
                build = subprocess.run(command, capture_output=True)
            if build.returncode == 0:
                if attempt and retries_differ:
                    log.warning("The %s image was built on a retry: %s", self.kit.label, self.kit.retry_note)
                return tag
            reasons.append(_build_failure(build.stdout + build.stderr))
        reason = reasons[-1]
        if retries_differ:
            reason = f"{reasons[0]} (every retry failed too)"
            if reasons[-1] != reasons[0]:
                log.warning(
                    "The last retry of the %s image build failed too: %s", self.kit.label, reasons[-1]
                )
        self._failed_builds[tag] = CannotStart(f"the image did not build: {reason}")
        raise self._failed_builds[tag]

    def _find_image(self) -> str:
        """The image a building runner tagged for these dependency files; never builds or pulls one."""
        if not self._has_dependencies():
            return self.base_image
        tag = self._image_tag()
        if _inspect_image(tag).returncode != 0:
            raise CannotStart("no check image is built for the current dependency files; run check")
        return tag

    def _has_dependencies(self) -> bool:
        if self.kit.dependency_files:
            return bool(_dependency_paths(self.project, self._dependency_patterns()))
        return bool(dependency_lines(self.project))

    def _image_tag(self) -> str:
        """Names the image by the base image and the dependency files it was built from, and by the kit's
        files when they are part of it."""
        parts = [self.base_image, self._dependency_hash]
        if self.kit.tools:
            parts.append(_hash_tree(self._kit.directory))
        digest = hashlib.sha256(json.dumps(parts).encode()).hexdigest()
        return f"{IMAGE_REPOSITORY}:{digest}"


@contextmanager
def _docker_must_run() -> Iterator[None]:
    """Turns a docker command that cannot be started into a check that cannot start."""
    try:
        yield
    except OSError as error:
        raise CannotStart(f"Docker cannot be run: {error}") from error


def _inspect_image(image: str, detail: str = "{{.Id}}") -> subprocess.CompletedProcess[bytes]:
    """Asks for one detail of the image, which is the output: its identifier, unless `detail` is another
    template. The command fails when there is no such image."""
    with _docker_must_run():
        return subprocess.run(["docker", "image", "inspect", "--format", detail, image], capture_output=True)


def _let_anyone_read(directory: Path) -> None:
    """The container's user is not ours, so what it reads must be readable by anyone."""
    for path in (directory, *directory.rglob("*")):
        path.chmod(0o755 if path.is_dir() else 0o644)


def _compile_failure(finished: "_Finished") -> str:
    """The line that says why a compile failed: the kit script's own `spec-ledger:` line, or else the first
    error the build tool or compiler printed, or the last line when it printed none."""
    text = (finished.stdout + finished.stderr).decode(errors="replace")
    reason = _failure_reason(
        text, lambda line: line.startswith(("e: ", "* What went wrong")) or "error:" in line
    )
    return reason or _last_line(finished.stderr or finished.stdout)


def _build_failure(output: bytes) -> str:
    """Why a failed image build failed: the kit script's own `spec-ledger:` line, or else the first error the
    build printed, such as Gradle's 'What went wrong' or a 'Could not' message. Falls back to the last line,
    which is Docker's generic 'failed to solve' summary."""
    text = TERMINAL_COLOR.sub("", output.decode(errors="replace"))
    marks = ("What went wrong", "error:", "Could not ")
    reason = _failure_reason(text, lambda line: any(mark in line for mark in marks))
    if "What went wrong" in reason:
        return _gradle_error(text)
    return reason or _last_line(output)


def _gradle_error(text: str) -> str:
    """Gradle's first 'What went wrong' block on one line, without BuildKit's prefixes. It ends at a blank
    line, the next heading or Docker's own summary, and is clipped to a length a person can read. Gradle
    nests the cause, so it is not in the first lines."""
    lines = [line.strip() for line in BUILD_STEP.sub("", text).splitlines()]
    start = next(index for index, line in enumerate(lines) if "What went wrong" in line)
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if not line or BLOCK_END.match(line):
            break
        block.append(line)
    whole = " ".join(block)
    kept = " ".join(block[:GRADLE_ERROR_LINES])[:GRADLE_ERROR_CHARACTERS]
    return kept if kept == whole else f"{kept} …"


def _failure_reason(text: str, is_error: Callable[[str], bool]) -> str:
    """The message on a kit script's `spec-ledger:` line, or else the first error line with the line after it.
    Empty when there is neither."""
    lines = text.splitlines()
    for line in lines:
        found = KIT_MESSAGE.fullmatch(line.strip())
        if found:
            return found.group(1).strip()
    for index, line in enumerate(lines):
        if is_error(line):
            return " ".join(part.strip() for part in lines[index : index + 2] if part.strip())
    return ""


def _hash_dependencies(project: Path, patterns: tuple[str, ...] = DEPENDENCY_FILES) -> str:
    return _hash_files(project, set(_dependency_paths(project, patterns)))


def _dependency_paths(project: Path, patterns: tuple[str, ...]) -> list[Path]:
    """The dependency files in the project's top folder, and in every folder for a pattern that starts with
    `**/`, sorted by name."""
    found = set()
    anywhere = [pattern.removeprefix(ANY_FOLDER) for pattern in patterns if pattern.startswith(ANY_FOLDER)]
    if anywhere:
        found |= _files_anywhere(project, anywhere)
    for pattern in patterns:
        if not pattern.startswith(ANY_FOLDER):
            found |= {path for path in project.glob(pattern) if path.is_file()}
    return sorted(found)


def _files_anywhere(project: Path, names: list[str]) -> set[Path]:
    """The project's own files whose name matches a pattern. Below the top folder, links are left out, as they
    are from the run copy, and so are build folders. The top folder always counts: its build file decides how
    the project is built, so missing it would check another build without saying so."""
    found = set()
    for folder, subfolders, files in os.walk(project):
        in_top_folder = Path(folder) == project
        if BUILD_TREE_MARKER in files and not in_top_folder:
            subfolders.clear()
            continue
        subfolders[:] = [name for name in subfolders if name not in NOT_SPECS]
        for name in files:
            path = Path(folder) / name
            is_own = in_top_folder or not path.is_symlink()
            if is_own and any(fnmatch(name, pattern) for pattern in names):
                found.add(path)
    return found


def _hash_tree(directory: Path) -> str:
    """Of every file's path and contents."""
    return _hash_files(directory, {path for path in directory.rglob("*") if path.is_file()})


def _hash_files(base: Path, files: set[Path]) -> str:
    entries = [
        [path.relative_to(base).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()]
        for path in sorted(files)
    ]
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def _module_names(source: Path, suffixes: tuple[str, ...]) -> set[str]:
    names = set()
    for path in source.iterdir():
        if path.name in NOT_COPIED:
            continue
        if path.is_dir() or path.suffix in suffixes:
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


@dataclass(frozen=True)
class _Compiled:
    """One compile step's result, shared by the runners of a check: the output directory and its hash, or why
    the step failed (then `output` is None)."""

    output: Path | None = None
    hash: str = ""
    failure: CannotStart | None = None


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
    # Popen was asked for all three pipes, so none is None.
    assert process.stdin is not None and process.stdout is not None and process.stderr is not None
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


def _refusal(finished: _Finished) -> str | None:
    """Why Docker refused to start the container, in its own words, or None when it did not. The status alone
    does not say so: `docker run` passes on the container's own, and the project's code can exit with 125.
    The container's stderr is passed on too, so code that does that and also prints a line that starts as
    Docker's does would still read as a refusal."""
    if finished.status != DOCKER_REFUSED:
        return None
    lines = finished.stderr.decode(errors="replace").splitlines()
    return next((line.strip() for line in lines if line.startswith(REFUSAL_LINE)), None)


def _last_line(output: bytes) -> str:
    lines = output.decode(errors="replace").strip().splitlines()
    return lines[-1] if lines else "no message"
