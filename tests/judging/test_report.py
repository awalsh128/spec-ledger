"""The trust report, beyond the owner-approved oracle tests."""

import datetime
import json
import os
import re
import subprocess
import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

from spec_ledger.cli import main
from spec_ledger.config import load_config
from spec_ledger.judging.report import report_as_json, report_project
from spec_ledger.review.pages import Page
from spec_ledger.runners import docker_runner, kit_runners
from spec_ledger.runners.kit_runners import KitRunners
from spec_ledger.runners.runner import CannotStart
from support import DEMO_EXAMPLE, RIGHT_REPLY, HashedRunner, right, write_confirmed, wrong


@pytest.mark.parametrize(
    "spoil",
    [
        pytest.param(lambda p: p.spec.write_text("# Pricing\n\nSomething else.\n"), id="text-changed"),
        pytest.param(
            lambda p: p.ledger.write_text("version: 1\nexamples:\n" + DEMO_EXAMPLE), id="no-clauses-left"
        ),
    ],
)
def test_report_record_error_under_another_headline_still_exits_non_zero(project, spoil):
    project.write(examples=DEMO_EXAMPLE + DEMO_EXAMPLE)
    spoil(project)

    report = project.report()

    assert report.errors
    assert report.exit_code != 0


def test_report_as_json_lists_errors_and_removed_clauses(project):
    project.check(wrong())
    project.ledger.write_text("version: 1\nclauses: []\n", encoding="utf-8")
    (project.root / "stray.ledger.yaml").write_text("version: 1\n", encoding="utf-8")

    document = report_as_json(project.report())

    assert document["removed"] == ["c1: recorded fail (e1), awaiting your confirmation"]
    assert any("stray.ledger.yaml" in error for error in document["errors"])


def test_report_folder_named_like_a_failures_file_is_no_error(project):
    (project.root / "old.failures.yaml").mkdir()

    assert project.report().errors == ()


def test_report_failures_file_in_a_folder_named_like_one_is_found(project):
    project.check(wrong())
    folder = project.root / "old.failures.yaml"
    folder.mkdir()
    project.failures.rename(folder / "moved.failures.yaml")

    assert [failure.clause for failure in project.report().removed] == ["c1"]


# Later than any real run, so a record dated by the real clock would be older than it.
FUTURE = datetime.datetime(2999, 1, 1, tzinfo=datetime.UTC)


class CannotRun(HashedRunner):
    def run(self, requests, seeds):
        raise CannotStart("Docker went away")


def test_report_fresh_given_a_clock_counts_what_that_run_recorded(project):
    report = project.report(fresh=True, clock=lambda: FUTURE)

    assert report.clauses[0].headline == "example_verified"


def test_report_fresh_does_not_count_a_pass_stored_before_the_run(project):
    project.check(right())

    report = project.report(CannotRun(RIGHT_REPLY), fresh=True, clock=lambda: FUTURE)

    assert report.clauses[0].headline != "example_verified"


def test_page_removed_clause_in_an_unreadable_spec_is_not_called_unconfigured(project):
    project.check(wrong())
    project.ledger.write_text("version: 1\n", encoding="utf-8")
    project.spec.write_bytes(b"\xff\xfe")

    body = Page(project.root, "token", right()).render("/")

    assert "cannot be read" in body
    assert "no longer configured" not in body


def test_report_unconfirmed_binding_says_why_it_is_not_checked(project):
    text = project.ledger.read_text(encoding="utf-8")
    confirmed = next(line for line in text.splitlines() if "confirmed:" in line)
    project.ledger.write_text(text.replace(confirmed, "      confirmed: not-this-binding"), encoding="utf-8")

    (status,) = project.report().clauses

    assert status.headline == "unchecked"
    assert "not checked: binding changed since it was confirmed" in status.line


def add_go_clause(project):
    """A second spec, whose clause is bound to a Go function that the project has."""
    (project.root / "src" / "rates").mkdir()
    (project.root / "src" / "rates" / "rates.go").write_text("package rates\n", encoding="utf-8")
    (project.root / "go.mod").write_text("module example.com/shop\n", encoding="utf-8")
    (project.root / "rates.md").write_text(project.spec.read_text(encoding="utf-8"), encoding="utf-8")
    ledger = project.ledger.read_text(encoding="utf-8").replace("file: pricing.md", "file: rates.md")
    ledger = ledger.replace("call: pricing:", "call: rates:")
    ledger = re.sub(r" *confirmed: .*\n", "CONFIRMED", ledger)
    write_confirmed(project.root / "rates.ledger.yaml", ledger)
    (project.root / "spec-ledger.yaml").write_text(
        "specs: [pricing.md, rates.md]\nsource_roots: [src]\n", encoding="utf-8"
    )


