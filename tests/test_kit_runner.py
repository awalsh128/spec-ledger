"""The kit runner's commands, and the compile step, with the process faked."""

import io
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from spec_ledger.config import load_config
from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.runners import docker_runner
from spec_ledger.runners.docker_runner import (
    BUILD_RETRY_SECONDS,
    COMPILE_SECONDS,
    GRADLE_ERROR_CHARACTERS,
    GRADLE_ERROR_LINES,
    IMAGE_REPOSITORY,
    KIT_BUILD_ATTEMPTS,
    RETRY_LABEL,
    STARTED,
    DockerRunner,
)
from spec_ledger.runners.kit_runner import COMPILE_MEMORY_MB, kit_compile_command, kit_run_command
from spec_ledger.runners.runner import CannotStart, Seeds
from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import ValueType


def java_kit():
    return load_kit(kit_directory("java"))


def adjacent(command, *words):
    """Whether the words appear in the command one after another."""
    return any(command[i : i + len(words)] == list(words) for i in range(len(command)))


def test_run_command_mounts_the_compile_output_read_only_when_there_is_one():
    command = kit_run_command(java_kit(), image="img", source=Path("/s"), name="n", output=Path("/o"))

    assert "/o:/run/spec-ledger/out:ro" in command


def test_run_command_without_output_mounts_no_output():
    command = kit_run_command(java_kit(), image="img", source=Path("/s"), name="n")

    assert not any(word.endswith(":/run/spec-ledger/out:ro") for word in command)


def test_compile_command_runs_the_kit_compile_offline_as_the_unprivileged_user():
    command = kit_compile_command(java_kit(), image="img", tree=Path("/t"), output=Path("/o"), name="c")

    assert adjacent(command, "--network", "none")
    assert adjacent(command, "--user", "65534:65534")
    assert "--read-only" in command
    assert adjacent(command, "--memory", f"{COMPILE_MEMORY_MB}m")
    assert command[-3:] == ["img", "sh", "/run/spec-ledger/kit/compile.sh"]


def test_compile_command_writes_the_output_and_keeps_the_tree_read_only():
    command = kit_compile_command(java_kit(), image="img", tree=Path("/t"), output=Path("/o"), name="c")

    assert "/o:/run/spec-ledger/out" in command
    assert "/t:/run/spec-ledger/sources:ro" in command


def test_compile_command_gets_the_kit_cache_as_a_volume_and_its_environment():
    command = kit_compile_command(java_kit(), image="img", tree=Path("/t"), output=Path("/o"), name="c")

    assert "/opt/spec-ledger/gradle-home" in command
    assert adjacent(command, "--env", "GRADLE_USER_HOME=/opt/spec-ledger/gradle-home")


def test_compile_command_blanks_the_proxy_settings():
    command = kit_compile_command(java_kit(), image="img", tree=Path("/t"), output=Path("/o"), name="c")

    assert "https_proxy=" in command


def is_compile(command):
    """Whether a docker command runs a kit's compile step."""
    return any(word.endswith("compile.sh") for word in command)


class FakeProcess:
    def __init__(self, status, stdout, stderr=b""):
        self.stdin = io.BytesIO()
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)
        self.status = status

    def kill(self):
        pass

    def wait(self):
        return self.status


@pytest.fixture
def jvm_project(tmp_path):
    (tmp_path / "src" / "main" / "java").mkdir(parents=True)
    (tmp_path / "src" / "main" / "java" / "P.java").write_text("class P {}\n", encoding="utf-8")
    (tmp_path / "spec.md").write_text("Pricing.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text(
        "specs: [spec.md]\nsource_roots: [src/main/java]\n", encoding="utf-8"
    )
    return tmp_path


def fake_docker(monkeypatch, answer):
    """Routes each docker command to `answer`, which gives the (status, stdout, stderr) of the process, and
    records the commands run."""
    commands = []

    def popen(command, **kwargs):
        commands.append(command)
        return FakeProcess(*answer(command))

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"", b""))
    monkeypatch.setattr(DockerRunner, "_built_image", lambda self: "spec-ledger-test-image")
    return commands


