"""`search` says how many candidates gave each reading, and compares candidates for a call in any language.

A candidate is a plain Python function whatever language the project is in, so the form of the binding's
module and name must not decide whether it can run. It is named by the call's last name: `fee` for
`lib/price:shop::fee`. The project's own code is never read, so these projects hold none.
"""

import shutil

import pytest

from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.search import COMPLETED, search_project
from spec_ledger.cli import main
from spec_ledger.judging.checks import binding_hash
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

SPEC = "Orders of 100 or more ship free.\n"
LEDGER = """\
version: 1
clauses:
  - id: c1
    text: Orders of 100 or more ship free.
    anchor: {{ file: spec.md, headings: [], hash: {anchor} }}
    binding:
      call: "{call}"
      inputs: {{ total: {{ type: int, min: 0, max: 1000 }} }}
      outputs: {{ fee: {{ type: int }} }}
{confirmed}examples:
  - {{ id: e1, clause: c1, given: {{ total: 50 }}, expect: {{ fee: 5 }}, source: human }}
"""
# The candidates part at 100, which the example does not settle.
FREE_FROM_100 = "def {name}(total):\n    return 0 if total >= 100 else 5\n"
FREE_ABOVE_100 = "def {name}(total):\n    return 0 if total > 100 else 5\n"


class DisagreeingSampler:
    """Stands where the model stands: its candidates alternate between the two readings."""

    identity = "fake"

    def __init__(self, name):
        self.name = name  # the function the candidates define
        self.sessions = 0

    def sample(self, prompt):
        source = (FREE_FROM_100, FREE_ABOVE_100)[self.sessions % 2]
        self.sessions += 1
        return Sample(f"```python\n{source.format(name=self.name)}```\n")


@pytest.fixture
def project_bound_to(tmp_path):
    """A project whose one clause has a confirmed binding to the given call."""

    def make(call):
        ledger = tmp_path / "spec.ledger.yaml"
        written = {"anchor": read_spec(SPEC).clauses[0].hash, "call": call}
        (tmp_path / "spec.md").write_text(SPEC, encoding="utf-8")
        config = "specs: [spec.md]\nsource_roots: [src]\n"
        (tmp_path / "spec-ledger.yaml").write_text(config, encoding="utf-8")
        ledger.write_text(LEDGER.format(**written, confirmed=""), encoding="utf-8")
        digest = binding_hash(load_ledger(ledger).clauses[0].binding)
        confirmed = f"      confirmed: {digest}\n"
        ledger.write_text(LEDGER.format(**written, confirmed=confirmed), encoding="utf-8")
        return tmp_path

    return make


def test_search_prints_how_many_candidates_gave_each_reading(project_bound_to, capsys):
    project = project_bound_to("shipping:fee")

    main(["search", str(project), "--candidates", "4", "--yes"], sampler=DisagreeingSampler("fee"))

    assert "total=100: fee=0 (2); fee=5 (2)" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("call", "name"),
    [
        pytest.param(".:Fee", "Fee", id="go-package-at-the-top"),
        pytest.param("internal/rates:Fee", "Fee", id="go-package-in-a-folder"),
        pytest.param("lib/price:fee", "fee", id="cpp-header-in-a-folder"),
        pytest.param("lib/price:shop::fee", "fee", id="cpp-function-in-a-namespace"),
    ],
)
def test_search_compares_candidates_for_a_call_in_any_language(project_bound_to, call, name):
    project = project_bound_to(call)

    (result,) = search_project(project, DisagreeingSampler(name), count=2)

    assert (result.state, result.usable) == (COMPLETED, 2)
    assert [found.inputs for found in result.disagreements] == [{"total": "100"}]
