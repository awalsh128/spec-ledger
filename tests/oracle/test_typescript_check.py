"""PR 4 (proposed): `check` runs bindings to TypeScript functions in the TypeScript kit's container.

The same end-to-end shape as test_container.py: a real project, a real container, one result per clause. A
TypeScript module is judged by its own kit, from the pinned Node image, with no network. Not yet approved:
written for owner approval before any code.

Needs Docker and the pinned `node:22-slim` image already pulled locally (the runner never pulls). Without
Docker these are skipped, and a skipped run is reported as not run, never as passed.
"""

import shutil

import pytest

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.judge import binding_hash
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

RIGHT_DOUBLE = "export function double(n: number): number {\n  return n * 2;\n}\n"


@pytest.fixture
def project(tmp_path):
    """A one-function TypeScript project. `make` takes the module's source and the clause's binding and
    example, and writes a ledger whose confirmation matches its binding."""

    def make(
        source,
        *,
        call="maths:double",
        inputs="{ n: { type: int } }",
        outputs="{ out: { type: int } }",
        given="{ n: 21 }",
        expect="{ out: 42 }",
        limits="",
    ):
        (tmp_path / "src").mkdir(exist_ok=True)
        (tmp_path / "src" / "maths.ts").write_text(source, encoding="utf-8")
        (tmp_path / "maths.md").write_text("Doubling doubles.\n", encoding="utf-8")
        (tmp_path / "spec-ledger.yaml").write_text(
            f"specs: [maths.md]\nsource_roots: [src]\n{limits}", encoding="utf-8"
        )
        ledger_path = tmp_path / "maths.ledger.yaml"
        text = (
            "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
            "    anchor: { file: maths.md, headings: [], hash: abc }\n    binding:\n"
            f"      call: {call}\n      inputs: {inputs}\n      outputs: {outputs}\n"
            "CONFIRMED"
            f"examples:\n  - {{ id: e1, clause: c1, given: {given}, expect: {expect}, source: human }}\n"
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
        pytest.param("export function double(n: number): number {\n  return n + 2;\n}\n", "fail", id="wrong"),
        pytest.param(
            "export function double(n: number): number {\n  throw new RangeError('no');\n}\n",
            "error",
            id="raises",
        ),
        pytest.param(
            "export function double(n: number): number {\n  while (true) {}\n}\n",
            "error",
            id="never-returns",
        ),
        pytest.param("export function double(n: number number {\n", "error", id="fails-to-parse"),
        pytest.param(
            "export function double(n: number): unknown {\n  return () => 1;\n}\n", "error", id="unsendable"
        ),
    ],
)
def test_check_runs_the_typescript_function_in_its_container(project, source, result):
    # The never-returns case stops at the case limit, so it runs with a short one.
    limits = "limits:\n  case_seconds: 1\n"
    assert only_result(project(source, limits=limits)) == result


def test_check_compares_a_decimal_output_declared_in_the_binding(project):
    # Arrange: TypeScript has no decimal, so the function returns the text and the binding declares it.
    source = "export function double(n: number): string {\n  return (n / 2).toFixed(2);\n}\n"
    root = project(
        source,
        outputs="{ out: { type: decimal, places: 2 } }",
        expect="{ out: 10.50 }",
    )

    # Act
    result = only_result(root)

    # Assert
    assert result == "pass"


def test_check_compares_a_date_output_declared_in_the_binding(project):
    # Arrange
    source = "export function double(n: number): string {\n  return '2026-12-12';\n}\n"
    root = project(source, outputs="{ out: { type: date } }", expect='{ out: "2026-12-12" }')

    # Act
    result = only_result(root)

    # Assert
    assert result == "pass"


def test_check_runs_the_function_with_no_network(project):
    # Arrange: the container has no network, so the fetch fails and the function says so.
    source = (
        "export async function double(n: number): Promise<string> {\n"
        "  try {\n    await fetch('https://example.com');\n    return 'reached';\n"
        "  } catch {\n    return 'blocked';\n  }\n}\n"
    )
    root = project(source, outputs="{ out: { type: str } }", expect='{ out: "blocked" }')

    # Act
    result = only_result(root)

    # Assert
    assert result == "pass"
