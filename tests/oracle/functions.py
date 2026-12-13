"""A runner for the M4 oracle tests that answers each case by calling a Python function.

Like the container, it starts each run with fresh state: `make` is called once per run and returns the
function that serves that run's cases, in order.
"""

import json

from conftest import RUN_ROOT
from projects import CODE_1

from spec_ledger.runners.container_runner import decode, encode
from spec_ledger.runners.runner import RunnerOutput

BINDING = """\
      call: pricing:double
      inputs:
        n: { type: int, min: 0, max: 1000000 }
      outputs:
        out: { type: int }
      errors: [Refused]
"""
SMALL_BINDING = BINDING.replace("max: 1000000", "max: 2")
INVARIANT = "invariants:\n  - { id: i1, clause: c1, text: out == n * 2 }\n"


class Refused(Exception):
    pass


class FunctionRunner:
    run_root = RUN_ROOT
    source_modules = ("pricing",)
    code_hash = CODE_1
    build_hash = ""  # no build step: the fake compiles nothing

    def __init__(self, function=None, *, make=None):
        self.make = make or (lambda: function)
        self.batches = []  # the inputs of each run, in the order sent

    def environment_hash(self):
        return "image-1"

    def run(self, requests, seeds):
        function = self.make()
        lines, batch = [], []
        for line in requests:
            request = json.loads(line)
            assert set(request) == {"id", "call", "inputs", "outputs"}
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


def wrong_above(limit):
    return lambda n: n * 2 + (n > limit)


def evaluates_only(count):
    """Right on the first `count` distinct inputs it ever sees; refuses every other."""
    allowed = set()

    def function(n):
        if n not in allowed and len(allowed) >= count:
            raise Refused
        allowed.add(n)
        return n * 2

    return function