def test_a_failed_compile_is_a_check_that_did_not_start_with_its_first_error(jvm_project, monkeypatch):
    fake_docker(
        monkeypatch,
        lambda command: (1, b"", b"e: /run/spec-ledger/sources/P.kt:1:1 Unresolved reference: x\n"),
    )
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    with runner, pytest.raises(CannotStart) as raised:
        runner.run(["{}"], Seeds(random=1, hash=1))

    assert str(raised.value) == (
        "the code did not compile: e: /run/spec-ledger/sources/P.kt:1:1 Unresolved reference: x"
    )


def test_a_failed_compile_reports_the_kit_scripts_own_line_over_an_earlier_error(jvm_project, monkeypatch):
    compile_output = (
        b"-- Configuring incomplete, errors occurred!\nerror: an earlier line\n"
        b"spec-ledger: CMake Error at CMakeLists.txt:5 (message): the project has 2 library targets\n"
    )
    fake_docker(monkeypatch, lambda command: (1, compile_output, b""))
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    with runner, pytest.raises(CannotStart) as raised:
        runner.run(["{}"], Seeds(random=1, hash=1))

    assert str(raised.value) == (
        "the code did not compile: CMake Error at CMakeLists.txt:5 (message): "
        "the project has 2 library targets"
    )


def test_run_after_a_failed_compile_gives_the_same_reason_without_compiling_again(jvm_project, monkeypatch):
    commands = fake_docker(monkeypatch, lambda command: (1, b"", b"error: no such symbol\n"))
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    reasons = []
    with runner:
        for _ in range(2):
            with pytest.raises(CannotStart) as raised:
                runner.run(["{}"], Seeds(random=1, hash=1))
            reasons.append(str(raised.value))

    assert reasons == ["the code did not compile: error: no such symbol"] * 2
    assert len(commands) == 1


def test_two_runners_of_one_project_compile_it_once(jvm_project, monkeypatch):
    def answer(command):
        if is_compile(command):
            return (0, b"", b"")
        return (0, f"{STARTED}\n".encode() + b'{"id": "1"}\n', b"")

    commands = fake_docker(monkeypatch, answer)
    shared = {}
    config = load_config(jvm_project)
    for kit_name in ("java", "kotlin"):
        runner = DockerRunner(jvm_project, config, kit=load_kit(kit_directory(kit_name)), compiled=shared)
        with runner:
            runner.run(["{}"], Seeds(random=1, hash=1))

    compiles = [command for command in commands if is_compile(command)]
    assert len(compiles) == 1
    assert len([command for command in commands if not is_compile(command)]) == 2


def test_run_batch_whose_every_reply_is_cannot_start_does_not_start(jvm_project, monkeypatch):
    # The C++ and Go adapters answer each request of a batch; the others stop at the first.
    refusal = b'{"cannot_start": "function is overloaded"}\n'
    fake_docker(
        monkeypatch,
        lambda command: (0, b"" if is_compile(command) else f"{STARTED}\n".encode() + refusal * 2),
    )
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    with runner, pytest.raises(CannotStart, match="function is overloaded"):
        runner.run(["{}", "{}"], Seeds(random=1, hash=1))


def test_a_compile_past_its_time_limit_says_so(jvm_project, monkeypatch):
    fake_docker(monkeypatch, lambda command: (0, b"", b""))
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())
    stopped = type("Finished", (), {"stopped": "the process exceeded the time limit", "status": -9})()
    monkeypatch.setattr("spec_ledger.runners.docker_runner._run_capped", lambda *args: stopped)
    with runner, pytest.raises(CannotStart, match="did not compile: the process exceeded the time limit"):
        runner.run(["{}"], Seeds(random=1, hash=1))