def test_report_clauses_in_two_languages_each_name_their_own_code_hash(project):
    add_go_clause(project)

    report = report_project(project.root)

    config = load_config(project.root)
    with KitRunners(project.root, config, build=False) as runners:
        expected = [runners.runner_for(call).code_hash for call in ("pricing:x", "rates:x")]
    assert [each["code_hash"] for each in report_as_json(report)["clauses"]] == expected
    assert expected[0] != expected[1]
    assert report.code_hash is None


def only_images_of(monkeypatch, *languages, daemon=True, daemon_answers=None):
    """Only the images of these languages can be built, and none is reached without the `daemon`. A slow one
    is up but `daemon_answers` False when asked."""
    answers = daemon if daemon_answers is None else daemon_answers

    class KitRunner(HashedRunner):
        source_modules = ("pricing", "rates")

        def __init__(self, project, config, *, kit, **options):
            super().__init__(RIGHT_REPLY)
            self.language = kit.label

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return None

        def unavailable(self):
            return None if answers else "Docker cannot be run"

        def environment_hash(self):
            if not daemon:
                raise CannotStart("the image cannot be inspected: no daemon")
            if self.language not in languages:
                raise CannotStart(f"no {self.language} image")
            return "image-1"

        def run(self, requests, seeds):
            self.environment_hash()
            output = super().run(requests, seeds)
            if self.language == "Python":
                return output
            # The Go clause is bound to the module `rates`, and a reply names the module it loaded.
            return replace(output, lines=tuple(line.replace("pricing", "rates") for line in output.lines))

    monkeypatch.setattr(kit_runners, "DockerRunner", KitRunner)


def add_second_python_clause(project):
    """The same clause and binding again, in the spec `rates.md`."""
    (project.root / "rates.md").write_text(project.spec.read_text(encoding="utf-8"), encoding="utf-8")
    ledger = project.ledger.read_text(encoding="utf-8").replace("file: pricing.md", "file: rates.md")
    (project.root / "rates.ledger.yaml").write_text(ledger, encoding="utf-8")
    (project.root / "spec-ledger.yaml").write_text(
        "specs: [pricing.md, rates.md]\nsource_roots: [src]\n", encoding="utf-8"
    )


def keep_only_the_go_spec(project):
    (project.root / "spec-ledger.yaml").write_text(
        "specs: [rates.md]\nsource_roots: [src]\n", encoding="utf-8"
    )
    project.ledger.unlink()


def printed_errors(capsys):
    lines = capsys.readouterr().out.splitlines()
    return [line.removeprefix("error: ") for line in lines if line.startswith("error: ")]


CHECK, REPORT_FRESH = (
    pytest.param(["check"], id="check"),
    pytest.param(["report", "--fresh"], id="report-fresh"),
)
GATES = [CHECK, REPORT_FRESH, pytest.param(["check", "--strict"], id="check-strict")]


@pytest.mark.parametrize("command", GATES)
@pytest.mark.parametrize(
    ("built", "missing"),
    [
        pytest.param(["Python"], ["Go"], id="go-missing"),
        pytest.param(["Go"], ["Python"], id="python-missing"),
        pytest.param([], ["Python", "Go"], id="both-missing"),
    ],
)
def test_main_image_of_a_needed_language_missing_fails_and_names_it(
    project, monkeypatch, capsys, command, built, missing
):
    add_go_clause(project)
    only_images_of(monkeypatch, *built)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == [
        f"cannot run checks: no {each} image (needed for {each})" for each in missing
    ]


@pytest.mark.parametrize("command", GATES)
def test_main_python_image_missing_in_a_python_only_project_names_no_language(
    project, monkeypatch, capsys, command
):
    only_images_of(monkeypatch)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == ["cannot run checks: no Python image"]


@pytest.mark.parametrize("command", GATES)
def test_main_docker_down_with_two_languages_is_one_error_that_names_no_language(
    project, monkeypatch, capsys, command
):
    add_go_clause(project)
    only_images_of(monkeypatch, daemon=False)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == ["cannot run checks: the image cannot be inspected: no daemon"]


