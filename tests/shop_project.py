"""The shop project the search and command line tests start from: one confirmed clause with one example."""

from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.judging.checks import binding_hash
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

# A dismissed question, to append to the ledger.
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

INCLUSIVE = "def fee(total):\n    return 0 if total >= 100 else 5\n"


def write_shop(tmp_path):
    """Write the project under `tmp_path` and return its folder."""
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


class FakeSampler:
    """Hands out the given sources in turn, as fenced code."""

    identity = "fake"

    def __init__(self, *sources, tool_calls=()):
        self.sources = sources
        self.tool_calls = tool_calls
        self.prompts = []

    def sample(self, prompt):
        source = self.sources[len(self.prompts) % len(self.sources)]
        self.prompts.append(prompt)
        return Sample(f"Here it is.\n```python\n{source}```\n", self.tool_calls)
