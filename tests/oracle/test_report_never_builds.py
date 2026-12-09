"""D-183 (D3 of the IDE plan), proposed for the oracle: a report never builds the check image.

A report that judges stored evidence must know the image the evidence was checked in. Until now it built
that image when this machine had none, so `report` (and an editor asking for statuses) could start a
`docker build`. Now `check` builds; `report` only looks up the image `check` built for the current
dependency files. When there is none, a clause with stored evidence reads "cannot confirm it is current",
says to run check, and no image is built, pulled or run.

What these tests pin, through the public surface only (`report_project`, `main`, `DockerRunner`):
  - `report` with no runner given, as on a person's machine, runs no `docker build`, `pull` or `run`.
  - After the image is built the way `check` builds it, `report` finds it and confirms evidence checked
    in it as current.
  - A dependency file changed since then is not judged with the old image.
  - With no image for the current dependency files, the line says "cannot confirm it is current" and
    "run check", nothing is listed in `errors`, and the exit code is 0, as for any evidence not current.

Docker is faked at the process boundary (`subprocess.run`), as `docker` would answer. The fake knows only
these commands: `version`, `build` (with `-t`/`--tag`), `tag`, `image inspect`/`inspect` and
`images -q`/`image ls -q`. A runner that needs another command needs this fake changed, which is an
oracle change.
"""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from projects import Project, right, wrong

from spec_ledger.cli import main
from spec_ledger.config import load_config
from spec_ledger.judging.report import report_project
from spec_ledger.runners.docker_runner import BASE_IMAGE, DockerRunner

REQUIREMENTS = "attrs==24.2.0\n"
CHANGED_REQUIREMENTS = "attrs==24.3.0\n"
BASE_IMAGE_ID = "sha256:" + "b" * 64
NOT_CURRENT = "cannot confirm it is current"
RUN_CHECK = "run check"
# Commands that would build, fetch or start an image: none may come from a report.
HEAVY = {"build", "buildx", "pull", "run", "create", "start", "load", "import"}


class FakeDocker:
    """Answers `docker` commands as a daemon would, keeping the images it holds by name and by id."""

    def __init__(self, base_image_present=True):
        self.images = {BASE_IMAGE: BASE_IMAGE_ID} if base_image_present else {}
        self.commands = []
        self._real_run = subprocess.run

    def run(self, command, *args, **kwargs):
        if not command or Path(str(command[0])).name != "docker":
            return self._real_run(command, *args, **kwargs)
        command = [str(part) for part in command]
        self.commands.append(command)
        verb, rest = command[1], command[2:]
        if verb == "image" and rest and rest[0] in ("inspect", "ls"):
            verb, rest = rest[0] if rest[0] == "inspect" else "images", rest[1:]
        answer = {
            "version": lambda: self._ok("27.0.0\n"),
            "build": lambda: self._build(rest),
            "tag": lambda: self._tag(rest),
            "inspect": lambda: self._inspect(rest),
            "images": lambda: self._images(rest),
        }.get(verb)
        if answer is None:
            raise AssertionError(f"the fake Docker does not know this command: {command}")
        return answer()

    def heavy_commands(self):
        return [command for command in self.commands if command[1] in HEAVY]

    def _build(self, rest):
        tags, context = [], None
        index = 0
        while index < len(rest):
            part = rest[index]
            if part in ("-t", "--tag"):
                tags.append(rest[index + 1])
                index += 2
                continue
            if part.startswith("--tag="):
                tags.append(part.partition("=")[2])
            elif not part.startswith("-"):
                context = Path(part)
            index += 1
        contents = b"".join(path.read_bytes() for path in sorted(context.rglob("*")) if path.is_file())
        image_id = "sha256:" + hashlib.sha256(contents).hexdigest()
        self.images[image_id] = image_id
        self.images.update({tag: image_id for tag in tags})
        return self._ok(f"{image_id}\n")

    def _tag(self, rest):
        source, target = [part for part in rest if not part.startswith("-")]
        if source not in self.images:
            return self._fail(f"Error response from daemon: No such image: {source}")
        self.images[target] = self.images[source]
        return self._ok("")

    def _inspect(self, rest):
        names, wants_id = [], False
        index = 0
        while index < len(rest):
            part = rest[index]
            if part in ("-f", "--format", "--type"):
                wants_id |= part != "--type" and ".Id" in rest[index + 1]
                index += 2
                continue
            if part.startswith("--format="):
                wants_id |= ".Id" in part
            elif not part.startswith("-"):
                names.append(part)
            index += 1
        missing = [name for name in names if name not in self.images]
        if missing:
            return self._fail(f"Error: No such image: {missing[0]}")
        ids = [self.images[name] for name in names]
        if wants_id:
            return self._ok("".join(f"{image_id}\n" for image_id in ids))
        return self._ok(json.dumps([{"Id": image_id} for image_id in ids]))

    def _images(self, rest):
        names = [part for part in rest if not part.startswith("-")]
        found = {self.images[name] for name in names if name in self.images}
        return self._ok("".join(f"{image_id}\n" for image_id in sorted(found)))

    @staticmethod
    def _ok(stdout):
        return subprocess.CompletedProcess([], 0, stdout.encode(), b"")

    @staticmethod
    def _fail(stderr):
        return subprocess.CompletedProcess([], 1, b"", stderr.encode())