@pytest.mark.parametrize("command", GATES)
def test_main_image_of_a_language_no_spec_uses_missing_passes(project, monkeypatch, capsys, command):
    add_go_clause(project)
    keep_only_the_go_spec(project)
    only_images_of(monkeypatch, "Go")

    exit_code = main([*command, str(project.root)])

    assert printed_errors(capsys) == []
    assert exit_code == 0


@pytest.mark.parametrize("command", [CHECK, REPORT_FRESH])
@pytest.mark.parametrize(
    "part",
    [
        pytest.param(r" *confirmed: .*\n", id="unconfirmed"),
        pytest.param(r"    binding:\n(      .*\n)+", id="unbound"),
        pytest.param(r"examples:\n(.*\n)+", id="no-examples"),
    ],
)
def test_main_python_image_missing_with_nothing_to_check_in_python_passes(
    project, monkeypatch, capsys, command, part
):
    add_go_clause(project)
    ledger, removed = re.subn(part, "", project.ledger.read_text(encoding="utf-8"))
    project.ledger.write_text(ledger, encoding="utf-8")
    only_images_of(monkeypatch, "Go")

    exit_code = main([*command, str(project.root)])

    assert removed == 1
    assert printed_errors(capsys) == []
    assert exit_code == 0


@pytest.mark.parametrize("command", GATES)
def test_main_only_language_is_not_python_and_its_image_is_missing_names_it(
    project, monkeypatch, capsys, command
):
    add_go_clause(project)
    keep_only_the_go_spec(project)
    only_images_of(monkeypatch, "Python")

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == ["cannot run checks: no Go image (needed for Go)"]


@pytest.mark.parametrize("command", GATES)
def test_main_daemon_too_slow_to_answer_still_names_the_language_whose_image_is_missing(
    project, monkeypatch, capsys, command
):
    add_go_clause(project)
    only_images_of(monkeypatch, "Python", daemon_answers=False)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == ["cannot run checks: no Go image (needed for Go)"]


@pytest.mark.parametrize("command", GATES)
def test_main_one_runner_for_all_that_cannot_start_is_one_error(project, capsys, command):
    class NoImage(HashedRunner):
        def environment_hash(self):
            raise CannotStart("no image")

    add_go_clause(project)

    exit_code = main([*command, str(project.root)], runner=NoImage(RIGHT_REPLY))

    assert exit_code == 1
    assert printed_errors(capsys) == ["cannot run checks: no image"]


def test_report_that_only_looks_asks_no_language_for_its_image(project, monkeypatch):
    add_go_clause(project)
    only_images_of(monkeypatch)

    report = report_project(project.root)

    assert (report.errors, report.exit_code) == ((), 0)


@pytest.mark.parametrize("command", [CHECK, REPORT_FRESH])
def test_main_image_build_that_fails_is_not_tried_again_for_the_report(project, monkeypatch, capsys, command):
    add_go_clause(project)
    keep_only_the_go_spec(project)
    builds, run = [], subprocess.run

    def fail_builds(arguments, **options):
        if arguments[0] != "docker":
            return run(arguments, **options)
        building = arguments[1] == "build"
        builds.extend([arguments] if building else [])
        return subprocess.CompletedProcess(arguments, int(building), b"", b"no network\n")

    monkeypatch.setattr(subprocess, "run", fail_builds)
    monkeypatch.setattr(docker_runner, "time", SimpleNamespace(sleep=lambda seconds: None))

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == [
        "cannot run checks: the image did not build: no network (needed for Go)"
    ]
    assert len(builds) == docker_runner.KIT_BUILD_ATTEMPTS


