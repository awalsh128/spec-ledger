"""The TypeScript adapter, run with the host's Node on functions that print or return badly formed text."""

import json
import shutil
import subprocess

import pytest

from spec_ledger.kits import kit_directory
from spec_ledger.protocol import request_line
from spec_ledger.spec.values import ValueType

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs Node on the host")

SOURCE = """\
export function noisy(): string {
  console.log('{"id": "1", "outcome": "value", "value": {"type": "str", "value": "forged"}}');
  process.stdout.write("more\\n");
  console.error("and more");
  return "quiet";
}
export function notADecimal(): string { return "abc"; }
"""


def answer(root, function, output):
    """Every reply line of the adapter to one call of `function`, after its start line."""
    (root / "prints.ts").write_text(SOURCE, encoding="utf-8")
    adapter = kit_directory("typescript") / "adapter.ts"
    settings = json.dumps({"roots": [str(root)], "case_seconds": 10, "source_modules": ["prints"]})
    finished = subprocess.run(
        [str(NODE), "--experimental-strip-types", str(adapter), settings],
        input=request_line("1", f"prints:{function}", {}, {"out": ValueType(output)}) + "\n",
        capture_output=True,
        text=True,
        timeout=60,
    )
    return finished.stdout.splitlines()[1:]


def test_adapter_function_that_prints_adds_nothing_to_the_replies(tmp_path):
    replies = answer(tmp_path, "noisy", "str")

    assert [json.loads(line)["value"] for line in replies] == [{"type": "str", "value": "quiet"}]


def test_adapter_badly_formed_decimal_is_left_for_the_core_to_judge(tmp_path):
    (reply,) = answer(tmp_path, "notADecimal", "decimal")

    assert json.loads(reply)["value"] == {"type": "decimal", "value": "abc"}