def test_the_run_container_mounts_the_compile_output(jvm_project, monkeypatch):
    def answer(command):
        if is_compile(command):
            return (0, b"", b"")
        return (0, f"{STARTED}\n".encode() + b'{"id": "1"}\n', b"")

    commands = fake_docker(monkeypatch, answer)
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())
    with runner:
        runner.run(["{}"], Seeds(random=1, hash=1))

    run_command = next(command for command in commands if not is_compile(command))
    assert any(word.endswith("/run/spec-ledger/out:ro") for word in run_command)


def fake_build(monkeypatch, outcomes):
    """Fakes `docker build` and the retry waits. Each call takes the next (status, stdout, stderr).
    Returns the waits and the commands run."""
    waits, commands = [], []

    def run(command, **kwargs):
        commands.append(command)
        status, stdout, stderr = next(outcomes)
        return subprocess.CompletedProcess(command, status, stdout, stderr)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(docker_runner, "time", SimpleNamespace(sleep=waits.append))
    return waits, commands


def test_a_kit_build_that_fails_once_is_tried_again(jvm_project, monkeypatch):
    waits, _ = fake_build(monkeypatch, iter([(1, b"", b"network reset\n"), (0, b"", b"")]))
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    with runner:
        image = runner._docker_build(jvm_project, attempts=KIT_BUILD_ATTEMPTS)

    assert image.startswith(f"{IMAGE_REPOSITORY}:")
    assert waits == list(BUILD_RETRY_SECONDS[:1])


def test_a_kit_build_waits_before_each_retry_and_no_longer(jvm_project, monkeypatch):
    waits, commands = fake_build(monkeypatch, iter([(1, b"", b"network reset\n")] * KIT_BUILD_ATTEMPTS))
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    with runner, pytest.raises(CannotStart):
        runner._docker_build(jvm_project, attempts=KIT_BUILD_ATTEMPTS)

    assert len(commands) == KIT_BUILD_ATTEMPTS
    assert waits == list(BUILD_RETRY_SECONDS)


@pytest.fixture
def gradle_project(jvm_project):
    (jvm_project / "build.gradle.kts").write_text("plugins { java }\n", encoding="utf-8")
    return jvm_project


class FakeImages:
    """Fakes docker's image commands. `failures` builds fail first. An image keeps its recipe's labels."""

    def __init__(self, monkeypatch, failures):
        self.recipes = []
        self.labels = {}
        self._failures = failures
        monkeypatch.setattr(subprocess, "run", self._run)
        monkeypatch.setattr(docker_runner, "time", SimpleNamespace(sleep=lambda seconds: None))

    def _run(self, command, **kwargs):
        if command[:2] == ["docker", "build"]:
            return self._build(command)
        if RETRY_LABEL in command[4]:
            return subprocess.CompletedProcess(command, 0, self.labels.get(command[-1], "").encode(), b"")
        return subprocess.CompletedProcess(command, 0, b"sha256:1", b"")

    def _build(self, command):
        context = Path(command[-1])
        file = Path(command[command.index("--file") + 1]) if "--file" in command else context / "Dockerfile"
        recipe = file.read_text(encoding="utf-8")
        self.recipes.append(recipe)
        if len(self.recipes) <= self._failures:
            return subprocess.CompletedProcess(command, 1, b"", b"refused\n")
        _, _, label = recipe.partition(f"LABEL {RETRY_LABEL}=")
        self.labels[command[command.index("--tag") + 1]] = label.strip()
        return subprocess.CompletedProcess(command, 0, b"", b"")


def build_image(project, kit_name="java", kit=None):
    kit = kit or load_kit(kit_directory(kit_name))
    with DockerRunner(project, load_config(project), kit=kit) as runner:
        runner.environment_hash()