COMPILE_ERROR = "rates:1: error: broken"
START_ERROR = "docker: no such runtime"  # Docker names itself on the line that says why it refused
HANG = "hang"
REFUSED = 125  # what `docker run` exits with when Docker itself cannot start the container
EXIT_STATUS = 134  # of a process that aborted
RUNS_OF_ONE_CLAUSE = 2  # its one example runs twice, each time in a new container
# A `docker` whose images always build. Checked code gives the right answer.
STAND_IN_DOCKER = f"""#!{sys.executable}
import json, sys, time

SETTINGS
arguments = sys.argv[1:]
if arguments[:2] == ["image", "inspect"]:
    print("image-1")
if arguments[0] == "run":
    if any(each.startswith("spec-ledger-compile-") for each in arguments):
        sys.exit(compile_failure)
    requests = list(sys.stdin)
    with open(__file__ + ".starts", "a+") as starts:
        start = starts.tell()
        starts.write(".")
    if start_failure and start in failed_starts and failed_module in requests[0]:
        print(start_failure, file=sys.stderr)
        sys.exit(start_status)
    if other_starts == HANG:
        time.sleep(5)  # longer than the time limit that stops it
    if other_starts:
        sys.exit(other_starts)
    print(json.dumps({{"started": True}}))
    if exit_status:
        sys.exit(exit_status)
    for line in requests:
        request = json.loads(line)
        module = request["call"].partition(":")[0]
        modules = {{module: f"/run/spec-ledger/source/0/{{module}}"}}
        print(json.dumps({{"id": request["id"], "modules": modules, **{RIGHT_REPLY!r}}}))
"""


@pytest.fixture
def use_docker(tmp_path, monkeypatch):
    """Puts the stand-in first on the PATH. Its compile step fails with `compile_failure`. Its other
    containers exit with `exit_status` once started.

    With `start_failure`, those numbered in `failed_starts` that call `failed_module` (any, when empty) print
    it and exit with `start_status` instead of starting. The rest start, unless `other_starts` is the status
    they exit with instead, or HANG."""

    def use(
        compile_failure=None,
        start_failure=None,
        start_status=REFUSED,
        failed_starts=range(1000),
        failed_module="",
        other_starts=0,
        exit_status=0,
    ):
        program = tmp_path / "bin" / "docker"
        program.parent.mkdir()
        settings = (
            f"{compile_failure=}\n{start_failure=}\n{start_status=}\n"
            f"{failed_starts=}\n{failed_module=}\n{other_starts=}\n{HANG=}\n{exit_status=}\n"
        )
        program.write_text(STAND_IN_DOCKER.replace("SETTINGS\n", settings), encoding="utf-8")
        program.chmod(0o755)
        monkeypatch.setenv("PATH", str(program.parent), prepend=os.pathsep)

    return use


@pytest.fixture
def docker_that_cannot_compile(use_docker):
    use_docker(compile_failure=COMPILE_ERROR)


COMPILED = pytest.mark.parametrize(
    ("language", "source", "module"),
    [
        ("Go", "rates/rates.go", "rates"),
        ("C++", "rates.h", "rates"),
        ("Java", "Rates.java", "Rates"),
        ("Kotlin", "Rates.kt", "RatesKt"),
    ],
)


def keep_only_a_spec_bound_to(project, source, module):
    add_go_clause(project)
    keep_only_the_go_spec(project)
    (project.root / "src" / "rates" / "rates.go").rename(project.root / "src" / source)
    ledger = project.root / "rates.ledger.yaml"
    text = ledger.read_text(encoding="utf-8").replace("call: rates:", f"call: {module}:")
    write_confirmed(ledger, re.sub(r" *confirmed: .*\n", "CONFIRMED", text))


@pytest.mark.parametrize("command", GATES)
@COMPILED
def test_main_code_of_a_needed_language_does_not_compile_fails_and_names_it(
    project, use_docker, capsys, command, language, source, module
):
    keep_only_a_spec_bound_to(project, source, module)
    use_docker(compile_failure=COMPILE_ERROR)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == [
        f"cannot run checks: the code did not compile: {COMPILE_ERROR} (needed for {language})"
    ]


@pytest.mark.parametrize("command", GATES)
@COMPILED
def test_main_code_of_a_needed_language_compiles_and_is_right_passes(
    project, use_docker, capsys, command, language, source, module
):
    keep_only_a_spec_bound_to(project, source, module)
    use_docker()

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == 0
    assert re.search(r"^rates.md c1: (pass|example-verified)", printed, re.MULTILINE)
    assert "cannot run checks" not in printed


@pytest.mark.parametrize("command", GATES)
def test_main_docker_refuses_every_container_of_two_languages_fails_and_names_each(
    project, use_docker, capsys, command
):
    add_go_clause(project)
    use_docker(start_failure=START_ERROR)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == [
        f"cannot run checks: the container did not start: {START_ERROR} (needed for {each})"
        for each in ("Python", "Go")
    ]


