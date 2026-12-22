"""The judge: run a clause's accepted examples and decide what the outcomes show.

The runner receives inputs only. Expected values stay on this side.
"""

import hashlib
import json
import posixpath
import random
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, NamedTuple

from spec_ledger.judging.compare import Mismatch, canonical, decode, encode
from spec_ledger.kits import parse_call
from spec_ledger.protocol import request_line
from spec_ledger.runners.runner import SEED_LIMIT, CannotStart, Runner, Seeds
from spec_ledger.spec.ledger import Binding, Example, Ledger
from spec_ledger.spec.records import RAISES, record_errors
from spec_ledger.spec.values import ValueType

if TYPE_CHECKING:
    from spec_ledger.judging.properties import (
        PropertyCheck,
    )  # it is built on this module

PASS, FAIL, FLAKY, ERROR, RECORD_ERROR = (
    "pass",
    "fail",
    "flaky",
    "error",
    "record_error",
)
REPEATS = 2
NO_EXAMPLE = "no checks: the clause has no accepted example"


class Outcome(NamedTuple):
    """What one run came back with, in a form two runs can be compared in."""

    kind: str  # value | raised | invalid
    got: Any  # the outputs by name for a value, else the error's name or why the value is invalid


class ExampleVerdict(NamedTuple):
    """How one example was judged."""

    example: str
    verdict: str


@dataclass(frozen=True)
class ClauseCheck:
    """The result of checking one clause."""

    clause: str
    result: str | None  # None when no check could run
    reason: str = ""
    unchecked_fields: tuple[str, ...] = ()
    seeds: tuple[Seeds, ...] = ()  # of every run, so a result can be reproduced
    spec: str = ""  # clause ids are unique only within one spec's ledger
    properties: "PropertyCheck | None" = None  # when the clause has invariants
    verdicts: tuple[ExampleVerdict, ...] = ()  # of each example that was judged


@dataclass(frozen=True)
class Run:
    """One judged reply, or the repeats of one example taken together."""

    verdict: str
    outcome: Outcome | None  # what came back, for telling runs apart
    reason: str = ""
    returned: dict | None = None  # outputs as returned, before the form they are compared in
    intermittent: bool = False  # the repeats did not all end the same way


