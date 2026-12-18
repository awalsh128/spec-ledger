"""The C++ adapter's choice of a glue row, with the adapter and the glue compiled by the host's g++. The pinned
image compiles them in test_cpp_check.py; this covers what a request alone decides."""

import json
import shutil
import subprocess

import pytest
from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.runners.glue import generate
from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import ValueType

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="needs g++ on the host")

HEADER = "int price(int subtotal, int coupon);\n"
SOURCE = '#include "pricing.h"\nint price(int subtotal, int coupon) { return subtotal - coupon; }\n'
CALL = "pricing:price"
WRONG_NAMES = {"total": "int", "coupon": "int"}
RIGHT_NAMES = {"subtotal": "int", "coupon": "int"}
COMPILE_SECONDS = 90


def binding(inputs):
    return Binding(
        call=CALL,
        inputs={name: ValueType(kind) for name, kind in inputs.items()},
        outputs={"out": ValueType("int")},
        errors=(),
        confirmed=None,
    )


def request(identifier, inputs):
    tagged = {name: {"type": "int", "value": str(value)} for name, value in inputs.items()}
    return json.dumps({"id": identifier, "call": CALL, "inputs": tagged})


def replies(tmp_path, bindings, requests):
    """What the adapter answers to `requests` when it is built for `bindings`, without its start line."""
    kit = kit_directory("cpp")
    source_root = tmp_path / "src"
    source_root.mkdir()
    (source_root / "pricing.h").write_text(HEADER, encoding="utf-8")
    (source_root / "pricing.cpp").write_text(SOURCE, encoding="utf-8")
    glue = tmp_path / "glue.cpp"
    glue.write_text(generate(load_kit(kit), tmp_path, ["src"], bindings).source, encoding="utf-8")
    adapter = tmp_path / "adapter"
    sources = [kit / "adapter.cpp", glue, source_root / "pricing.cpp"]
    subprocess.run(
        ["g++", "-std=c++20", "-w", f"-I{kit}", f"-I{source_root}", "-o", adapter, *sources],
        check=True,
        timeout=COMPILE_SECONDS,
    )
    settings = json.dumps({"roots": [str(source_root)], "case_seconds": 5})
    finished = subprocess.run(
        [adapter, settings], input="".join(f"{line}\n" for line in requests), capture_output=True, text=True, timeout=30
    )
    return [json.loads(line) for line in finished.stdout.splitlines()][1:]


@pytest.mark.parametrize(
    "inputs_in_order",
    [(WRONG_NAMES, RIGHT_NAMES), (RIGHT_NAMES, WRONG_NAMES)],
    ids=["refused_binding_first", "refused_binding_last"],
)
def test_handle_two_bindings_of_one_function_answers_each_by_its_own_inputs(tmp_path, inputs_in_order):
    bindings = tuple(binding(inputs) for inputs in inputs_in_order)

    refused, called = replies(
        tmp_path,
        bindings,
        [request("wrong", {"total": 50, "coupon": 8}), request("right", {"subtotal": 50, "coupon": 8})],
    )

    assert "inputs (coupon, total) are not the parameters of price" in refused["cannot_start"]
    assert (called["id"], called["outcome"], called["value"]) == ("right", "value", {"type": "int", "value": "42"})
