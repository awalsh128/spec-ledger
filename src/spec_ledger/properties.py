"""Property checks: run generated cases in two orders and judge each invariant on what came back."""

import json
import random
from dataclasses import asdict, dataclass

from spec_ledger.checks import ERROR, FAIL, FLAKY, PASS, RECORD_ERROR, Run, checkable_binding, read_reply
from spec_ledger.compare import encode
from spec_ledger.generator import generate_cases, list_domain, to_written
from spec_ledger.invariants import InvariantError, ParsedInvariant, parse_invariant
from spec_ledger.ledger import Binding, Ledger
from spec_ledger.records import record_errors
from spec_ledger.runner import CannotStart, Runner, Seeds
from spec_ledger.values import parse_value

TOO_FEW = "too_few"
NEEDED = 100  # evaluated cases, unless the whole domain is smaller (Q-20, Q-30)
SHRINK_RUNS = 30
SEED_LIMIT = 2**32


@dataclass(frozen=True)
class InvariantResult:
    id: str
    result: str  # pass | fail | flaky | error | too_few
    evaluated: int = 0
    skipped: int = 0  # cases where the function raised a listed error
    whole_domain: bool = False
    failing_case: dict | None = None  # the smallest found, for showing
    detail: str = ""
    sequence: dict | None = None  # what to replay: the seeds and the cases up to the failure (Q-40)


@dataclass(frozen=True)
class PropertyCheck:
    clause: str
    result: str | None  # None when no check could run
    invariants: tuple[InvariantResult, ...] = ()
    case_seed: int = 0
    seeds: tuple[Seeds, ...] = ()
    reason: str = ""


@dataclass
class _Session:
    """One clause's runs: the same binding and runner, with the seeds of every run noted."""

    binding: Binding
    runner: Runner
    used: list[Seeds]

    def run(self, cases: list[dict], seeds: Seeds | None = None) -> list[Run]:
        """The outcome of each case, run in this order in one fresh process."""
        if seeds is None:
            drawn = random.SystemRandom()
            seeds = Seeds(random=drawn.randrange(1, SEED_LIMIT), hash=drawn.randrange(1, SEED_LIMIT))
        requests = [
            json.dumps({"id": str(number), "call": self.binding.call, "inputs": self._encoded(case)})
            for number, case in enumerate(cases)
        ]
        output = self.runner.run(requests, seeds)
        self.used.append(seeds)
        if output.failure is not None or len(output.lines) != len(cases):
            reason = output.failure or f"expected {len(cases)} replies, got {len(output.lines)}"
            return [Run(ERROR, None, reason)] * len(cases)
        return [
            read_reply(line, str(number), self.binding, self.runner)
            for number, line in enumerate(output.lines)
        ]

    def _encoded(self, case: dict) -> dict:
        return {name: encode(value_type, case[name]) for name, value_type in self.binding.inputs.items()}


def check_properties(ledger: Ledger, clause_id: str, runner: Runner, seed: int | None = None) -> PropertyCheck:
    errors = record_errors(ledger)
    if errors:
        return PropertyCheck(clause_id, RECORD_ERROR, reason="; ".join(errors))
    binding, reason = checkable_binding(ledger, clause_id)
    records = [i for i in ledger.invariants if i.clause == clause_id]
    if binding is None or not records:
        return PropertyCheck(clause_id, None, reason=reason or "no invariant")
    if seed is None:
        seed = random.SystemRandom().randrange(1, SEED_LIMIT)

    domain = list_domain(binding)
    cases = generate_cases(binding, seed) if domain is None else domain
    session = _Session(binding, runner, [])
    try:
        first = session.run(cases) if cases else []
        # The other order, so that a result depending on earlier calls shows (Q-57).
        second = session.run(cases[::-1])[::-1] if cases else []
        results = tuple(
            _judge_invariant(
                record.id, parse_invariant(record.text, binding), session, cases, first, second, domain
            )
            for record in records
        )
    except CannotStart as error:
        if not session.used:
            return PropertyCheck(clause_id, None, reason=str(error))
        results = tuple(InvariantResult(record.id, ERROR, detail=str(error)) for record in records)

    overall = next(
        (verdict for verdict in (FAIL, ERROR, FLAKY, TOO_FEW) if any(r.result == verdict for r in results)),
        PASS,
    )
    detail = "; ".join(f"{r.id}: {r.detail}" for r in results)
    return PropertyCheck(clause_id, overall, results, seed, tuple(session.used), detail)


def judge_case(
    invariant: ParsedInvariant, binding: Binding, case: dict, outcome: Run
) -> tuple[str | None, str]:
    """PASS, FAIL or ERROR with why; None when the function refused the case, so nothing was evaluated."""
    if outcome.verdict != PASS:
        return outcome.verdict, outcome.reason
    kind, got = outcome.outcome
    if kind == "raised":
        return None, f"raised {got}"
    outcome_types = {name: value_type.name for name, value_type in binding.outputs.items()}
    try:
        # A float output is compared as a decimal; to an invariant it is a float again.
        outputs = {
            name: float(value) if outcome_types[name] == "float" and value is not None else value
            for name, value in got.items()
        }
        holds = invariant.evaluate(case, outputs)
    except InvariantError as error:
        return ERROR, str(error)
    return (PASS, "") if holds else (FAIL, "the invariant is false")


