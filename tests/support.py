"""Fakes and factories shared by several test modules. The approved oracle tests keep their own."""

import json
import subprocess
from pathlib import Path

import pytest

from spec_ledger.doctor import CommandResult
from spec_ledger.judging.checks import binding_hash, check_project
from spec_ledger.judging.report import report_project
from spec_ledger.runners.container_runner import decode, encode
from spec_ledger.runners.runner import RunnerOutput
from spec_ledger.setup import draft_binding
from spec_ledger.spec.ledger import Binding, Ledger, load_ledger
from spec_ledger.spec.reader import read_spec
from spec_ledger.spec.values import ValueType


def first_binding(path: Path) -> Binding:
    """The binding written under the first clause of the ledger at `path`."""
    ledger = load_ledger(path)
    return ledger.required_binding_of(ledger.clauses[0])


def make_binding(call, inputs, outputs, errors=()):
    """An unconfirmed binding whose `inputs` and `outputs` map each name to its kind."""
    return Binding(
        call=call,
        inputs={name: ValueType(kind) for name, kind in inputs.items()},
        outputs={name: ValueType(kind) for name, kind in outputs.items()},
        errors=errors,
        confirmed=None,
    )


def draft_from(root, file_name, source, call):
    """The binding drafted for `call` in a new project whose one source file is `src/<file_name>`."""
    (root / "src").mkdir()
    (root / "src" / file_name).write_text(source, encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [spec.md]\nsource_roots: [src]\n", encoding="utf-8")
    (root / "spec.md").write_text("# Text\n", encoding="utf-8")
    return draft_binding(root, call)


class ClosedPage:
    """Stands in for the review server: stops at once, as Ctrl-C would."""

    url = "http://127.0.0.1:1/?token=t"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def serve_forever(self):
        raise KeyboardInterrupt


def write_confirmed(path: Path, text: str) -> Ledger:
    """Write and load a ledger. `CONFIRMED` in `text` marks where its first binding's confirmation goes."""
    path.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(path))
    path.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return load_ledger(path)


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
        write_confirmed(self.ledger, head + binding + "CONFIRMED" + tail)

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


# A doubling function in a project of its own, for the real runner.


def write_ledger(root, output="{ type: int }", expect="42", more="", n="21", input_type="{ type: int }"):
    """The maths function's ledger alone, with one example."""
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        "    anchor: { file: maths.md, headings: [], hash: abc }\n    binding:\n"
        f"      call: maths:double\n      inputs: {{ n: {input_type} }}\n"
        f"      outputs: {{ out: {output} }}\n      errors: [TypeError]\n"
        "CONFIRMED"
        "examples:\n"
        f"  - {{ id: e1, clause: c1, given: {{ n: {n} }}, expect: {{ out: {expect} }}, source: human }}\n"
        f"{more}"
    )
    return write_confirmed(root / "maths.ledger.yaml", text)


def write_project(root, source, records=INVARIANT, input_type="{ type: int, min: 0, max: 1000000 }"):
    """A project of one function, `source`, whose ledger ends with `records`: its examples or invariants."""
    (root / "src").mkdir(parents=True)
    (root / "src" / "maths.py").write_text(source, encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [maths.md]\nsource_roots: [src]\n", encoding="utf-8")
    (root / "maths.md").write_text("Doubling doubles.\n", encoding="utf-8")
    anchor = read_spec("Doubling doubles.\n").clauses[0].hash
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        f"    anchor: {{ file: maths.md, headings: [], hash: {anchor} }}\n    binding:\n"
        "      call: maths:double\n"
        f"      inputs: {{ n: {input_type} }}\n      outputs: {{ out: {{ type: int }} }}\n"
        f"CONFIRMED{records}"
    )
    write_confirmed(root / "maths.ledger.yaml", text)
    return root
