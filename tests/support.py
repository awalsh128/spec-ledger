"""Fakes and factories shared by several test modules. The approved oracle tests keep their own."""

import json
import subprocess
from pathlib import Path

import pytest

from spec_ledger.doctor import CommandResult
from spec_ledger.judging.checks import binding_hash, check_project
from spec_ledger.judging.report import report_project
from spec_ledger.runners.container_runner import decode, encode
from spec_ledger.runners.runner import CannotStart, RunnerOutput
from spec_ledger.spec.ledger import Binding, load_ledger
from spec_ledger.spec.reader import read_spec


def first_binding(path: Path) -> Binding:
    """The binding written under the first clause of the ledger at `path`."""
    ledger = load_ledger(path)
    return ledger.required_binding_of(ledger.clauses[0])


def _docker_answers() -> bool:
    """A stopped daemon skips the container tests, as a missing binary does."""
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


needs_docker = pytest.mark.skipif(not _docker_answers(), reason="Docker is not running")

OK = CommandResult(0, "")


class FakeMachine:
    """Answers by the command's first words; anything not listed cannot be started."""

    def __init__(
        self,
        git: CommandResult | None = OK,
        docker: CommandResult | None = OK,
        image: CommandResult | None = OK,
        network: bool = True,
    ):
        self.answers = {"git": git, "docker version": docker, "docker image": image}
        self.network = network
        self.reached: list[str] = []

    def run(self, command):
        key = command[0] if command[0] == "git" else " ".join(command[:2])
        return self.answers[key]

    def can_reach(self, host, port):
        self.reached.append(host)
        return self.network


RUN_ROOT = "/run/source"
CODE_1 = "1" * 64

# A pricing function with money in and out.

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
SPEC_TEXT = "# Pricing\n\nGold members get 10% off.\n"


def priced(total, discount):
    money = {
        name: {"type": "decimal", "value": value}
        for name, value in (("total", total), ("discount", discount))
    }
    return {"outcome": "value", "value": {"type": "dict", "value": money}}


RIGHT_REPLY = priced("144.00", "56.00")
WRONG_REPLY = priced("140.00", "60.00")


class HashedRunner:
    """Stands where the container stands: answers each case with the next reply, the last repeating."""

    run_root = RUN_ROOT
    source_modules = ("pricing", "rounding")
    code_hash = CODE_1
    build_hash = ""  # no build step: the fake compiles nothing

    def __init__(self, *replies):
        self.replies = list(replies)
        self.seeds = []

    def environment_hash(self):
        return "image-1"

    def run(self, requests, seeds):
        self.seeds.append(seeds)
        lines = []
        for line in requests:
            reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
            modules = {"pricing": f"{RUN_ROOT}/pricing.py"}
            lines.append(json.dumps({"id": json.loads(line)["id"], "modules": modules, **reply}))
        return RunnerOutput(tuple(lines), None)


def right():
    return HashedRunner(RIGHT_REPLY)


def wrong():
    return HashedRunner(WRONG_REPLY)


class Project:
    """A directory holding one spec, its ledger and one source file."""

    def __init__(self, root):
        self.root = root
        self.spec = root / "pricing.md"
        self.ledger = root / "pricing.ledger.yaml"
        self.failures = root / "pricing.failures.yaml"
        (root / "src").mkdir(parents=True)
        (root / "src" / "pricing.py").write_text("RATE = 10\n", encoding="utf-8")
        (root / "spec-ledger.yaml").write_text("specs: [pricing.md]\nsource_roots: [src]\n", encoding="utf-8")
        (root / ".gitignore").write_text(".spec-ledger/\n", encoding="utf-8")
        self.spec.write_text(SPEC_TEXT, encoding="utf-8")
        self.write()

    def write(self, examples=DEMO_EXAMPLE, binding=DEMO_BINDING, more=""):
        """Write the ledger with the clause anchored to the spec and its binding confirmed."""
        anchor = read_spec(SPEC_TEXT).clauses[0].hash
        head = (
            "version: 1\nclauses:\n  - id: c1\n    text: Gold members get 10% off.\n"
            f"    anchor: {{ file: pricing.md, headings: [Pricing], hash: {anchor} }}\n    binding:\n"
        )
        tail = (f"examples:\n{examples}" if examples else "") + more
        self.ledger.write_text(head + binding + tail, encoding="utf-8")
        digest = binding_hash(first_binding(self.ledger))
        self.ledger.write_text(head + binding + f"      confirmed: {digest}\n" + tail, encoding="utf-8")

    def check(self, runner, **options):
        return check_project(self.root, runner=runner, **options)

    def report(self, runner=None, fresh=False, **options):
        return report_project(self.root, runner=runner or right(), fresh=fresh, **options)


# A doubling function whose runner calls real Python.

BINDING = """\
      call: pricing:double
      inputs:
        n: { type: int, min: 0, max: 1000000 }
      outputs:
        out: { type: int }
      errors: [Refused]
"""
INVARIANT = "invariants:\n  - { id: i1, clause: c1, text: out == n * 2 }\n"


class FunctionRunner:
    """Each run calls `make` once, so it starts with fresh state, as a container does."""

    run_root = RUN_ROOT
    source_modules = ("pricing",)
    code_hash = CODE_1
    build_hash = ""  # no build step: the fake compiles nothing

    def __init__(self, function=None, *, make=None):
        self.make = make or (lambda: function)
        self.batches = []  # the inputs of each run, in the order sent
        self.seeds = []

    def environment_hash(self):
        return "image-1"

    def run(self, requests, seeds):
        self.seeds.append(seeds)
        function = self.make()
        assert function is not None, "FunctionRunner needs a function or make"
        lines, batch = [], []
        for line in requests:
            request = json.loads(line)
            inputs = {name: decode(value) for name, value in request["inputs"].items()}
            batch.append(inputs)
            reply = {"id": request["id"], "modules": {"pricing": f"{RUN_ROOT}/pricing.py"}}
            try:
                reply.update(outcome="value", value=encode(function(**inputs)))
            except Exception as error:
                reply.update(outcome="error", error=type(error).__name__)
            lines.append(json.dumps(reply))
        self.batches.append(batch)
        return RunnerOutput(tuple(lines), None)


def double(n):
    return n * 2


class NeverStartsFirst(FunctionRunner):
    """The first run cannot start; every later one can."""

    def __init__(self, function):
        super().__init__(function)
        self.refused = False

    def run(self, requests, seeds):
        if not self.refused:
            self.refused = True
            raise CannotStart("Docker was not ready")
        return super().run(requests, seeds)


@pytest.fixture
def make_ledger(tmp_path):
    """Build a ledger through the real loader, with its binding confirmed."""

    def make(binding=DEMO_BINDING, examples=DEMO_EXAMPLE):
        head = (
            "version: 1\nclauses:\n  - id: c1\n    text: Gold members get 10% off.\n"
            "    anchor: { file: pricing.md, headings: [Pricing], hash: abc }\n    binding:\n"
        )
        tail = f"examples:\n{examples}" if examples else ""
        path = tmp_path / "pricing.ledger.yaml"
        path.write_text(head + binding + tail, encoding="utf-8")
        digest = binding_hash(first_binding(path))
        path.write_text(head + binding + f"      confirmed: {digest}\n" + tail, encoding="utf-8")
        return load_ledger(path)

    return make
