"""D-214 PR 3, proposed: a TypeScript kit that checks bindings to exported TypeScript functions through the same
protocol as the Python kit, and drafts bindings from .ts files.

Adapter tests run the kit's adapter.ts with Node (skipped when Node is not installed). They pin the wire codec
for the tagged values the Python kit already uses: unknown request fields and unknown value tags are refused
as crashes, a thrown error is named, a value TypeScript cannot encode is unserializable, a case past its limit
is a timeout, and a missing function is cannot_start. Not yet approved: written for owner approval before code.

New names these tests expect:
  kits/typescript/kit.toml with grammar "tree_sitter_typescript:language_typescript"
  kits/typescript/signatures.scm (exported plain functions only)
  kits/typescript/adapter.ts, run as: node --experimental-strip-types adapter.ts <settings-json>
  the request may carry "outputs": {name: declared type} (see the PR 3 summary, decision A).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.setup import draft_binding
from spec_ledger.signatures import functions_in

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node is not installed")

PRICING = """\
export function price(subtotal: string, coupon: number, eligible: boolean): string {
  return subtotal;
}

function helper(x: number): number {
  return x;
}

export const arrow = (x: number): number => x;

export async function later(x: number): Promise<number> {
  return x;
}

export class Box {
  method(x: number): number {
    return x;
  }
}
"""

SETTINGS = {"case_seconds": 1, "random_seed": 1, "source_modules": ["pricing"]}


@pytest.fixture
def roots(tmp_path):
    """A source root with pricing.ts and a helper module that throws, one level down."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "pricing.ts").write_text(PRICING, encoding="utf-8")
    (source / "faults.ts").write_text(
        "export function boom(x: string): string {\n  throw new RangeError('no coupon: ' + x);\n}\n"
        "export function giveUp(): unknown {\n  return () => 1;\n}\n"
        "export function spin(): number {\n  while (true) {}\n}\n"
        "export function nothing(): void {}\n",
        encoding="utf-8",
    )
    return source


def tagged(kind, value):
    return {"type": kind, "value": value}


def run_adapter(root, requests):
    """Send the request lines to the adapter and return the reply objects after its start line."""
    settings = {**SETTINGS, "roots": [str(root)]}
    adapter = kit_directory("typescript") / "adapter.ts"
    lines = "".join(json.dumps(request) + "\n" for request in requests)
    done = subprocess.run(
        [NODE, "--experimental-strip-types", str(adapter), json.dumps(settings)],
        input=lines,
        capture_output=True,
        text=True,
        timeout=60,
    )
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert replies[0] == {"started": True}
    return replies[1:]


def case(case_id, call, inputs):
    return {"id": case_id, "call": call, "inputs": inputs}


# --- the kit and its drafting (no Node needed) -------------------------------------------------------------


def test_typescript_kit_loads_and_names_its_grammar_and_query():
    # Arrange
    directory = kit_directory("typescript")

    # Act
    kit = load_kit(directory)

    # Assert
    assert (kit.name, kit.extensions) == ("typescript", (".ts",))
    assert kit.grammar == "tree_sitter_typescript:language_typescript"
    assert kit.signatures == "signatures.scm"


def test_typescript_functions_in_reads_only_exported_plain_functions():
    # Arrange: helper is not exported; arrow, later (async) and the class method are not plain exports.
    kit = load_kit(kit_directory("typescript"))

    # Act
    found = functions_in(PRICING.encode(), kit)

    # Assert
    assert [each.name for each in found] == ["price"]


def test_typescript_functions_in_reads_parameter_and_return_annotations():
    # Arrange
    kit = load_kit(kit_directory("typescript"))

    # Act
    (price,) = functions_in(PRICING.encode(), kit)

    # Assert
    assert [(each.name, each.annotation) for each in price.parameters] == [
        ("subtotal", "string"),
        ("coupon", "number"),
        ("eligible", "boolean"),
    ]
    assert price.returns == "string"