@pytest.mark.parametrize("command", GATES)
def test_main_docker_refuses_every_container_of_a_python_only_project_fails_and_names_no_language(
    project, use_docker, capsys, command
):
    use_docker(start_failure=START_ERROR)

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == [f"cannot run checks: the container did not start: {START_ERROR}"]


@pytest.mark.parametrize("command", GATES)
def test_main_docker_refuses_one_language_and_another_passes_fails_for_the_first(
    project, use_docker, capsys, command
):
    add_go_clause(project)
    use_docker(start_failure=START_ERROR, failed_module="rates:")

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == 1
    assert printed.count("cannot run checks: ") == 1
    assert f"the container did not start: {START_ERROR} (needed for Go)" in printed
    assert re.search(r"^pricing.md c1: (pass|example-verified)", printed, re.MULTILINE)


def test_main_docker_refuses_every_container_gives_its_reason_and_not_its_hint(project, use_docker, capsys):
    refusal = "docker: Error response from daemon: unknown or invalid runtime name: gvisor"
    use_docker(start_failure=f"{refusal}\n\nRun 'docker run --help' for more information")

    main(["check", str(project.root)])

    assert printed_errors(capsys) == [f"cannot run checks: the container did not start: {refusal}"]


def test_main_report_fresh_json_lists_a_language_docker_refuses_in_errors(project, use_docker, capsys):
    add_go_clause(project)
    use_docker(start_failure=START_ERROR, failed_module="rates:")

    exit_code = main(["report", "--fresh", "--json", str(project.root)])

    assert exit_code == 1
    assert json.loads(capsys.readouterr().out)["errors"] == [
        f"cannot run checks: the container did not start: {START_ERROR} (needed for Go)"
    ]


def test_main_plain_report_starts_no_container_so_a_refusal_passes(project, use_docker, capsys):
    use_docker(start_failure=START_ERROR)

    exit_code = main(["report", str(project.root)])

    assert printed_errors(capsys) == []
    assert exit_code == 0


ONLY_STRICT_FAILS = pytest.mark.parametrize(
    ("command", "expected"),
    [(["check"], 0), (["report", "--fresh"], 0), (["check", "--strict"], 1)],
    ids=["check", "report-fresh", "check-strict"],
)


@ONLY_STRICT_FAILS
@pytest.mark.parametrize(
    ("failed_starts", "unchecked"),
    [
        pytest.param(range(1), "pricing.md", id="first-refused"),
        pytest.param(range(RUNS_OF_ONE_CLAUSE, 1000), "rates.md", id="later-ones-refused"),
    ],
)
def test_main_docker_refuses_some_containers_of_a_language_leaves_only_their_clause_not_checked(
    project, use_docker, capsys, command, expected, failed_starts, unchecked
):
    add_second_python_clause(project)
    use_docker(start_failure=START_ERROR, failed_starts=failed_starts)

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == expected
    assert re.findall(r"^(\S+) c1: .*not checked", printed, re.MULTILINE) == [unchecked]
    assert len(re.findall(r"^\S+ c1: (?:pass|example-verified)", printed, re.MULTILINE)) == 1
    assert "cannot run checks" not in printed


@ONLY_STRICT_FAILS
def test_main_docker_refuses_the_first_container_and_a_later_one_crashes_before_its_start_line_is_no_refusal(
    project, use_docker, capsys, command, expected
):
    # Docker started the later container, so it does not refuse the language.
    add_second_python_clause(project)
    use_docker(start_failure=START_ERROR, failed_starts=range(1), other_starts=EXIT_STATUS)

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == expected
    assert len(re.findall(r"c1: .*not checked", printed)) == 2
    assert "cannot run checks" not in printed


@pytest.mark.parametrize("command", GATES)
def test_main_docker_refuses_the_first_container_and_a_later_one_times_out_is_an_error_of_its_clause(
    project, use_docker, capsys, command
):
    add_second_python_clause(project)
    with (project.root / "spec-ledger.yaml").open("a", encoding="utf-8") as config:
        config.write("limits: { process_seconds: 1 }\n")
    use_docker(start_failure=START_ERROR, failed_starts=range(1), other_starts=HANG)

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == 1
    assert re.search(r"^pricing.md c1: .*not checked", printed, re.MULTILINE)
    assert re.search(r"^rates.md c1: (error|failing: recorded error)", printed, re.MULTILINE)
    assert "cannot run checks" not in printed