# The recipe Java images were built from before retries had their own. A change here rebuilds every image.
FIRST_RECIPE = """\
FROM eclipse-temurin@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d
LABEL spec-ledger.dependencies=DEPENDENCIES
ENV GRADLE_USER_HOME="/opt/spec-ledger/gradle-home"
WORKDIR /run/spec-ledger
COPY project /run/spec-ledger/
RUN if grep -qi kotlin build.gradle* settings.gradle*; then mkdir -p src/main/kotlin \
&& echo 'fun warmup() = 0' > src/main/kotlin/Warmup.kt \
&& sh ./gradlew --no-daemon --console=plain -Pkotlin.compiler.execution.strategy=in-process compileKotlin; \
fi \
&& sh ./gradlew --no-daemon --console=plain dependencies --configuration runtimeClasspath \
&& rm -rf src build .gradle && chown -R 65534:65534 /opt/spec-ledger/gradle-home
"""


def test_the_first_try_of_a_java_image_build_has_a_fixed_recipe(gradle_project, monkeypatch):
    images = FakeImages(monkeypatch, failures=0)

    build_image(gradle_project)

    (recipe,) = images.recipes
    assert re.sub(r"dependencies=[0-9a-f]{64}\n", "dependencies=DEPENDENCIES\n", recipe) == FIRST_RECIPE


@pytest.mark.parametrize("kit_name", ["java", "kotlin"])
def test_every_retry_of_a_kit_image_build_adds_the_mirror_before_the_build(
    gradle_project, monkeypatch, kit_name
):
    images = FakeImages(monkeypatch, failures=2)

    build_image(gradle_project, kit_name)

    first, *retries = images.recipes
    assert "central-mirror.gradle" not in first
    assert len(retries) == 2
    for recipe in retries:
        assert recipe.index("COPY retry/central-mirror.gradle") < recipe.index("RUN ")


def test_java_and_kotlin_retry_from_one_recipe_because_they_share_an_image_tag(gradle_project, monkeypatch):
    java = FakeImages(monkeypatch, failures=1)
    build_image(gradle_project, "java")
    kotlin = FakeImages(monkeypatch, failures=1)
    build_image(gradle_project, "kotlin")

    assert java.recipes == kotlin.recipes
    assert java.labels == kotlin.labels


def test_an_image_built_on_a_retry_is_kept_while_nothing_changes(gradle_project, monkeypatch):
    images = FakeImages(monkeypatch, failures=1)
    build_image(gradle_project)

    build_image(gradle_project)

    assert len(images.recipes) == 2


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        pytest.param("central-mirror.gradle", "def mirror", "// changed\ndef mirror", id="mirror script"),
        pytest.param("kit.toml", "rm -rf src build", "rm -rf src build out", id="recipe"),
    ],
)
def test_an_image_built_on_a_retry_is_built_again_when_a_release_changes_its_source(
    gradle_project, monkeypatch, tmp_path_factory, file, old, new
):
    images = FakeImages(monkeypatch, failures=1)
    build_image(gradle_project)
    changed_kit = tmp_path_factory.mktemp("release") / "java"
    shutil.copytree(kit_directory("java"), changed_kit)
    text = (changed_kit / file).read_text(encoding="utf-8")
    (changed_kit / file).write_text(text.replace(old, new), encoding="utf-8")

    build_image(gradle_project, kit=load_kit(changed_kit))

    assert len(images.recipes) == 3
    assert "central-mirror.gradle" not in images.recipes[2]


@pytest.mark.parametrize("kit_name", ["java", "kotlin"])
def test_the_note_on_a_retried_image_names_the_mirror_the_script_uses(kit_name):
    kit = load_kit(kit_directory(kit_name))
    script = (kit.directory / "central-mirror.gradle").read_text(encoding="utf-8")

    (mirror,) = re.findall(r"def mirror = '(.+)'", script)

    assert kit.retry_note.endswith(f" {mirror}")