def test_draft_binding_finds_a_typescript_module_by_its_extension(tmp_path):
    # Arrange
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "pricing.ts").write_text(PRICING, encoding="utf-8")
    (tmp_path / "spec.md").write_text("Pricing.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [spec.md]\nsource_roots: [src]\n", encoding="utf-8")

    # Act
    draft = draft_binding(tmp_path, "pricing:price")

    # Assert: string is str, boolean is bool, number is left for the person (TODO) because it may be int or float.
    assert "    subtotal: { type: str }\n" in draft
    assert "    coupon: { type: TODO }\n" in draft
    assert "    eligible: { type: bool }\n" in draft
    assert "    result: { type: str }" in draft


# --- the adapter (Node) --------------------------------------------------------------------------------------


@needs_node
def test_adapter_passes_a_decimal_input_as_its_canonical_string(roots):
    # Arrange
    request = case("1", "pricing:price", {"subtotal": tagged("decimal", "200.00"), "coupon": tagged("int", "20"),
                                         "eligible": tagged("bool", True)})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["id"] == "1" and reply["outcome"] == "value"
    assert reply["value"] == tagged("str", "200.00")
    assert reply["modules"] == {"pricing": str(roots / "pricing.ts")}


@needs_node
def test_adapter_tags_a_returned_string_as_declared_when_outputs_are_sent(roots):
    # Arrange: the request says the output is a decimal; the adapter must tag it so, not as str.
    request = {**case("1", "pricing:price", {"subtotal": tagged("decimal", "200.00"),
                                             "coupon": tagged("int", "20"), "eligible": tagged("bool", True)}),
               "outputs": {"result": {"type": "decimal"}}}

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["value"] == tagged("decimal", "200.00")


@needs_node
def test_adapter_refuses_a_request_with_an_unknown_field_as_a_crash(roots):
    # Arrange
    request = {**case("1", "pricing:price", {}), "extra": "keep?"}

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["outcome"] == "crash"


@needs_node
def test_adapter_refuses_an_input_with_an_unknown_tag_as_a_crash(roots):
    # Arrange
    request = case("1", "pricing:price", {"subtotal": tagged("money", "1.00"), "coupon": tagged("int", "0"),
                                         "eligible": tagged("bool", False)})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["outcome"] == "crash"


@needs_node
def test_adapter_refuses_an_int_it_cannot_represent_as_a_crash(roots):
    # Arrange: 2^53 + 1 is not a safe JavaScript number.
    request = case("1", "pricing:price", {"subtotal": tagged("str", "x"), "coupon": tagged("int", "9007199254740993"),
                                         "eligible": tagged("bool", True)})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["outcome"] == "crash"


@needs_node
def test_adapter_reports_a_thrown_error_by_its_name(roots):
    # Arrange
    request = case("1", "faults:boom", {"x": tagged("str", "SAVE10")})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["outcome"] == "error" and reply["error"] == "RangeError"


@needs_node
def test_adapter_reports_a_value_it_cannot_encode_as_unserializable(roots):
    # Arrange: giveUp returns a function.
    request = case("1", "faults:giveUp", {})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["outcome"] == "unserializable"


@needs_node
def test_adapter_returns_none_for_a_function_that_returns_nothing(roots):
    # Arrange
    request = case("1", "faults:nothing", {})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["outcome"] == "value"
    assert reply["value"] == {"type": "none"}


@needs_node
def test_adapter_reports_a_case_past_its_limit_as_a_timeout(roots):
    # Arrange: spin never returns; the limit is one second.
    request = case("1", "faults:spin", {})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert reply["outcome"] == "timeout"


@needs_node
def test_adapter_reports_a_missing_function_as_cannot_start(roots):
    # Arrange
    request = case("1", "pricing:discount", {})

    # Act
    (reply,) = run_adapter(roots, [request])

    # Assert
    assert "cannot_start" in reply
