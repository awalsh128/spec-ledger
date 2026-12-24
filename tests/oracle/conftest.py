"""Shared setup for the oracle tests: a demo ledger and a fake runner at the process boundary.

The fake stands where the container stands. It receives the request lines the judge sends and answers
with reply lines, so every judging rule is tested without Docker.
"""

import json

import pytest

from spec_ledger.judging.checks import binding_hash
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.runners.runner import RunnerOutput

RUN_ROOT = "/run/source"

DEMO_BINDING = """\
      call: pricing:price
      inputs:
        tier: { type: enum, values: [standard, gold] }
        subtotal: { type: decimal, places: 2, min: 0, max: 10000 }
        coupon_pct: { type: int, min: 0, max: 100 }
      outputs:
        total: { type: decimal, places: 2 }
        discount: { type: decimal, places: 2 }
      errors: [InvalidCoupon]
"""

DEMO_EXAMPLE = """\
  - id: e1
    clause: c1
    given: { tier: gold, subtotal: 200.00, coupon_pct: 20 }
    expect: { total: 144.00, discount: 56.00 }
    source: human
"""


def decimal(text):
    return {"type": "decimal", "value": text}


def record(**fields):
    return {"type": "dict", "value": fields}


def value_reply(value):
    return {"outcome": "value", "value": value}


def error_reply(name):
    return {"outcome": "error", "error": name}


RIGHT_REPLY = value_reply(record(total=decimal("144.00"), discount=decimal("56.00")))


class FakeRunner:
    """Answers each case with the next of `replies`; the last one repeats."""

    run_root = RUN_ROOT
    source_modules = ("pricing", "rounding")
    build_hash = ""  # no build step: the fake compiles nothing

    def __init__(self, *replies, modules=None):
        self.replies = list(replies) or [RIGHT_REPLY]
        self.modules = modules or {"pricing": f"{RUN_ROOT}/pricing.py"}
        self.requests = []
        self.seeds = []

    def run(self, requests, seeds):
        self.seeds.append(seeds)
        lines = []
        for line in requests:
            request = json.loads(line)
            self.requests.append(request)
            reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
            lines.append(json.dumps({"id": request["id"], "modules": self.modules, **reply}))
        return RunnerOutput(lines=tuple(lines), failure=None)


@pytest.fixture
def project(tmp_path):
    """One spec, its confirmed ledger and one source file on disk. A file may define its own `project`."""
    from projects import Project  # here because projects.py imports this file

    return Project(tmp_path / "project")


@pytest.fixture
def server(project):
    """The project's review server, whose runner doubles. A file may define its own `server`."""
    from functions import FunctionRunner, double  # here because both files import this one
    from projects import serving

    with serving(project.root, runner=FunctionRunner(double)) as found:
        yield found


@pytest.fixture
def make_ledger(tmp_path):
    """Build a ledger through the real loader, with the binding confirmed unless told otherwise."""

    def make(binding=DEMO_BINDING, examples=DEMO_EXAMPLE, confirmed=True):
        head = (
            "version: 1\nclauses:\n  - id: c1\n    text: Gold members get 10% off.\n"
            "    anchor: { file: pricing.md, headings: [Pricing], hash: abc }\n    binding:\n"
        )
        tail = f"examples:\n{examples}" if examples else ""
        path = tmp_path / "pricing.ledger.yaml"
        path.write_text(head + binding + tail, encoding="utf-8")
        if confirmed:
            digest = binding_hash(load_ledger(path).clauses[0].binding)
            path.write_text(head + binding + f"      confirmed: {digest}\n" + tail, encoding="utf-8")
        return load_ledger(path)

    return make
