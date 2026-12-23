"""Judging clauses and checking a project, beyond the owner-approved oracle tests."""

import datetime
import json
import random
import subprocess
import sys
import textwrap

import pytest

from spec_ledger.judging.checks import binding_hash, check_clause, check_project
from spec_ledger.judging.failures import load_failures
from spec_ledger.protocol import request_line
from spec_ledger.runners import container_runner
from spec_ledger.runners.runner import CannotStart, RunnerOutput, Seeds
from spec_ledger.spec.ledger import load_ledger
from support import (
    BINDING,
    INVARIANT,
    FunctionRunner,
    Project,
    double,
    first_binding,
    needs_docker,
    right,
    wrong,
)


def write_ledger(root, output="{ type: int }", expect="42", more="", n="21", input_type="{ type: int }"):
    path = root / "maths.ledger.yaml"
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        "    anchor: { file: maths.md, headings: [], hash: abc }\n    binding:\n"
        f"      call: maths:double\n      inputs: {{ n: {input_type} }}\n"
        f"      outputs: {{ out: {output} }}\n      errors: [TypeError]\n"
        "CONFIRMED"
        "examples:\n"
        f"  - {{ id: e1, clause: c1, given: {{ n: {n} }}, expect: {{ out: {expect} }}, source: human }}\n"
        f"{more}"
    )
    path.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(path))
    path.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return load_ledger(path)


class ScriptedRunner:
    """Answers each run with the next step: a returned int, or "cannot start"."""

    run_root = "/run/source"
    source_modules = ("maths",)
    code_hash = "code-1"
    build_hash = ""

    def __init__(self, *steps):
        self.steps = list(steps)

    def environment_hash(self):
        return "image-1"

    def run(self, requests, seeds):
        step = self.steps.pop(0)
        if step == "cannot start":
            raise CannotStart("function not found")
        reply = {"id": "1", "modules": {"maths": "/run/source/maths.py"}, "outcome": "value"}
        reply["value"] = {"type": "int", "value": str(step)}
        return RunnerOutput((json.dumps(reply),), None)


SECOND = "  - { id: e2, clause: c1, given: { n: 1 }, expect: { out: 2 }, source: human }\n"


@pytest.mark.parametrize(
    ("steps", "result"),
    [
        pytest.param((0, 0, "cannot start"), "fail", id="failure-then-unstartable"),
        pytest.param((42, "cannot start", "cannot start"), "error", id="ran-then-unstartable"),
    ],
)
def test_check_clause_that_stops_part_way_keeps_what_it_found(tmp_path, steps, result):
    ledger = write_ledger(tmp_path, more=SECOND)

    check = check_clause(ledger, "c1", ScriptedRunner(*steps))

    assert check.result == result


def test_check_clause_result_names_the_seeds_it_ran_with(tmp_path):
    check = check_clause(write_ledger(tmp_path), "c1", ScriptedRunner(42, 42))

    assert len(check.seeds) == 2


@pytest.mark.parametrize(
    ("output", "expect"),
    [
        pytest.param("{ type: decimal, places: 2 }", "1e30", id="large-decimal"),
        pytest.param("{ type: float, places: 2 }", "1e30", id="large-float"),
    ],
)
def test_check_clause_large_number_is_judged_without_crashing(tmp_path, output, expect):
    ledger = write_ledger(tmp_path, output=output, expect=expect)

    check = check_clause(ledger, "c1", ScriptedRunner(0, 0))

    assert check.result == "fail"


@pytest.fixture
def project(tmp_path):
    def make(source, **ledger):
        root = tmp_path / "project"
        (root / "src").mkdir(parents=True)
        (root / "src" / "maths.py").write_text(source, encoding="utf-8")
        (root / "maths.md").write_text("Doubling doubles.\n", encoding="utf-8")
        (root / "spec-ledger.yaml").write_text(
            "specs: [maths.md]\nsource_roots: [src]\nlimits: { case_seconds: 1 }\n", encoding="utf-8"
        )
        write_ledger(root, **ledger)
        return root

    return make


@needs_docker
@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            "    try:\n        time.sleep(3)\n    except:\n        pass\n    return n * 2\n",
            id="catches-timeout",
        ),
        pytest.param("    os._exit(125)\n", id="exits-with-docker-status"),
        pytest.param(
            "    fd = os.open('/proc/1/fd/1', os.O_WRONLY)\n"
            "    while True:\n        os.write(fd, b'x' * 65536)\n",
            id="floods-output",
        ),
    ],
)
def test_check_project_run_that_misbehaves_is_an_error(project, body):
    root = project(f"import os\nimport time\n\ndef double(n):\n{body}")

    (check,) = check_project(root)

    assert check.result == "error"


