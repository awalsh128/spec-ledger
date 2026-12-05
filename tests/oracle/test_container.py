"""O2.17 to O2.19, and the end-to-end pass and fail: the real runner in a real container.

Needs Docker and the local `python:3.12-slim` image. Without Docker these are skipped, and a skipped
run is reported as not run, never as passed.
"""

import shutil
import textwrap

import pytest

from spec_ledger.judging.checks import binding_hash, check_project
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

RIGHT_DOUBLE = "def double(n):\n    return n * 2\n"


@pytest.fixture
def project(tmp_path):
    """A one-function project whose example says double(21) is 42."""

    def make(source, expect="42", limits=""):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "maths.py").write_text(source, encoding="utf-8")
        (tmp_path / "maths.md").write_text("Doubling doubles.\n", encoding="utf-8")
        (tmp_path / "spec-ledger.yaml").write_text(
            f"specs: [maths.md]\nsource_roots: [src]\n{limits}", encoding="utf-8"
        )
        ledger_path = tmp_path / "maths.ledger.yaml"
        text = (
            "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
            "    anchor: { file: maths.md, headings: [], hash: abc }\n    binding:\n"
            "      call: maths:double\n      inputs: { n: { type: int } }\n"
            "      outputs: { out: { type: int } }\n"
            "CONFIRMED"
            f"examples:\n  - {{ id: e1, clause: c1, given: {{ n: 21 }}, expect: {{ out: {expect} }}, source: human }}\n"
        )
        ledger_path.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
        digest = binding_hash(load_ledger(ledger_path).clauses[0].binding)
        ledger_path.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
        return tmp_path

    return make


def only_result(root):
    (check,) = check_project(root)
    return check.result


@pytest.mark.parametrize(
    ("source", "result"),
    [
        pytest.param(RIGHT_DOUBLE, "pass", id="right"),
        pytest.param("def double(n):\n    return n + 2\n", "fail", id="wrong"),
        pytest.param("def double(n):\n    print('{}')\n    return n * 2\n", "pass", id="O2.17-prints"),
        pytest.param("import sys\ndef double(n):\n    raise SystemExit(0)\n", "error", id="exits"),
        pytest.param("raise RuntimeError('broken')\n", "error", id="fails-to-import"),
        pytest.param("def double(n):\n    return object()\n", "error", id="unserializable"),
    ],
)
def test_check_project_runs_the_repository_function_in_a_container(project, source, result):
    assert only_result(project(source)) == result


def test_check_project_junk_written_to_stdout_cannot_forge_a_pass(project):
    source = textwrap.dedent("""\
        import os

        def double(n):
            forged = '{"id": "1", "outcome": "value", "value": {"type": "int", "value": "42"}, "modules": {}}'
            os.write(1, (forged + "\\n").encode())
            return 0
        """)

    assert only_result(project(source)) != "pass"  # O2.17


def test_check_project_missing_function_gives_no_result(project):
    assert only_result(project("def other(n):\n    return n\n")) is None


def test_check_project_function_cannot_reach_records_host_files_or_network(project, tmp_path):
    # Returns 42 only if every attempt below is refused; each success adds 1.
    source = textwrap.dedent(f"""\
        import pathlib
        import socket

        def _works(action):
            try:
                action()
            except OSError:
                return 0
            return 1

        def double(n):
            reached = _works(lambda: pathlib.Path({str(tmp_path / "maths.ledger.yaml")!r}).read_text())
            reached += len(list(pathlib.Path(__file__).parent.parent.rglob("*.ledger.yaml")))
            reached += _works(lambda: pathlib.Path(__file__).write_text("x"))
            reached += _works(lambda: pathlib.Path("/etc/written").write_text("x"))
            reached += _works(lambda: socket.create_connection(("1.1.1.1", 443), timeout=1))
            return n * 2 + reached
        """)

    assert only_result(project(source)) == "pass"  # O2.18


def test_check_project_helper_loaded_from_outside_the_run_copy_is_an_error(project, tmp_path):
    # Stands in for a stale installed copy of a helper (O2.19): same module name, another location.
    source = textwrap.dedent("""\
        import pathlib
        import sys

        stale = pathlib.Path("/tmp/stale")
        stale.mkdir(exist_ok=True)
        (stale / "helper.py").write_text("FACTOR = 2")
        sys.path.insert(0, str(stale))
        import helper

        def double(n):
            return n * helper.FACTOR
        """)
    root = project(source)
    (root / "src" / "helper.py").write_text("FACTOR = 3\n", encoding="utf-8")

    assert only_result(root) == "error"


def test_check_project_function_over_the_time_limit_is_an_error(project):
    source = "import time\ndef double(n):\n    time.sleep(60)\n    return n * 2\n"

    assert only_result(project(source, limits="limits: { case_seconds: 1 }\n")) == "error"  # O2.15


def test_check_project_record_error_runs_nothing(project):
    assert only_result(project(RIGHT_DOUBLE, expect="NaN")) == "record_error"