def test_an_image_built_on_a_retry_says_where_its_files_came_from(gradle_project, monkeypatch, caplog):
    FakeImages(monkeypatch, failures=1)

    build_image(gradle_project)

    (message,) = caplog.messages
    assert message.startswith("The Java image was built on a retry: Maven Central's files came from https://")


def test_an_image_built_at_the_first_try_says_nothing(gradle_project, monkeypatch, caplog):
    FakeImages(monkeypatch, failures=0)

    build_image(gradle_project)

    assert caplog.messages == []


def failing_builds(monkeypatch, *errors):
    """Fakes builds that fail in turn with these errors. Returns the waits and the commands run."""
    return fake_build(monkeypatch, iter([(1, b"", f"{error}\n".encode()) for error in errors]))


def test_a_build_whose_retries_use_a_mirror_reports_its_first_error_and_logs_the_last(
    gradle_project, monkeypatch, caplog
):
    fake_docker_build = iter([b"typo\n", b"mirror\n", b"mirror\n"])

    def run(command, **kwargs):
        if command[:2] == ["docker", "build"]:
            return subprocess.CompletedProcess(command, 1, b"", next(fake_docker_build))
        return subprocess.CompletedProcess(command, 1, b"", b"No such image\n")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(docker_runner, "time", SimpleNamespace(sleep=lambda seconds: None))

    with pytest.raises(CannotStart) as raised:
        build_image(gradle_project)

    assert str(raised.value) == "the image did not build: typo (every retry failed too)"
    assert caplog.messages == ["The last retry of the Java image build failed too: mirror"]


def test_a_failed_java_build_is_not_tried_again_for_kotlin_in_the_same_check(gradle_project, monkeypatch):
    images = FakeImages(monkeypatch, failures=KIT_BUILD_ATTEMPTS)
    config = load_config(gradle_project)
    failed_builds = {}
    reasons = []

    for kit_name in ("java", "kotlin"):
        kit = load_kit(kit_directory(kit_name))
        with DockerRunner(gradle_project, config, kit=kit, failed_builds=failed_builds) as runner:
            with pytest.raises(CannotStart) as raised:
                runner.environment_hash()
            reasons.append(str(raised.value))

    assert len(images.recipes) == KIT_BUILD_ATTEMPTS
    assert reasons == ["the image did not build: refused (every retry failed too)"] * 2


@pytest.mark.parametrize(
    ("kit_name", "dependency_file", "text", "tries"),
    [
        ("go", "go.mod", "module example.com/shop\n", KIT_BUILD_ATTEMPTS),
        ("cpp", "CMakeLists.txt", "project(shop)\n", KIT_BUILD_ATTEMPTS),
        ("typescript", "package.json", "{}\n", KIT_BUILD_ATTEMPTS),
        ("python", "requirements.txt", "shop==1.0\n", 1),
    ],
)
def test_an_image_build_without_a_mirror_reports_its_last_error(
    jvm_project, monkeypatch, caplog, kit_name, dependency_file, text, tries
):
    (jvm_project / dependency_file).write_text(text, encoding="utf-8")
    errors = [f"error: try {number}" for number in range(1, tries + 1)]
    _, commands = failing_builds(monkeypatch, *errors)

    with pytest.raises(CannotStart) as raised:
        build_image(jvm_project, kit_name)

    assert str(raised.value) == f"the image did not build: error: try {tries}"
    assert [command[:2] for command in commands] == [["docker", "build"]] * tries
    assert caplog.messages == []


def test_a_build_error_that_is_not_gradles_is_reported_as_docker_printed_it(jvm_project, monkeypatch):
    reason = build_failure_reason(
        jvm_project, monkeypatch, "#9 1.2 error: no such module\n#9 1.3 see above\n"
    )

    assert reason == "#9 1.2 error: no such module #9 1.3 see above"


