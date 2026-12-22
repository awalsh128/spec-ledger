"""Property checks: run generated cases in two orders and judge each invariant on what came back."""

import random
from dataclasses import dataclass
from typing import NamedTuple

from spec_ledger.judging.compare import encode
from spec_ledger.judging.generator import generate_cases, list_domain, to_written
from spec_ledger.judging.judge import (
    ERROR,
    FAIL,
    FLAKY,
    PASS,
    RECORD_ERROR,
    Run,
    checkable_binding,
    read_reply,
)
from spec_ledger.protocol import request_line
from spec_ledger.runners.runner import SEED_LIMIT, CannotStart, Runner, Seeds
from spec_ledger.spec.invariants import InvariantError, ParsedInvariant, parse_invariant
from spec_ledger.spec.ledger import Binding, Ledger
from spec_ledger.spec.records import record_errors

TOO_FEW = "too_few"
NEEDED = 100  # evaluated cases, unless the whole domain is smaller (Q-20, Q-30)
SHRINK_RUNS = 30
PROCESS_FAILED: dict = {}  # marks outcomes lost because the whole process failed


@dataclass(frozen=True)
class InvariantResult:
    """What the generated cases showed about one invariant."""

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
    """The result of checking all of a clause's invariants."""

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
    rng: random.Random
    shrink_runs: int = SHRINK_RUNS

    def run(self, cases: list[dict], seeds: Seeds | None = None) -> list[Run]:
        """The outcome of each case, run in this order in one fresh process."""
        if seeds is None:
            drawn = (
                self.rng.randrange(1, SEED_LIMIT),
                self.rng.randrange(1, SEED_LIMIT),
            )
            seeds = Seeds(random=drawn[0], hash=drawn[1])
        requests = [
            request_line(str(number), self.binding.call, self._encoded(case), self.binding.outputs)
            for number, case in enumerate(cases)
        ]
        output = self.runner.run(requests, seeds)
        self.used.append(seeds)
        if output.failure is not None or len(output.lines) != len(cases):
            reason = output.failure or f"expected {len(cases)} replies, got {len(output.lines)}"
            return [
                Run(ERROR, None, reason, intermittent=False, returned=PROCESS_FAILED),
            ] * len(cases)
        return [
            read_reply(line, str(number), self.binding, self.runner)
            for number, line in enumerate(output.lines)
        ]

    def _encoded(self, case: dict) -> dict:
        return {name: encode(value_type, case[name]) for name, value_type in self.binding.inputs.items()}


def check_properties(
    ledger: Ledger,
    clause_id: str,
    runner: Runner,
    seed: int | None = None,
    rng: random.Random | None = None,
    shrink_runs: int = SHRINK_RUNS,
) -> PropertyCheck:
    """Judge every invariant of the clause on generated cases. `seed` fixes the cases; without it one is
    drawn from `rng`.
    """
    errors = record_errors(ledger)
    if errors:
        return PropertyCheck(clause_id, RECORD_ERROR, reason="; ".join(errors))
    binding, reason = checkable_binding(ledger, clause_id)
    records = [i for i in ledger.invariants if i.clause == clause_id]
    if binding is None or not records:
        return PropertyCheck(clause_id, None, reason=reason or "no invariant")
    rng = rng or random.SystemRandom()
    if seed is None:
        seed = rng.randrange(1, SEED_LIMIT)

    try:
        domain = list_domain(binding)
        cases = generate_cases(binding, seed) if domain is None else domain
    except (ArithmeticError, ValueError) as error:
        return PropertyCheck(
            clause_id,
            ERROR,
            reason=f"no cases can be made from the domain: {error}",
        )
    session = _Session(binding, runner, [], rng, shrink_runs)
    try:
        first, second = _both_orders(session, cases)
        results = tuple(
            _judge_invariant(
                record.id,
                parse_invariant(record.text, binding),
                session,
                cases,
                first,
                second,
                domain,
            )
            for record in records
        )
    except (CannotStart, ArithmeticError) as error:
        if isinstance(error, CannotStart) and not session.used:
            return PropertyCheck(clause_id, None, reason=str(error))
        results = tuple(InvariantResult(record.id, ERROR, detail=str(error)) for record in records)

    overall = next(
        (verdict for verdict in (FAIL, ERROR, FLAKY, TOO_FEW) if any(r.result == verdict for r in results)),
        PASS,
    )
    detail = "; ".join(f"{r.id}: {r.detail}" for r in results)
    return PropertyCheck(clause_id, overall, results, seed, tuple(session.used), detail)


def _both_orders(session: _Session, cases: list[dict]) -> tuple[list[Run], list[Run]]:
    """The cases in order and reversed, so that a result depending on earlier calls shows (Q-57)."""
    if not cases:
        return [], []
    first = session.run(cases)
    try:
        second = session.run(cases[::-1])[::-1]
    except CannotStart as error:
        if not session.used:
            raise
        # What the first order found stands; without the second, nothing can pass.
        second = [Run(ERROR, None, str(error), returned=PROCESS_FAILED)] * len(cases)
    return first, second