@ONLY_STRICT_FAILS
@pytest.mark.parametrize(
    ("status", "last_words"),
    [
        *((status, "terminate called") for status in (REFUSED, 126, 127, EXIT_STATUS, 137)),
        pytest.param(127, START_ERROR, id="command-not-found"),
    ],
)
def test_main_container_exits_before_its_start_line_with_no_refusal_leaves_the_clause_not_checked(
    project, use_docker, capsys, command, expected, status, last_words
):
    # It can be the project's own code: a C++ static initializer runs before the adapter's start line, and
    # `docker run` passes its status on, 125 included. Only 125 with Docker's own line is a refusal.
    use_docker(start_failure=last_words, start_status=status)

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == expected
    assert re.search(r"^pricing.md c1: .*not checked", printed, re.MULTILINE)
    assert "cannot run checks" not in printed


@pytest.mark.parametrize("command", GATES)
@pytest.mark.parametrize("status", [EXIT_STATUS, REFUSED])
def test_main_container_that_starts_and_then_exits_non_zero_is_an_error_of_its_clause(
    project, use_docker, capsys, command, status
):
    use_docker(exit_status=status)

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == 1
    assert re.search(r"^pricing.md c1: (error|failing: recorded error)", printed, re.MULTILINE)
    assert "cannot run checks" not in printed


def test_main_report_fresh_json_lists_code_that_does_not_compile_in_errors(project, use_docker, capsys):
    add_go_clause(project)
    use_docker(compile_failure=COMPILE_ERROR)

    exit_code = main(["report", "--fresh", "--json", str(project.root)])

    assert exit_code == 1
    assert json.loads(capsys.readouterr().out)["errors"] == [
        f"cannot run checks: the code did not compile: {COMPILE_ERROR} (needed for Go)"
    ]


@pytest.mark.usefixtures("docker_that_cannot_compile")
@pytest.mark.parametrize("command", GATES)
def test_main_project_with_no_go_mod_cannot_be_built_and_fails(project, capsys, command):
    add_go_clause(project)
    keep_only_the_go_spec(project)
    (project.root / "go.mod").unlink()

    exit_code = main([*command, str(project.root)])

    assert exit_code == 1
    assert printed_errors(capsys) == [
        "cannot run checks: the project has no go.mod at its top, so its Go code cannot be built "
        "(run `go mod init`) (needed for Go)"
    ]


@pytest.mark.usefixtures("docker_that_cannot_compile")
@pytest.mark.parametrize("command", GATES)
def test_main_one_language_does_not_compile_and_another_passes_fails_for_the_first(project, capsys, command):
    add_go_clause(project)

    exit_code = main([*command, str(project.root)])

    printed = capsys.readouterr().out
    assert exit_code == 1
    assert printed.count("cannot run checks: ") == 1
    assert f"the code did not compile: {COMPILE_ERROR} (needed for Go)" in printed
    assert re.search(r"^pricing.md c1: (pass|example-verified)", printed, re.MULTILINE)


@pytest.mark.usefixtures("docker_that_cannot_compile")
@pytest.mark.parametrize("command", [CHECK, REPORT_FRESH])
def test_main_code_that_does_not_compile_but_no_clause_needs_passes(project, capsys, command):
    add_go_clause(project)
    ledger = project.root / "rates.ledger.yaml"
    unconfirmed = re.sub(r" *confirmed: .*\n", "", ledger.read_text(encoding="utf-8"))
    ledger.write_text(unconfirmed, encoding="utf-8")

    exit_code = main([*command, str(project.root)])

    assert printed_errors(capsys) == []
    assert exit_code == 0


@pytest.mark.usefixtures("docker_that_cannot_compile")
def test_main_plain_report_never_compiles_so_code_that_does_not_compile_passes(project, capsys):
    add_go_clause(project)
    keep_only_the_go_spec(project)

    exit_code = main(["report", str(project.root)])

    assert printed_errors(capsys) == []
    assert exit_code == 0


def test_report_never_confirmed_binding_gives_the_reason_check_gives(project):
    ledger = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text(re.sub(r" *confirmed: .*\n", "", ledger), encoding="utf-8")

    (status,) = project.report().clauses

    (check,) = project.check(right())
    assert check.reason and status.line.startswith(f"unchecked: not checked: {check.reason};")