@pytest.mark.parametrize(
    "summary", ["#9 ERROR: process failed", "------\n > [4/4] RUN", "ERROR: failed to solve"]
)
def test_a_gradle_error_with_no_closing_line_stops_before_dockers_summary(jvm_project, monkeypatch, summary):
    output = f"#9 1.2 * What went wrong:\n#9 1.2 No such plugin.\n{summary}\n"

    reason = build_failure_reason(jvm_project, monkeypatch, output)

    assert reason == "* What went wrong: No such plugin."


GRADLE_FAILURE = """\
> Task :compileKotlin FAILED

FAILURE: Build failed with an exception.

* What went wrong:
A problem occurred configuring root project 'shop'.
> Could not resolve all artifacts for configuration 'classpath'.
   > Could not GET 'https://repo.example.org/lib.pom'. Received status code 429 from server

* Try:
> Run with --stacktrace option to get the stack trace.
"""


@pytest.mark.parametrize("prefix", ["", "#9 12.2 "], ids=["legacy-builder", "buildkit"])
def test_a_kit_build_failure_reports_gradles_whole_error_not_docker_summary(jvm_project, monkeypatch, prefix):
    step_output = "".join(f"{prefix}{line}\n" for line in GRADLE_FAILURE.splitlines())
    summary = "ERROR: failed to build: failed to solve: process exit code: 1\n"
    fake_build(monkeypatch, iter([(1, b"", (step_output + summary).encode())]))
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    with runner, pytest.raises(CannotStart) as raised:
        runner._docker_build(jvm_project)

    assert str(raised.value) == (
        "the image did not build: * What went wrong: A problem occurred configuring root project 'shop'. "
        "> Could not resolve all artifacts for configuration 'classpath'. "
        "> Could not GET 'https://repo.example.org/lib.pom'. Received status code 429 from server"
    )


def build_failure_reason(project, monkeypatch, output):
    fake_build(monkeypatch, iter([(1, b"", output.encode())]))
    runner = DockerRunner(project, load_config(project), kit=java_kit())
    with runner, pytest.raises(CannotStart) as raised:
        runner._docker_build(project)
    return str(raised.value).removeprefix("the image did not build: ")


@pytest.mark.parametrize("ending", ["\n* Try:\n", ""], ids=["ended block", "no blank line"])
def test_a_long_gradle_error_is_clipped_after_its_first_causes(jvm_project, monkeypatch, ending):
    refused = "".join(f"> Could not GET 'https://repo.example.org/{number}.pom'.\n" for number in range(40))
    summary = "ERROR: failed to solve: process exit code: 1\n"

    reason = build_failure_reason(jvm_project, monkeypatch, f"* What went wrong:\n{refused}{ending}{summary}")

    kept = GRADLE_ERROR_LINES - 1  # the heading is the first line
    assert f"/{kept - 1}.pom" in reason
    assert f"/{kept}.pom" not in reason
    assert reason.endswith(" …")


@pytest.mark.parametrize(
    ("extra", "clipped"), [(-1, False), (0, False), (1, True)], ids=["below", "at", "above"]
)
def test_a_gradle_error_is_clipped_only_above_the_character_limit(jvm_project, monkeypatch, extra, clipped):
    heading = "* What went wrong:"
    cause = "x" * (GRADLE_ERROR_CHARACTERS - len(f"{heading} ") + extra)

    reason = build_failure_reason(jvm_project, monkeypatch, f"{heading}\n{cause}\n")

    assert reason.endswith(" …") == clipped
    assert len(reason.removesuffix(" …")) == min(GRADLE_ERROR_CHARACTERS + extra, GRADLE_ERROR_CHARACTERS)


