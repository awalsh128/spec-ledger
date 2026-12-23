"""The sampling prompt and the reply's code."""

import pytest

from shop_project import DISMISSED
from spec_ledger.ambiguity.sampler import build_prompt, extract_code
from spec_ledger.spec.ledger import load_ledger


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
        ("~~~python\nx = 1\n~~~", "x = 1\n"),
        ("````\nx = 1\n````", "x = 1\n"),
        ("1. Here:\n\n   ```python\n   x = 1\n   ```", "x = 1\n"),
        ("```python\nx = 1\ny =", None),  # the reply was cut off
    ],
)
def test_extract_code_takes_exactly_one_fenced_block(text, code):
    assert extract_code(text) == code


def test_build_prompt_leaves_out_stale_decisions(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(
        path.read_text() + DISMISSED.replace("outcome: either", "outcome: either\n    stale: true")
    )

    assert "decided" not in build_prompt(load_ledger(path), "c1", variant=0)