def binding_hash(binding: Binding) -> str:
    """The value a person writes as `confirmed` (Q-136). Any change to the binding changes it."""
    content = {
        "call": binding.call,
        "inputs": {name: value_type.to_dict() for name, value_type in binding.inputs.items()},
        "outputs": {name: value_type.to_dict() for name, value_type in binding.outputs.items()},
        "errors": sorted(binding.errors),
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def check_clause(
    ledger: Ledger,
    clause_id: str,
    runner: Runner,
    rng: random.Random | None = None,
) -> ClauseCheck:
    """Judge the clause's accepted examples. Only a confirmed binding in a ledger without record errors is
    run; anything else gives a result of None or RECORD_ERROR.
    """
    errors = record_errors(ledger)
    if errors:
        return ClauseCheck(clause_id, RECORD_ERROR, "; ".join(errors))

    examples = ledger.accepted_examples({clause_id})
    binding, reason = checkable_binding(ledger, clause_id)
    if binding is None:
        return ClauseCheck(clause_id, None, reason)
    if not examples:
        return ClauseCheck(clause_id, None, NO_EXAMPLE)

    seeds: list[Seeds] = []
    try:
        results = _run_examples(
            examples,
            binding,
            runner,
            seeds,
            rng or random.SystemRandom(),
        )
    except CannotStart as error:
        return ClauseCheck(clause_id, None, str(error))

    # An intermittent error clears like a flaky one: one lucky run is not enough.
    verdicts = tuple(ExampleVerdict(i, FLAKY if run.intermittent else run.verdict) for i, run in results)
    listed = {name for example in examples for name in example.expect}
    unchecked = tuple(name for name in binding.outputs if name not in listed)
    # The clearest finding leads: a wrong answer, then no answer, then answers that differ.
    for verdict in (FAIL, ERROR, FLAKY):
        reasons = [f"{example_id}: {run.reason}" for example_id, run in results if run.verdict == verdict]
        if reasons:
            return ClauseCheck(
                clause_id,
                verdict,
                "; ".join(reasons),
                unchecked,
                tuple(seeds),
                verdicts=verdicts,
            )
    summary = f"{len(results)} of {len(results)} examples"
    return ClauseCheck(
        clause_id,
        PASS,
        summary,
        unchecked,
        tuple(seeds),
        verdicts=verdicts,
    )


def _run_examples(
    examples: list[Example],
    binding: Binding,
    runner: Runner,
    used: list[Seeds],
    rng: random.Random,
) -> list[tuple[str, Run]]:
    """Each example's id and run, stopping where the runner no longer starts.

    Raises CannotStart when no code ran at all.
    """
    results = []
    for example in examples:
        try:
            run = _check_example(example, binding, runner, used, rng)
        except CannotStart as error:
            if not used:
                raise
            # Code already ran, so what was found stands and the rest is an error.
            results.append((example.id, Run(ERROR, None, str(error))))
            break
        results.append((example.id, run))
    return results


def checkable_binding(ledger: Ledger, clause_id: str) -> tuple[Binding | None, str]:
    """The clause's binding if it may be run, else None and why not."""
    clause = ledger.clause_by_id(clause_id)
    binding = ledger.binding_of(clause) if clause else None
    if binding is None:
        return None, "no binding"
    if binding.confirmed != binding_hash(binding):
        return None, "the binding is not confirmed as written"
    for value_type in (*binding.inputs.values(), *binding.outputs.values()):
        for name in value_type.unsupported_names():
            return None, f"unsupported type: {name}"
    return binding, ""


def _check_example(
    example: Example,
    binding: Binding,
    runner: Runner,
    used: list[Seeds],
    rng: random.Random,
) -> Run:
    """Run the example in fresh processes with different seeds (Q-57), noting the seeds in `used`.

    Raises CannotStart only when none of this example's runs started.
    """
    inputs = {
        name: encode(value_type, value_type.parse(example.given[name]))
        for name, value_type in binding.inputs.items()
    }
    request = request_line("1", binding.call, inputs, binding.outputs)
    drawn = rng.sample(range(1, SEED_LIMIT), 2 * REPEATS)

    runs = []
    try:
        for repeat in range(REPEATS):
            seeds = Seeds(random=drawn[2 * repeat], hash=drawn[2 * repeat + 1])
            runs.append(_run_once(request, seeds, example, binding, runner))
            used.append(seeds)
    except CannotStart as error:
        if not runs:
            raise
        return Run(ERROR, None, str(error))

    differ = any(run.outcome != runs[0].outcome for run in runs)
    for run in runs:
        if run.verdict == ERROR:
            return replace(run, intermittent=differ)
    if differ:
        return Run(FLAKY, None, "runs gave different outcomes")
    return runs[0]


def _run_once(
    request: str,
    seeds: Seeds,
    example: Example,
    binding: Binding,
    runner: Runner,
) -> Run:
    output = runner.run([request], seeds)
    if output.failure is not None:
        return Run(ERROR, None, output.failure)
    return _judge_reply(output.lines, example, binding, runner)


def _judge_reply(
    lines: tuple[str, ...],
    example: Example,
    binding: Binding,
    runner: Runner,
) -> Run:
    if len(lines) != 1:
        return Run(ERROR, None, f"expected one reply, got {len(lines)}")
    outcome = read_reply(lines[0], "1", binding, runner)
    if outcome.verdict != PASS:
        return outcome
    assert outcome.outcome is not None  # a reply that passed was read
    kind, got = outcome.outcome
    if kind == "raised":
        return _judge_raised(got, example, outcome)
    return _judge_value(got, example, binding, outcome)


def read_reply(line: str, case_id: str, binding: Binding, runner: Runner) -> Run:
    """What one reply shows, before any expectation: PASS with ("value" | "raised", what came back),
    FAIL for a value the binding excludes, or ERROR when there is no outcome to judge.
    """
    try:
        reply = json.loads(line)
    except (json.JSONDecodeError, RecursionError):
        return Run(ERROR, None, "unreadable reply")
    if not isinstance(reply, dict) or reply.get("id") != case_id:
        return Run(ERROR, None, "reply does not answer the case sent")

    modules = reply.get("modules")
    entry = parse_call(binding.call).module
    # An entry module that failed to import was never loaded from anywhere, so the crash detail says more
    # than its missing path. A crash is an ERROR either way: nothing it returned is judged.
    never_loaded = reply.get("outcome") == "crash" and not (isinstance(modules, dict) and entry in modules)
    wrong_source = "" if never_loaded else _loaded_from_elsewhere(modules, binding, runner)
    if wrong_source:
        return Run(ERROR, None, wrong_source)

    match reply.get("outcome"):
        case "value":
            encoded = reply.get("value")
            try:
                returned = _read_outputs(encoded, binding.outputs)
                outputs = {name: canonical(t, returned[name]) for name, t in binding.outputs.items()}
            except Mismatch as mismatch:
                return Run(
                    FAIL,
                    Outcome("invalid", json.dumps(encoded, sort_keys=True)),
                    str(mismatch),
                )
            return Run(PASS, Outcome("value", outputs), returned=returned)
        case "error":
            name = reply.get("error")
            if name not in binding.errors:
                return Run(
                    ERROR,
                    None,
                    f"raised {name}, which the binding does not list",
                )
            return Run(PASS, Outcome("raised", name))
        case other:
            return Run(
                ERROR,
                None,
                f"no outcome to judge: {other} {reply.get('detail', '')}".rstrip(),
            )


def _loaded_from_elsewhere(modules: object, binding: Binding, runner: Runner) -> str:
    """The entry module and every source-root module must come from the run copy (Q-54)."""
    entry = parse_call(binding.call).module
    if not isinstance(modules, dict) or entry not in modules:
        return f"the reply does not say where {entry} was loaded from"
    for name, path in modules.items():
        belongs = name == entry or name.partition(".")[0] in runner.source_modules
        inside = isinstance(path, str) and posixpath.normpath(path).startswith(
            f"{runner.run_root}/",
        )
        if belongs and not inside:
            return f"{name} was loaded from {path}, outside the run copy"
    return ""


def _judge_raised(name: str, example: Example, outcome: Run) -> Run:
    if name == example.expect.get(RAISES):
        return outcome
    return Run(FAIL, outcome.outcome, f"raised {name}")


def _judge_value(
    outputs: dict,
    example: Example,
    binding: Binding,
    outcome: Run,
) -> Run:
    """Every declared output was valid; the listed ones must also match."""
    if RAISES in example.expect:
        return Run(
            FAIL,
            outcome.outcome,
            f"returned a value instead of raising {example.expect[RAISES]}",
        )
    for name, raw in example.expect.items():
        value_type = binding.outputs[name]
        expected = canonical(value_type, value_type.parse(raw))
        if outputs[name] != expected:
            return Run(
                FAIL,
                outcome.outcome,
                f"{name} is {outputs[name]}, expected {raw}",
            )
    return outcome


def _read_outputs(encoded: object, declared: dict[str, ValueType]) -> dict[str, object]:
    """The function returns a mapping of the outputs, or the bare value when there is only one."""
    is_mapping = isinstance(encoded, dict) and encoded.get("type") == "dict"
    parts = encoded.get("value") if is_mapping and isinstance(encoded, dict) else None
    if not isinstance(parts, dict) or parts.keys() != declared.keys():
        if len(declared) != 1:
            raise Mismatch(f"expected the outputs {', '.join(declared)}")
        parts = {next(iter(declared)): encoded}
    return {name: decode(t, parts[name]) for name, t in declared.items()}