@pytest.mark.parametrize(
    "step_output",
    [
        pytest.param(
            b"\x1b[91mgo: downloading example.com/a v1.0.0\n"
            b"error: an earlier line\n"
            b"spec-ledger: go: example.com/b@v1.0.0: not found\n\x1b[0mThe legacy builder is deprecated.\n",
            id="legacy builder with colors",
        ),
        pytest.param(
            b"#9 [4/4] RUN fetch\n"
            b"#9 0.912 error: an earlier line\n"
            b"#9 1.204 spec-ledger: go: example.com/b@v1.0.0: not found\n"
            b"#9 ERROR: process did not complete successfully: exit code: 1\n",
            id="BuildKit step prefix",
        ),
    ],
)
def test_a_kit_build_failure_reports_the_kit_scripts_own_line_alone(jvm_project, monkeypatch, step_output):
    fake_build(monkeypatch, iter([(1, b"", step_output)]))
    runner = DockerRunner(jvm_project, load_config(jvm_project), kit=java_kit())

    with runner, pytest.raises(CannotStart) as raised:
        runner._docker_build(jvm_project)

    assert str(raised.value) == "the image did not build: go: example.com/b@v1.0.0: not found"


def test_the_compile_has_its_own_time_limit_longer_than_a_run(jvm_project, monkeypatch):
    seconds_given = []

    def capped(command, stdin, seconds, limit):
        seconds_given.append(seconds)
        return FakeFinished()

    monkeypatch.setattr("spec_ledger.runners.docker_runner._run_capped", capped)
    config = load_config(jvm_project)
    runner = DockerRunner(jvm_project, config, kit=java_kit())
    with runner:
        runner._compile("image", None)

    assert seconds_given == [COMPILE_SECONDS]
    assert config.limits.process_seconds < COMPILE_SECONDS


class FakeFinished:
    stopped = None
    status = 0


# --- a kit that builds with the project's own build file
# -----------------------------------------------------


@pytest.fixture
def cmake_project(tmp_path):
    """A CMake project with CMake files in a subfolder, in a folder CMake generated, and in an installed
    package.
    """
    files = {
        "CMakeLists.txt": "project(shop)\n",
        "src/CMakeLists.txt": "add_library(shop shop.cpp)\n",
        "src/shop.cpp": "int shop() { return 1; }\n",
        "src/config.h.in": "#define RATE @RATE@\n",
        "build/CMakeCache.txt": "",
        "build/_deps/fmt-src/CMakeLists.txt": "project(fmt)\n",
        "node_modules/addon/CMakeLists.txt": "project(addon)\n",
        "spec.md": "Shop.\n",
        "spec-ledger.yaml": "specs: [spec.md]\nsource_roots: [src]\n",
    }
    for relative, text in files.items():
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text(text, encoding="utf-8")
    return tmp_path


def compiled_text(monkeypatch, relative):
    """Fakes Docker, and records what the file at `relative` holds in the tree of each compile."""
    texts = []

    def answer(command):
        if not is_compile(command):
            return (0, f"{STARTED}\n".encode() + b'{"id": "1"}\n', b"")
        mount = next(word for word in command if word.endswith("/run/spec-ledger/sources:ro"))
        texts.append((Path(mount.partition(":")[0]) / relative).read_text(encoding="utf-8"))
        return (0, b"", b"")

    fake_docker(monkeypatch, answer)
    return texts


def test_run_source_saved_after_the_code_was_hashed_is_not_compiled(cmake_project, monkeypatch):
    source = cmake_project / "src" / "shop.cpp"
    hashed = source.read_text(encoding="utf-8")
    texts = compiled_text(monkeypatch, "src/shop.cpp")

    with cpp_runner(cmake_project) as runner:
        source.write_text("int shop() { return 2; }\n", encoding="utf-8")
        runner.run(["{}"], Seeds(random=1, hash=1))

    assert texts == [hashed]


def test_run_header_saved_between_two_runs_does_not_compile_again(cmake_project, monkeypatch):
    header = cmake_project / "src" / "shop.h"
    header.write_text("int shop();\n", encoding="utf-8")
    texts = compiled_text(monkeypatch, "src/shop.h")
    binding = Binding("shop:shop", {}, {"out": ValueType("int")}, (), None)

    with DockerRunner(
        cmake_project, load_config(cmake_project), kit=load_kit(kit_directory("cpp")), bindings=(binding,)
    ) as runner:
        runner.run(["{}"], Seeds(random=1, hash=1))
        header.write_text("int shop(int count);\n", encoding="utf-8")
        runner.run(["{}"], Seeds(random=1, hash=1))

    assert texts == ["int shop();\n"]