@pytest.fixture
def docker(monkeypatch):
    fake = FakeDocker()
    monkeypatch.setattr(subprocess, "run", fake.run)
    return fake


def project_with(root, requirements):
    project = Project(root)
    if requirements is not None:
        (project.root / "requirements.txt").write_text(requirements, encoding="utf-8")
    return project


def check_with_the_image_built(project):
    """Builds the image as `check` does, and stores passing evidence checked in it."""
    with DockerRunner(project.root, load_config(project.root)) as built:
        environment = built.environment_hash()
        code = built.code_hash
    project.check(right(code=code, environment=environment))


@pytest.mark.parametrize("requirements", [REQUIREMENTS, None], ids=["dependencies", "no-dependencies"])
def test_report_no_image_for_stored_evidence_builds_nothing(tmp_path, docker, requirements):
    project = project_with(tmp_path / "project", requirements)
    project.check(right())

    report_project(project.root)

    assert docker.heavy_commands() == []


def test_report_no_image_for_stored_evidence_says_not_current_and_run_check(tmp_path, docker):
    project = project_with(tmp_path / "project", REQUIREMENTS)
    project.check(right())

    report = report_project(project.root)

    (status,) = report.clauses
    assert status.headline == "unchecked"
    assert NOT_CURRENT in status.line
    assert RUN_CHECK in status.line
    assert report.errors == ()
    assert report.exit_code == 0


@pytest.mark.parametrize("requirements", [REQUIREMENTS, None], ids=["dependencies", "no-dependencies"])
def test_report_image_built_by_check_confirms_evidence_current_without_building(tmp_path, docker, requirements):
    project = project_with(tmp_path / "project", requirements)
    check_with_the_image_built(project)
    built_before_report = len(docker.heavy_commands())

    report = report_project(project.root)

    (status,) = report.clauses
    assert status.headline == "example_verified"
    assert len(docker.heavy_commands()) == built_before_report


def test_report_dependency_file_changed_since_the_image_was_built_says_run_check(tmp_path, docker):
    project = project_with(tmp_path / "project", REQUIREMENTS)
    check_with_the_image_built(project)
    (project.root / "requirements.txt").write_text(CHANGED_REQUIREMENTS, encoding="utf-8")
    built_before_report = len(docker.heavy_commands())

    report = report_project(project.root)

    (status,) = report.clauses
    assert status.headline == "unchecked"
    assert NOT_CURRENT in status.line
    assert RUN_CHECK in status.line
    assert len(docker.heavy_commands()) == built_before_report


def test_report_recorded_failure_and_no_image_still_fails_and_exits_non_zero(tmp_path, docker):
    # D-184: "cannot confirm it is current" never hides a failure (D-14, D-19).
    project = project_with(tmp_path / "project", REQUIREMENTS)
    project.check(wrong())

    report = report_project(project.root)

    (status,) = report.clauses
    assert status.headline == "failing"
    assert report.exit_code != 0
    assert docker.heavy_commands() == []


def test_report_base_image_not_on_this_machine_builds_or_pulls_nothing(tmp_path, monkeypatch):
    docker = FakeDocker(base_image_present=False)
    monkeypatch.setattr(subprocess, "run", docker.run)
    project = project_with(tmp_path / "project", None)
    project.check(right())

    report = report_project(project.root)

    (status,) = report.clauses
    assert NOT_CURRENT in status.line
    assert docker.heavy_commands() == []


def test_main_report_command_builds_nothing(tmp_path, docker, capsys):
    project = project_with(tmp_path / "project", REQUIREMENTS)
    project.check(right())

    main(["report", str(project.root)])

    assert docker.heavy_commands() == []
