"""The judge: run a clause's accepted examples and decide what the outcomes show.

The runner receives inputs only. Expected values stay on this side.
"""

import hashlib
import json
import posixpath
import random
from contextlib import nullcontext
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from spec_ledger.compare import Mismatch, canonical, decode, encode
from spec_ledger.config import load_config
from spec_ledger import evidence
from spec_ledger.evidence import Evidence, Keys, check_hash, store_evidence
from spec_ledger.failures import ClauseRun, FailuresError, after_run, load_failures, update_failures
from spec_ledger.ledger import Binding, Example, Ledger, LedgerError, load_ledger
from spec_ledger.reader import MATCHED, anchor_states, read_spec
from spec_ledger.records import GENERATED, RAISES, binding_of, record_errors
from spec_ledger.runner import CannotStart, Runner, Seeds
from spec_ledger.values import ValueType, parse_value

PASS, FAIL, FLAKY, ERROR, RECORD_ERROR = "pass", "fail", "flaky", "error", "record_error"
REPEATS = 2
SEED_LIMIT = 2**32  # the largest hash seed Python accepts, plus one


@dataclass(frozen=True)
class ClauseCheck:
    clause: str
    result: str | None  # None when no check could run
    reason: str = ""
    unchecked_fields: tuple[str, ...] = ()
    seeds: tuple[Seeds, ...] = ()  # of every run, so a result can be reproduced
    spec: str = ""  # clause ids are unique only within one spec's ledger
    verdicts: tuple[tuple[str, str], ...] = ()  # (example id, verdict) for each example that was judged


@dataclass(frozen=True)
class _Run:
    verdict: str
    outcome: object  # what came back, for telling runs apart
    reason: str = ""
    intermittent: bool = False  # the repeats did not all end the same way