def image_contexts(monkeypatch):
    """Fakes `docker build`, and records the files of each build context, as paths relative to it."""
    contexts = []

    def run(command, **kwargs):
        if command[:2] == ["docker", "build"]:
            context = Path(command[-1])
            contexts.append(
                {path.relative_to(context).as_posix() for path in context.rglob("*") if path.is_file()}
            )
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", run)
    return contexts


def cpp_runner(project):
    return DockerRunner(project, load_config(project), kit=load_kit(kit_directory("cpp")))


def test_cmake_image_gets_the_projects_cmake_files_and_none_of_its_sources(cmake_project, monkeypatch):
    contexts = image_contexts(monkeypatch)

    with cpp_runner(cmake_project) as runner:
        runner.environment_hash()

    project_files = {name for name in contexts[0] if name.startswith("project/")}
    assert project_files == {
        "project/CMakeLists.txt",
        "project/src/CMakeLists.txt",
        "project/src/config.h.in",
    }


def test_cmake_image_of_a_project_built_in_its_own_top_folder_still_gets_its_cmake_files(
    cmake_project, monkeypatch
):
    contexts = image_contexts(monkeypatch)
    (cmake_project / "CMakeCache.txt").write_text("", encoding="utf-8")

    with cpp_runner(cmake_project) as runner:
        runner.environment_hash()

    assert "project/CMakeLists.txt" in contexts[0]


def test_cmake_image_gets_a_top_level_cmake_file_that_is_a_link(cmake_project, monkeypatch):
    contexts = image_contexts(monkeypatch)
    (cmake_project / "CMakeLists.txt").rename(cmake_project / "shared.txt")
    (cmake_project / "CMakeLists.txt").symlink_to("shared.txt")

    with cpp_runner(cmake_project) as runner:
        runner.environment_hash()

    assert "project/CMakeLists.txt" in contexts[0]


def test_cpp_project_without_a_top_level_cmake_file_builds_no_image(cmake_project, monkeypatch):
    contexts = image_contexts(monkeypatch)
    (cmake_project / "CMakeLists.txt").unlink()

    with cpp_runner(cmake_project) as runner:
        runner.environment_hash()

    assert contexts == []


def cmake_error_lines(tmp_path, log: bytes) -> list[str]:
    """What the C++ kit's cmake-error.sh prints for a configure log."""
    log_file = tmp_path / "configure.log"
    log_file.write_bytes(log)
    script = kit_directory("cpp") / "cmake-error.sh"
    printed = subprocess.run(
        ["sh", "-c", '. "$0"; cmake_error "$1"', str(script), str(log_file)], capture_output=True, check=True
    )
    return printed.stdout.decode().splitlines()


def test_cmake_error_script_reports_the_whole_message_without_the_call_stack(tmp_path):
    log = (
        b"-- Configuring incomplete, errors occurred!\n"
        b"CMake Error at CMakeLists.txt:3 (add_library):\n  Cannot find source file:\n\n    src/gone.cpp\n\n"
        b"Call Stack (most recent call first):\n  CMakeLists.txt:3\n"
    )

    lines = cmake_error_lines(tmp_path, log)

    assert lines[-1] == (
        "spec-ledger: CMake Error at CMakeLists.txt:3 (add_library): Cannot find source file: src/gone.cpp"
    )


def test_cmake_error_script_without_a_cmake_error_prints_only_the_log(tmp_path):
    log = b"-- Configuring incomplete\nsomething else went wrong\n"

    lines = cmake_error_lines(tmp_path, log)

    assert lines == ["-- Configuring incomplete", "something else went wrong"]
