"""The sampling prompt and the reply's code."""

import pytest

from spec_ledger.ambiguity.sampler import build_prompt, extract_code
from spec_ledger.judging.checks import binding_hash
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec
from support import first_binding

LEDGER = """\
version: 1
clauses:
  - id: c1
    text: Orders of 100 or more ship free.
    anchor: { file: shipping.md, headings: [], hash: HASH }
    binding:
      call: shipping:fee
      inputs:
        total: { type: int, min: 0, max: 1000 }
      outputs:
        fee: { type: int }
      errors: [BadTotal]
CONFIRMEDexamples:
  - { id: e1, clause: c1, given: { total: 50 }, expect: { fee: 5 }, source: human }
"""


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "shop"
    root.mkdir()
    (root / "shipping.md").write_text("Orders of 100 or more ship free.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [shipping.md]\nsource_roots: [src]\n", encoding="utf-8")
    ledger = root / "shipping.ledger.yaml"
    anchor = read_spec("Orders of 100 or more ship free.\n").clauses[0].hash
    written = LEDGER.replace("HASH", anchor)
    ledger.write_text(written.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(ledger))
    ledger.write_text(written.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return root


def test_build_prompt_holds_the_signature_clauses_and_records_and_no_repository_code(project):
    (project / "src").mkdir()
    (project / "src" / "shipping.py").write_text("SECRET_IMPLEMENTATION = 1\n", encoding="utf-8")
    ledger = load_ledger(project / "shipping.ledger.yaml")

    prompt = build_prompt(ledger, "c1", variant=0)

    for part in (
        "def fee(total: int)",
        "Orders of 100 or more ship free.",
        "BadTotal",
        "total: 50",
        "fee: 5",
    ):
        assert part in prompt
    assert "SECRET_IMPLEMENTATION" not in prompt


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("```python\nx = 1\n```", "x = 1\n"),
        ("a\n```\nx = 1\n```\nb", "x = 1\n"),
        ("no code here", None),
        ("```python\na\n```\n```python\nb\n```", None),
    ],
)
def test_extract_code_takes_exactly_one_fenced_block(text, code):
    assert extract_code(text) == code


DISMISSED = """\
decisions:
  - id: d1
    clause: c1
    outcome: either
    witness: { given: { total: 100 } }
    readings:
      - { name: free, output: { fee: 0 } }
      - { name: paid, output: { fee: 5 } }
"""


def test_build_prompt_leaves_out_stale_decisions(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(
        path.read_text() + DISMISSED.replace("outcome: either", "outcome: either\n    stale: true")
    )

    assert "decided" not in build_prompt(load_ledger(path), "c1", variant=0)