def judge_case(
    invariant: ParsedInvariant,
    case: dict,
    outcome: Run,
) -> tuple[str | None, str]:
    """PASS, FAIL or ERROR with why; None when the function refused the case, so nothing was evaluated."""
    if outcome.verdict != PASS:
        return outcome.verdict, outcome.reason
    assert outcome.outcome is not None  # a run that passed came back with something
    kind, got = outcome.outcome
    if kind == "raised":
        return None, f"raised {got}"
    assert outcome.returned is not None  # a value outcome keeps what was returned
    try:
        holds = invariant.evaluate(case, outcome.returned)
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
    problems: dict[
        str,
        tuple[int, str],
    ] = {}  # verdict to the first case that showed it, and why
    for number, (case, one, other) in enumerate(zip(cases, first, second, strict=True)):
        # A real wrong answer in one order counts even if the other order could not finish.
        if other.returned is PROCESS_FAILED and judge_case(invariant, case, one)[0] == FAIL:
            problems.setdefault(FAIL, (number, "the invariant is false"))
        if ERROR in (one.verdict, other.verdict):
            problems.setdefault(ERROR, (number, one.reason or other.reason))
            continue
        if one.outcome != other.outcome:
            problems.setdefault(
                FLAKY,
                (number, "the two orders gave different outcomes"),
            )  # Q-154
            continue
        verdict, why = judge_case(invariant, case, one)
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
        # The order, and its seeds, in which the problem was seen; replay needs that one (Q-40).
        reversed_only = verdict == ERROR and first[number].verdict != ERROR and len(session.used) > 1
        order, seeds = (cases[::-1], session.used[1]) if reversed_only else (cases, session.used[0])
        position = len(cases) - 1 - number if reversed_only else number
        lost = (second if reversed_only else first)[number].returned is PROCESS_FAILED
        # When a whole process failed, no single case is to blame.
        kept = order if lost and verdict == ERROR else order[: position + 1]
        shown = cases[number]
        if verdict == FAIL:
            verdict, why, shown = _confirm(invariant, session, shown, first[number])
        return InvariantResult(
            invariant_id,
            verdict,
            evaluated,
            skipped,
            failing_case=shown,
            detail=f"{why} on {to_written(shown)}",
            sequence={
                "seeds": seeds.to_dict(),
                "cases": [to_written(case) for case in kept],
            },
        )
    result = PASS if enough else TOO_FEW
    detail = counts if enough else f"too few: {counts}"
    return InvariantResult(
        invariant_id,
        result,
        evaluated,
        skipped,
        whole and enough,
        detail=detail,
    )


def _confirm(
    invariant: ParsedInvariant,
    session: _Session,
    case: dict,
    seen: Run,
) -> tuple[str, str, dict]:
    """Repeat a failing case alone in a fresh process, then shrink it."""
    try:
        # A different result means earlier calls mattered.
        if session.run([case])[0].outcome != seen.outcome:
            return FLAKY, "it gave another outcome when run alone", case
        case = _shrink(invariant, session, case)
    except CannotStart:
        pass  # the failure was seen; it stands without being repeated or shrunk
    return FAIL, "the invariant is false", case


def _shrink(invariant: ParsedInvariant, session: _Session, case: dict) -> dict:
    """Try simpler values one input at a time, keeping a change only if the case still fails."""
    runs = 0
    improved = True
    while improved and runs < session.shrink_runs:
        improved = False
        for name, value_type in session.binding.inputs.items():
            case, tried = _shrink_input(
                invariant,
                session,
                case,
                name,
                value_type,
                session.shrink_runs - runs,
            )
            runs += tried.runs
            improved = improved or tried.improved
    return case


class _Tried(NamedTuple):
    runs: int
    improved: bool


def _shrink_input(
    invariant: ParsedInvariant,
    session: _Session,
    case: dict,
    name: str,
    value_type,
    allowed: int,
) -> tuple[dict, _Tried]:
    """The first simpler value of one input that still fails, within the runs allowed."""
    runs = 0
    for simpler in _simpler(case[name]):
        if runs >= allowed or not _allowed(value_type, simpler):
            continue
        runs += 1
        candidate = {**case, name: simpler}
        outcome = session.run([candidate])[0]
        if judge_case(invariant, candidate, outcome)[0] == FAIL:
            return candidate, _Tried(runs, True)
    return case, _Tried(runs, False)


def _simpler(value: object) -> list:
    match value:
        case bool():
            return []
        case int():
            half = value // 2 if value > 0 else -(-value // 2)
            return [each for each in (0, half) if abs(each) < abs(value)]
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
    low, high = value_type.bounds()
    return (low is None or low <= value) and (high is None or value <= high)


def replays_clean(
    ledger: Ledger,
    clause_id: str,
    invariant_id: str,
    sequences: list,
    runner: Runner,
    rng: random.Random | None = None,
) -> bool:
    """Whether every stored sequence passes again, in order and with its seeds (Q-40).

    The last case is the one that failed, so it must be evaluated: refusing it does not pass (Q-153).
    """
    binding, _ = checkable_binding(ledger, clause_id)
    record = next(
        (i for i in ledger.invariants if i.clause == clause_id and i.id == invariant_id),
        None,
    )
    if binding is None or record is None:
        return False
    invariant = parse_invariant(record.text, binding)
    session = _Session(binding, runner, [], rng or random.SystemRandom())
    for sequence in sequences:
        try:
            cases = [
                {name: t.parse(written[name]) for name, t in binding.inputs.items()}
                for written in sequence["cases"]
            ]
            seeds = Seeds(
                **{key: int(value) for key, value in sequence["seeds"].items()},
            )
            outcomes = session.run(cases, seeds)
        except (CannotStart, KeyError, TypeError, ValueError):
            return False
        verdicts = [judge_case(invariant, c, o)[0] for c, o in zip(cases, outcomes, strict=True)]
        if verdicts[-1] != PASS or any(verdict not in (PASS, None) for verdict in verdicts):
            return False
    return True