def binding_hash(binding: Binding) -> str:
    """The value a person writes as `confirmed` (Q-136). Any change to the binding changes it."""
    content = {
        "call": binding.call,
        "inputs": {name: asdict(value_type) for name, value_type in binding.inputs.items()},
        "outputs": {name: asdict(value_type) for name, value_type in binding.outputs.items()},
        "errors": sorted(binding.errors),
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def check_clause(ledger: Ledger, clause_id: str, runner: Runner) -> ClauseCheck:
    errors = record_errors(ledger)
    if errors:
        return ClauseCheck(clause_id, RECORD_ERROR, "; ".join(errors))

    examples = [e for e in ledger.examples if e.clause == clause_id and e.source != GENERATED]
    binding, reason = _checkable_binding(ledger, clause_id)
    if binding is None:
        return ClauseCheck(clause_id, None, reason)
    if not examples:
        return ClauseCheck(clause_id, None, "no checks: the clause has no accepted example")

    results: list[tuple[str, _Run]] = []
    seeds: list[Seeds] = []
    for example in examples:
        try:
            results.append((example.id, _check_example(example, binding, runner, seeds)))
        except CannotStart as error:
            if not seeds:
                return ClauseCheck(clause_id, None, str(error))
            # Code already ran, so what was found stands and the rest is an error.
            results.append((example.id, _Run(ERROR, None, str(error))))
            break

    # An intermittent error clears like a flaky one: one lucky run is not enough.
    verdicts = tuple((i, FLAKY if run.intermittent else run.verdict) for i, run in results)
    listed = {name for example in examples for name in example.expect}
    unchecked = tuple(name for name in binding.outputs if name not in listed)
    # The clearest finding leads: a wrong answer, then no answer, then answers that differ.
    for verdict in (FAIL, ERROR, FLAKY):
        reasons = [f"{example_id}: {run.reason}" for example_id, run in results if run.verdict == verdict]
        if reasons:
            return ClauseCheck(
                clause_id, verdict, "; ".join(reasons), unchecked, tuple(seeds), verdicts=verdicts
            )
    summary = f"{len(results)} of {len(results)} examples"
    return ClauseCheck(clause_id, PASS, summary, unchecked, tuple(seeds), verdicts=verdicts)


def _checkable_binding(ledger: Ledger, clause_id: str) -> tuple[Binding | None, str]:
    clause = next((c for c in ledger.clauses if c.id == clause_id), None)
    binding = binding_of(ledger, clause) if clause else None
    if binding is None:
        return None, "no binding"
    if binding.confirmed != binding_hash(binding):
        return None, "the binding is not confirmed as written"
    for value_type in (*binding.inputs.values(), *binding.outputs.values()):
        for name in value_type.unsupported_names():
            return None, f"unsupported type: {name}"
    return binding, ""


def _check_example(example: Example, binding: Binding, runner: Runner, used: list[Seeds]) -> _Run:
    """Run the example in fresh processes with different seeds (Q-57), noting the seeds in `used`.

    Raises CannotStart only when none of this example's runs started.
    """
    inputs = {
        name: encode(value_type, parse_value(value_type, example.given[name]))
        for name, value_type in binding.inputs.items()
    }
    request = json.dumps({"id": "1", "call": binding.call, "inputs": inputs})
    drawn = random.SystemRandom().sample(range(1, SEED_LIMIT), 2 * REPEATS)

    runs = []
    for repeat in range(REPEATS):
        seeds = Seeds(random=drawn[2 * repeat], hash=drawn[2 * repeat + 1])
        try:
            output = runner.run([request], seeds)
        except CannotStart as error:
            if not runs:
                raise
            return _Run(ERROR, None, str(error))
        used.append(seeds)
        if output.failure is not None:
            runs.append(_Run(ERROR, None, output.failure))
            continue
        runs.append(_judge_reply(output.lines, example, binding, runner))

    differ = any(run.outcome != runs[0].outcome for run in runs)
    for run in runs:
        if run.verdict == ERROR:
            return replace(run, intermittent=differ)
    if differ:
        return _Run(FLAKY, None, "runs gave different outcomes")
    return runs[0]


def _judge_reply(lines: tuple[str, ...], example: Example, binding: Binding, runner: Runner) -> _Run:
    if len(lines) != 1:
        return _Run(ERROR, None, f"expected one reply, got {len(lines)}")
    try:
        reply = json.loads(lines[0])
    except (json.JSONDecodeError, RecursionError):
        return _Run(ERROR, None, "unreadable reply")
    if not isinstance(reply, dict) or reply.get("id") != "1":
        return _Run(ERROR, None, "reply does not answer the case sent")

    wrong_source = _loaded_from_elsewhere(reply.get("modules"), binding, runner)
    if wrong_source:
        return _Run(ERROR, None, wrong_source)

    match reply.get("outcome"):
        case "value":
            return _judge_value(reply.get("value"), example, binding)
        case "error":
            return _judge_raised(reply.get("error"), example, binding)
        case other:
            return _Run(ERROR, None, f"no outcome to judge: {other} {reply.get('detail', '')}".rstrip())


def _loaded_from_elsewhere(modules: object, binding: Binding, runner: Runner) -> str:
    """The entry module and every source-root module must come from the run copy (Q-54)."""
    entry = binding.call.partition(":")[0]
    if not isinstance(modules, dict) or entry not in modules:
        return f"the reply does not say where {entry} was loaded from"
    for name, path in modules.items():
        belongs = name == entry or name.partition(".")[0] in runner.source_modules
        inside = isinstance(path, str) and posixpath.normpath(path).startswith(f"{runner.run_root}/")
        if belongs and not inside:
            return f"{name} was loaded from {path}, outside the run copy"
    return ""


def _judge_raised(name: object, example: Example, binding: Binding) -> _Run:
    if name not in binding.errors:
        return _Run(ERROR, None, f"raised {name}, which the binding does not list")
    expected = example.expect.get(RAISES)
    if name == expected:
        return _Run(PASS, ("raised", name))
    return _Run(FAIL, ("raised", name), f"raised {name}")


def _judge_value(encoded: object, example: Example, binding: Binding) -> _Run:
    """Every declared output must be a valid value; the listed ones must also match."""
    try:
        outputs = _read_outputs(encoded, binding.outputs)
    except Mismatch as mismatch:
        return _Run(FAIL, ("invalid", json.dumps(encoded, sort_keys=True)), str(mismatch))

    outcome = ("value", outputs)
    if RAISES in example.expect:
        return _Run(FAIL, outcome, f"returned a value instead of raising {example.expect[RAISES]}")
    for name, raw in example.expect.items():
        value_type = binding.outputs[name]
        expected = canonical(value_type, parse_value(value_type, raw))
        if outputs[name] != expected:
            return _Run(FAIL, outcome, f"{name} is {outputs[name]}, expected {raw}")
    return _Run(PASS, outcome)


def _read_outputs(encoded: object, declared: dict[str, ValueType]) -> dict[str, object]:
    """The function returns a mapping of the outputs, or the bare value when there is only one."""
    is_mapping = isinstance(encoded, dict) and encoded.get("type") == "dict"
    parts = encoded.get("value") if is_mapping else None
    if not isinstance(parts, dict) or parts.keys() != declared.keys():
        if len(declared) != 1:
            raise Mismatch(f"expected the outputs {', '.join(declared)}")
        parts = {next(iter(declared)): encoded}
    return {name: canonical(t, decode(t, parts[name])) for name, t in declared.items()}


def check_project(root: Path, runner: Runner | None = None) -> list[ClauseCheck]:
    """Check every clause of every spec, then write the evidence and update the failures files."""
    # Imported here so that judging, and its tests, need no container code.
    from spec_ledger.docker_runner import DockerRunner

    config = load_config(root)
    started = datetime.now(UTC)
    checks = []
    with nullcontext(runner) if runner else DockerRunner(root, config) as opened:
        for spec in config.specs:
            try:
                found = _check_spec(root, spec, opened, started)
            except LedgerError as error:
                found = [ClauseCheck("-", RECORD_ERROR, str(error))]
            checks.extend(replace(check, spec=spec) for check in found)
    return checks


def ledger_path(root: Path, spec: str) -> Path:
    return (root / spec).with_suffix(".ledger.yaml")


def failures_path(root: Path, spec: str) -> Path:
    return (root / spec).with_suffix(".failures.yaml")


def _check_spec(root: Path, spec: str, runner: Runner, started: datetime) -> list[ClauseCheck]:
    """Every clause in one spec's ledger, or one line saying why there is none."""
    path = ledger_path(root, spec)
    if not path.exists():
        return [ClauseCheck("-", None, "no ledger beside it yet")]
    ledger = load_ledger(path)
    errors = record_errors(ledger)
    if not ledger.clauses:
        if errors:
            return [ClauseCheck("-", RECORD_ERROR, "; ".join(errors))]
        return [ClauseCheck("-", None, "no accepted clauses")]
    try:
        load_failures(failures_path(root, spec))
    except FailuresError as error:
        return [ClauseCheck(clause.id, RECORD_ERROR, str(error)) for clause in ledger.clauses]

    checks = [check_clause(ledger, clause.id, runner) for clause in ledger.clauses]
    if not errors:
        try:
            _record(root, spec, ledger, checks, runner, started)
        except (OSError, FailuresError) as error:
            checks.append(ClauseCheck("-", RECORD_ERROR, f"results could not be recorded: {error}"))
    return checks


def _record(
    root: Path, spec: str, ledger: Ledger, checks: list[ClauseCheck], runner: Runner, started: datetime
) -> None:
    runs = _clause_runs(root, spec, ledger, checks, runner, started)
    now = datetime.now(UTC)

    def apply(entries):
        by_clause = {entry.clause: entry for entry in entries}
        for run in runs:
            by_clause[run.clause] = after_run(by_clause.get(run.clause), run, now)
        return tuple(entry for entry in by_clause.values() if entry is not None)

    # Failures first: if writing stops part way, a failure must not be the thing lost.
    update_failures(failures_path(root, spec), apply)
    store_evidence(
        root,
        [
            Evidence(
                spec=spec,
                clause=run.clause,
                result=run.result,
                detail=run.detail,
                keys=Keys(run.code_hash, run.check_hash, run.env_hash, run.oracle_version),
                runs=tuple(asdict(seeds) for seeds in check.seeds),
                checked_at=now.isoformat(),
            )
            for run, check in zip(runs, checks)
            # A check that could not start leaves no evidence.
            if run.result is not None
        ],
    )


def _clause_runs(
    root: Path, spec: str, ledger: Ledger, checks: list[ClauseCheck], runner: Runner, started: datetime
) -> list[ClauseRun]:
    try:
        reading = read_spec((root / spec).read_text(encoding="utf-8"))
        anchors = [(clause.anchor.headings, clause.anchor.hash) for clause in ledger.clauses]
        states = anchor_states(anchors, reading)
    except (OSError, UnicodeDecodeError):
        states = [None] * len(ledger.clauses)

    runs = []
    for clause, check, state in zip(ledger.clauses, checks, states):
        binding = binding_of(ledger, clause)
        environment = ""
        if check.result is not None:
            try:
                environment = runner.environment_hash()
            except CannotStart:
                environment = "unknown"  # never equal to a current one
        runs.append(
            ClauseRun(
                clause=clause.id,
                started=started,
                accepted=tuple(
                    e.id for e in ledger.examples if e.clause == clause.id and e.source != GENERATED
                ),
                verdicts=dict(check.verdicts),
                result=check.result,
                detail=check.reason,
                binding_hash=binding_hash(binding) if binding else "",
                code_hash=runner.code_hash if check.result is not None else "",
                check_hash=check_hash(ledger, clause.id),
                env_hash=environment,
                oracle_version=evidence.ORACLE_VERSION,
                anchor_matched=state == MATCHED,
            )
        )
    return runs
