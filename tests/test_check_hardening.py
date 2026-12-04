"""Cases found in review of the judge and the runner, beyond the owner-approved oracle tests."""

import json
import shutil
import textwrap

import pytest

from spec_ledger import cli
from spec_ledger.checks import ClauseCheck, binding_hash, check_clause, check_project
from spec_ledger.ledger import load_ledger
from spec_ledger.records import record_errors
from spec_ledger.report import Report
from spec_ledger.runner import CannotStart, RunnerOutput

needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")


def write_ledger(root, output="{ type: int }", expect="42", more="", n="21", input_type="{ type: int }"):
    path = root / "maths.ledger.yaml"
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        "    anchor: { file: maths.md, headings: [], hash: abc }\n    binding:\n"
        f"      call: maths:double\n      inputs: {{ n: {input_type} }}\n"
        f"      outputs: {{ out: {output} }}\n      errors: [TypeError]\n"
        "CONFIRMED"
        f"examples:\n  - {{ id: e1, clause: c1, given: {{ n: {n} }}, expect: {{ out: {expect} }}, source: human }}\n"
        f"{more}"
    )
    path.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(load_ledger(path).clauses[0].binding)
    path.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return load_ledger(path)


class ScriptedRunner:
    """Answers each run with the next step: a returned int, or "cannot start"."""

    run_root = "/run/source"
    source_modules = ("maths",)

    def __init__(self, *steps):
        self.steps = list(steps)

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


@pytest.mark.parametrize(
    ("input_type", "n"),
    [
        pytest.param("{ type: list, items: { type: int, min: 0 } }", "[-5]", id="list-item-bound"),
        pytest.param("{ type: record, fields: { a: { type: int, max: 1 } } }", "{ a: 2 }", id="field-bound"),
        pytest.param("{ type: optional, of: { type: int, min: 0 } }", "-1", id="optional-bound"),
        pytest.param("{ type: optional, of: { type: float, max: NaN } }", "1", id="nested-nan-bound"),
    ],
)
def test_record_errors_bounds_apply_inside_composite_types(tmp_path, input_type, n):
    ledger = write_ledger(tmp_path, input_type=input_type, n=n)

    assert record_errors(ledger)


@pytest.mark.parametrize(
    "more",
    [
        pytest.param("invariants:\n  - { id: i1, clause: c9, text: out > 0 }\n", id="invariant-clause"),
        pytest.param("decisions:\n  - { id: d1, clause: c9, outcome: either }\n", id="decision-clause"),
        pytest.param(SECOND.replace("source: human", "source: 'decision:nope'"), id="source-decision"),
    ],
)
def test_record_errors_reference_to_a_missing_record_is_reported(tmp_path, more):
    assert record_errors(write_ledger(tmp_path, more=more))


def test_record_errors_floats_equal_at_their_precision_do_not_contradict(tmp_path):
    second = "  - { id: e2, clause: c1, given: { n: 21 }, expect: { out: 0.124 }, source: human }\n"

    ledger = write_ledger(tmp_path, output="{ type: float, places: 2 }", expect="0.121", more=second)

    assert record_errors(ledger) == []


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
            "    try:\n        time.sleep(3)\n    except:\n        pass\n    return n * 2\n", id="catches-timeout"
        ),
        pytest.param("    os._exit(125)\n", id="exits-with-docker-status"),
        pytest.param("    fd = os.open('/proc/1/fd/1', os.O_WRONLY)\n    while True:\n        os.write(fd, b'x' * 65536)\n", id="floods-output"),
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


@pytest.mark.parametrize(("arguments", "expected"), [([], 0), (["--strict"], 1)], ids=["default", "strict"])
def test_main_check_pass_with_an_unchecked_field_fails_only_when_strict(monkeypatch, tmp_path, arguments, expected):
    passed = ClauseCheck("c1", "pass", "1 of 1 examples", ("discount",), spec="maths.md")
    monkeypatch.setattr(cli, "check_project", lambda root: [passed])
    monkeypatch.setattr(cli, "report_project", lambda root: Report((), (), (), 0))

    assert cli.main(["check", str(tmp_path), *arguments]) == expected