@needs_docker
def test_check_project_call_that_does_not_fit_the_signature_cannot_satisfy_raises(project):
    root = project("def double(renamed):\n    return renamed * 2\n")
    ledger = root / "maths.ledger.yaml"
    ledger.write_text(ledger.read_text().replace("{ out: 42 }", "{ raises: TypeError }"), encoding="utf-8")

    (check,) = check_project(root)

    assert check.result == "error"


@needs_docker
def test_check_project_symlinked_helper_loaded_from_elsewhere_is_an_error(project, tmp_path):
    source = textwrap.dedent("""\
        import pathlib
        import sys

        pathlib.Path("/tmp/helper.py").write_text("FACTOR = 2")
        sys.path.append("/tmp")
        import helper

        def double(n):
            return n * helper.FACTOR
        """)
    root = project(source)
    (root / "shared.py").write_text("FACTOR = 3\n", encoding="utf-8")
    (root / "src" / "helper.py").symlink_to(root / "shared.py")

    (check,) = check_project(root)

    assert check.result == "error"


@needs_docker
def test_check_project_environment_carries_no_proxy_or_host_variables(project):
    source = (
        "import os\n\ndef double(n):\n"
        "    leaked = [k for k, v in os.environ.items() if v and ('proxy' in k.lower() or k == 'USER')]\n"
        "    return n * 2 + len(leaked)\n"
    )

    (check,) = check_project(project(source))

    assert check.result == "pass"


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        pytest.param("requirements.txt", b"-r base.txt\n", "-r base.txt", id="include-line"),
        pytest.param("requirements.txt", b"\xff\xfe", "requirements.txt", id="not-utf8"),
        pytest.param("pyproject.toml", b"[project\n", "pyproject.toml", id="bad-toml"),
    ],
)
def test_check_project_dependency_file_it_cannot_install_is_named(project, name, content, reason):
    root = project("def double(n):\n    return n * 2\n")
    (root / name).write_bytes(content)

    (check,) = check_project(root)

    assert check.result is None
    assert reason in check.reason


def test_check_project_record_error_in_a_ledger_with_no_clauses_is_reported(project):
    root = project("def double(n):\n    return n * 2\n")
    (root / "maths.ledger.yaml").write_text(
        "version: 1\nexamples:\n  - { id: e1, clause: c1, given: {}, expect: {}, source: human }\n",
        encoding="utf-8",
    )

    (check,) = check_project(root)

    assert check.result == "record_error"


def test_check_project_spec_with_no_ledger_yet_does_not_stop_the_others(project):
    root = project("def double(n):\n    return n * 2\n")
    (root / "new.md").write_text("Rule.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: ['*.md']\nsource_roots: [src]\n", encoding="utf-8")
    (root / "maths.ledger.yaml").write_text("version: 1\n", encoding="utf-8")

    empty, missing = check_project(root)

    assert (empty.spec, empty.result, empty.reason) == ("maths.md", None, "no accepted clauses")
    assert (missing.spec, missing.result, missing.reason) == ("new.md", None, "no ledger beside it yet")


@pytest.fixture
def pricing_project(tmp_path):
    return Project(tmp_path / "project")


def test_check_one_spec_that_cannot_be_recorded_does_not_stop_the_next(pricing_project):
    (pricing_project.root / "bad.md").write_text("Rule.\n", encoding="utf-8")
    (pricing_project.root / "bad.ledger.yaml").write_text("version: [", encoding="utf-8")
    (pricing_project.root / "spec-ledger.yaml").write_text(
        "specs: [bad.md, pricing.md]\nsource_roots: [src]\n", encoding="utf-8"
    )

    bad, pricing = check_project(pricing_project.root, runner=wrong())

    assert (bad.spec, bad.result) == ("bad.md", "record_error")
    assert (pricing.spec, pricing.result) == ("pricing.md", "fail")
    assert load_failures(pricing_project.failures)


def test_check_unwritable_state_is_reported_and_keeps_the_failure(pricing_project):
    (pricing_project.root / ".spec-ledger").write_text(
        "a file where the directory should be", encoding="utf-8"
    )

    checks = pricing_project.check(wrong())

    assert [check.result for check in checks] == ["fail", "record_error"]
    assert load_failures(pricing_project.failures)


NOON = datetime.datetime(2026, 1, 2, 12, tzinfo=datetime.UTC)


def test_check_project_given_a_clock_records_its_time(pricing_project):
    pricing_project.check(wrong(), clock=lambda: NOON)

    (entry,) = load_failures(pricing_project.failures)
    assert entry.recorded_at == NOON.isoformat()


def test_check_project_given_a_seeded_random_source_draws_the_same_seeds(tmp_path):
    runners = (right(), right())

    for number, runner in enumerate(runners):
        Project(tmp_path / str(number)).check(runner, rng=random.Random(7))

    assert runners[0].seeds == runners[1].seeds