def _judge_invariant(
    invariant_id: str,
    invariant: ParsedInvariant,
    session: _Session,
    cases: list[dict],
    first: list[Run],
    second: list[Run],
    domain: list | None,
) -> InvariantResult:
    evaluated = skipped = 0
    problems: dict[str, tuple[int, str]] = {}  # verdict to the first case that showed it, and why
    for number, (case, one, other) in enumerate(zip(cases, first, second)):
        if ERROR in (one.verdict, other.verdict):
            problems.setdefault(ERROR, (number, one.reason or other.reason))
            continue
        if one.outcome != other.outcome:
            problems.setdefault(FLAKY, (number, "the two orders gave different outcomes"))  # Q-154
            continue
        verdict, why = judge_case(invariant, session.binding, case, one)
        if verdict is None:
            skipped += 1
            continue
        evaluated += 1
        if verdict != PASS:
            problems.setdefault(verdict, (number, why))

    whole = domain is not None
    enough = evaluated == len(cases) > 0 if whole else evaluated >= NEEDED
    counts = f"{evaluated} cases{', the whole domain' if whole and enough else ''}, {skipped} refused"
    for verdict in (FAIL, ERROR, FLAKY):
        if verdict not in problems:
            continue
        number, why = problems[verdict]
        if verdict == FAIL:
            # Alone in a fresh process; a different result means earlier calls mattered.
            alone = session.run([cases[number]])[0]
            if alone.outcome != first[number].outcome:
                verdict, why = FLAKY, "it gave another outcome when run alone"
        shown = cases[number]
        if verdict == FAIL:
            shown = _shrink(invariant, session, shown)
        return InvariantResult(
            invariant_id,
            verdict,
            evaluated,
            skipped,
            failing_case=shown,
            detail=f"{why} on {to_written(shown)}",
            sequence=_sequence(cases, number, session.used[0]),
        )
    result = PASS if enough else TOO_FEW
    detail = counts if enough else f"too few: {counts}"
    return InvariantResult(invariant_id, result, evaluated, skipped, whole and enough, detail=detail)


def _sequence(cases: list[dict], number: int, seeds: Seeds) -> dict:
    return {"seeds": asdict(seeds), "cases": [to_written(case) for case in cases[: number + 1]]}


def _shrink(invariant: ParsedInvariant, session: _Session, case: dict) -> dict:
    """Try simpler values one input at a time, keeping a change only if the case still fails."""
    runs = 0
    improved = True
    while improved and runs < SHRINK_RUNS:
        improved = False
        for name, value_type in session.binding.inputs.items():
            for simpler in _simpler(case[name]):
                candidate = {**case, name: simpler}
                if runs >= SHRINK_RUNS or not _allowed(value_type, simpler):
                    continue
                runs += 1
                outcome = session.run([candidate])[0]
                if judge_case(invariant, session.binding, candidate, outcome)[0] == FAIL:
                    case, improved = candidate, True
                    break
    return case


def _simpler(value: object) -> list:
    match value:
        case bool():
            return []
        case int():
            return [each for each in (0, int(value / 2)) if abs(each) < abs(value)]
        case str() | list():
            shorter = (value[:0], value[: len(value) // 2], value[:-1])
            return [each for each in shorter if len(each) < len(value)]
        case _:
            return []


def _allowed(value_type, value: object) -> bool:
    """Still inside the binding's domain."""
    if value_type.name == "enum":
        return value in value_type.values
    if value_type.name != "int":
        return True
    low = value if value_type.min is None else parse_value(value_type, value_type.min)
    high = value if value_type.max is None else parse_value(value_type, value_type.max)
    return low <= value <= high


def replays_clean(ledger: Ledger, clause_id: str, invariant_id: str, sequences: list, runner: Runner) -> bool:
    """Whether every stored sequence passes again, in order and with its seeds (Q-40).

    The last case is the one that failed, so it must be evaluated: refusing it does not pass (Q-153).
    """
    binding, _ = checkable_binding(ledger, clause_id)
    record = next((i for i in ledger.invariants if i.clause == clause_id and i.id == invariant_id), None)
    if binding is None or record is None:
        return False
    invariant = parse_invariant(record.text, binding)
    session = _Session(binding, runner, [])
    for sequence in sequences:
        try:
            cases = [
                {name: parse_value(t, written[name]) for name, t in binding.inputs.items()}
                for written in sequence["cases"]
            ]
            seeds = Seeds(**{key: int(value) for key, value in sequence["seeds"].items()})
            outcomes = session.run(cases, seeds)
        except (CannotStart, KeyError, TypeError, ValueError):
            return False
        verdicts = [judge_case(invariant, binding, c, o)[0] for c, o in zip(cases, outcomes)]
        if verdicts[-1] != PASS or any(verdict not in (PASS, None) for verdict in verdicts):
            return False
    return True