def test_check_project_dates_the_start_of_a_run_with_the_clock(tmp_path):
    project = Project(tmp_path / "project")
    project.check(wrong(), clock=lambda: datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC))

    # A run that started before the failure was recorded cannot clear it.
    project.check(right(), clock=lambda: datetime.datetime(2019, 1, 1, tzinfo=datetime.UTC))

    assert load_failures(project.failures)


def test_check_project_given_a_seeded_random_source_repeats_its_property_cases(tmp_path):
    runners = (FunctionRunner(double), FunctionRunner(double))

    for number, runner in enumerate(runners):
        project = Project(tmp_path / str(number))
        project.write(examples="", binding=BINDING, more=INVARIANT)
        project.check(runner, rng=random.Random(7))

    assert (runners[0].batches, runners[0].seeds) == (runners[1].batches, runners[1].seeds)


class LocalHarnessRunner:
    """Runs the real container script with this machine's Python, over a source root on disk."""

    source_modules: tuple[str, ...] = ("maths",)
    code_hash = "1" * 64
    build_hash = ""  # no build step: the fake compiles nothing

    def __init__(self, root):
        self.run_root = str(root)

    def environment_hash(self):
        return "local"

    def run(self, requests, seeds):
        settings = {"roots": [self.run_root], "source_modules": list(self.source_modules),
                    "case_seconds": 5, "random_seed": seeds.random}  # fmt: skip
        finished = subprocess.run(
            [sys.executable, "-I", container_runner.__file__, json.dumps(settings)],
            input="".join(f"{request}\n" for request in requests),
            capture_output=True, text=True, timeout=60,
        )  # fmt: skip
        started, *replies = finished.stdout.splitlines()
        assert json.loads(started) == {"started": True}
        return RunnerOutput(tuple(replies), None)


def test_run_input_of_an_unknown_type_is_refused_as_every_kit_does(tmp_path):
    (tmp_path / "maths.py").write_text("def same(n):\n    return n\n", encoding="utf-8")
    request = request_line("1", "maths:same", {"n": {"type": "complex", "value": "1j"}})

    (line,) = LocalHarnessRunner(tmp_path).run([request], Seeds(random=1, hash=1)).lines

    reply = json.loads(line)
    assert reply["outcome"] == "crash" and "unknown value type complex" in reply["detail"]


def test_check_clause_module_that_fails_to_import_names_the_module_and_the_error(tmp_path):
    # Regression: PR 57 finding 2, where the reason was "the reply does not say where maths was loaded from".
    source = tmp_path / "source"
    source.mkdir()
    (source / "maths.py").write_text("raise ValueError('no config found')\n", encoding="utf-8")
    ledger = write_ledger(tmp_path)

    check = check_clause(ledger, "c1", LocalHarnessRunner(source))

    assert check.result == "error"
    assert "import of maths failed: ValueError: no config found" in check.reason


def source_root(tmp_path, source):
    """A source root on disk that holds maths.py."""
    root = tmp_path / "source"
    root.mkdir()
    (root / "maths.py").write_text(source, encoding="utf-8")
    return root


def test_check_clause_plain_function_beside_a_module_named_like_a_standard_one_passes(tmp_path):
    # asyncio imports logging, so loading asyncio for every project would put the standard one in its place.
    root = source_root(tmp_path, "import logging\n\ndef double(n):\n    return n * logging.FACTOR\n")
    (root / "logging.py").write_text("FACTOR = 2\n", encoding="utf-8")
    runner = LocalHarnessRunner(root)
    runner.source_modules = ("maths", "logging")

    check = check_clause(write_ledger(tmp_path), "c1", runner)

    assert check.result == "pass", check.reason


METHOD_SOURCE = """\
import functools
from functools import partial


class Maths:
    def by_position(self, n, /):
        return n * 2

    held = partial(int, 42)

    @functools.cached_property
    def stored(self):
        return 42

    class Inner:
        pass
"""


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        pytest.param("by_position", "needs n by position", id="positional-only"),
        pytest.param("held", "not a method", id="callable-attribute"),
        pytest.param("stored", "not a method", id="cached-property"),
        pytest.param("Inner", "not a method", id="class"),
    ],
)
def test_run_attribute_that_is_not_callable_by_name_cannot_start(tmp_path, name, reason):
    request = json.dumps(
        {"id": "1", "call": f"maths:Maths.{name}", "inputs": {"n": {"type": "int", "value": "1"}}}
    )
    runner = LocalHarnessRunner(source_root(tmp_path, METHOD_SOURCE))

    (reply,) = runner.run([request], Seeds(random=1, hash=1)).lines

    assert reason in json.loads(reply)["cannot_start"]
