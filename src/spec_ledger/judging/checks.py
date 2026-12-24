"""Check a project: run the judge over every clause, then record what it found."""

import logging
import random
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path

from spec_ledger.config import load_config
from spec_ledger.judging import evidence
from spec_ledger.judging.evidence import Evidence, Keys, check_hash, store_evidence
from spec_ledger.judging.failures import (
    EXAMPLES,
    PROPERTY,
    ClauseRun,
    Failure,
    FailuresError,
    after_run,
    failures_path,
    load_failures,
    update_failures,
)
from spec_ledger.judging.judge import (
    ERROR,
    FAIL,
    FLAKY,
    PASS,
    RECORD_ERROR,
    ClauseCheck,
    binding_hash,
    check_clause,
)
from spec_ledger.judging.properties import PropertyCheck, check_properties, replays_clean
from spec_ledger.runners.kit_runners import Fixed, KitRunners, RunnerChoice, call_of
from spec_ledger.runners.runner import CannotStart, Runner
from spec_ledger.spec.ledger import Ledger, LedgerError, ledger_path, load_ledger
from spec_ledger.spec.reader import MATCHED, match_clauses, spec_unreadable
from spec_ledger.spec.records import record_errors

# Why a spec has no clause to check, said by `check` and by a report.
NO_LEDGER = "no ledger beside it yet"
NO_CLAUSES = "no accepted clauses"
log = logging.getLogger(__name__)


def check_project(
    root: Path,
    runner: Runner | None = None,
    clock: Callable[[], datetime] | None = None,
    rng: random.Random | None = None,
    failed_builds: dict[str, CannotStart] | None = None,
) -> list[ClauseCheck]:
    """Check every clause of every spec, then write the evidence and update the failures files. Each clause
    runs in the container of the kit its module is written in, unless the caller gave one runner for all.
    `failed_builds` receives the image builds that failed, for the report that follows."""
    config = load_config(root)
    clock = clock or (lambda: datetime.now(UTC))
    rng = rng or random.SystemRandom()
    started = clock()
    checks = []
    with Fixed(runner) if runner else KitRunners(root, config, failed_builds=failed_builds) as opened:
        for spec in config.specs:
            found = _check_readable_spec(root, spec, opened, started, clock, rng)
            checks.extend(replace(check, spec=spec) for check in found)
    for check in checks:
        if check.result is None and check.reason:
            # The reason is also logged, so a test run that fails on a clause shows why it did not start.
            log.warning("%s did not start: %s", check.clause, check.reason)
    return checks


def checked_count(checks: list[ClauseCheck]) -> int:
    """How many clauses had a check run. The line for a spec with no clause to check does not count."""
    return sum(
        check.clause != "-" and bool(check.result or (check.properties and check.properties.result))
        for check in checks
    )


def _check_readable_spec(
    root: Path,
    spec: str,
    runners: RunnerChoice,
    started: datetime,
    clock: Callable[[], datetime],
    rng: random.Random,
) -> list[ClauseCheck]:
    try:
        return _check_spec(root, spec, runners, started, clock, rng)
    except LedgerError as error:
        return [ClauseCheck("-", RECORD_ERROR, str(error))]


def _check_spec(
    root: Path,
    spec: str,
    runners: RunnerChoice,
    started: datetime,
    clock: Callable[[], datetime],
    rng: random.Random,
) -> list[ClauseCheck]:
    """Every clause in one spec's ledger, or one line saying why there is none."""
    problem = spec_unreadable(root, spec)
    if problem:
        # Without the spec no clause can be matched to it, so nothing is run or recorded (Q-199).
        return [ClauseCheck("-", RECORD_ERROR, problem)]
    path = ledger_path(root, spec)
    if not path.exists():
        return [ClauseCheck("-", None, NO_LEDGER)]
    ledger = load_ledger(path)
    errors = record_errors(ledger)
    if not ledger.clauses:
        if errors:
            return [ClauseCheck("-", RECORD_ERROR, "; ".join(errors))]
        return [ClauseCheck("-", None, NO_CLAUSES)]
    try:
        failures = load_failures(failures_path(root, spec))
    except FailuresError as error:
        return [ClauseCheck(clause.id, RECORD_ERROR, str(error)) for clause in ledger.clauses]

    entries = {e.clause: e for e in failures if e.kind == PROPERTY}
    checks, replayed = [], {}
    for clause in ledger.clauses:
        runner = runners.runner_for(call_of(ledger, clause))
        check = check_clause(ledger, clause.id, runner, rng)
        if any(i.clause == clause.id for i in ledger.invariants) and not errors:
            # Stored sequences first, then a full pass in the same run (Q-40).
            replayed |= _replayed(
                ledger,
                clause.id,
                entries.get(clause.id),
                runner,
                rng,
            )
            check = replace(
                check,
                properties=check_properties(ledger, clause.id, runner, rng=rng),
            )
        checks.append(check)
    if not errors:
        try:
            _record(root, spec, ledger, checks, runners, started, replayed, clock)
        except (OSError, UnicodeDecodeError, FailuresError) as error:
            checks.append(
                ClauseCheck(
                    "-",
                    RECORD_ERROR,
                    f"results could not be recorded: {error}",
                ),
            )
    return checks


def _replayed(
    ledger: Ledger,
    clause_id: str,
    entry: Failure | None,
    runner: Runner,
    rng: random.Random,
) -> dict:
    """Whether each stored sequence of a recorded failure passes again."""
    stored = entry.replay if entry else {}
    return {
        (clause_id, name): replays_clean(
            ledger,
            clause_id,
            name,
            sequences,
            runner,
            rng,
        )
        for name, sequences in stored.items()
    }


def _record(
    root: Path,
    spec: str,
    ledger: Ledger,
    checks: list[ClauseCheck],
    runners: RunnerChoice,
    started: datetime,
    replayed: dict,
    clock: Callable[[], datetime],
) -> None:
    recorded = _recorded(root, spec, ledger, checks, runners, started, replayed)
    now = clock()

    def apply(entries):
        by_key = {(entry.clause, entry.kind): entry for entry in entries}
        for run, _ in recorded:
            key = (run.clause, run.kind)
            by_key[key] = after_run(by_key.get(key), run, now)
        return tuple(entry for entry in by_key.values() if entry is not None)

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
                keys=Keys(run.code_hash, run.check_hash, run.env_hash, run.oracle_version, run.build_hash),
                runs=tuple(asdict(seeds) for seeds in outcome.seeds) if outcome else (),
                checked_at=now.isoformat(),
                kind=run.kind,
                case_seed=getattr(outcome, "case_seed", 0),
            )
            for run, outcome in recorded
            # A check that could not start leaves no evidence.
            if run.result is not None
        ],
    )


def _recorded(
    root,
    spec,
    ledger,
    checks,
    runners,
    started,
    replayed,
) -> list[tuple[ClauseRun, ClauseCheck | PropertyCheck | None]]:
    """For each clause and kind of check: what the failures file needs, with the check it came from."""
    # Not caught: a spec that became unreadable since the check began records nothing (the caller notes it).
    states = [state for state, _ in match_clauses(root, spec, ledger.clauses)]

    recorded = []
    for clause, check, state in zip(ledger.clauses, checks, states, strict=False):
        binding = ledger.binding_of(clause)
        # What both kinds of check on this clause have in common.
        base = ClauseRun(
            clause=clause.id,
            started=started,
            accepted=(),
            verdicts={},
            result=None,
            detail="",
            binding_hash=binding_hash(binding) if binding else "",
            code_hash="",
            check_hash=check_hash(ledger, clause.id),
            env_hash="",
            oracle_version=evidence.ORACLE_VERSION,
            anchor_matched=state == MATCHED,
        )
        examples = tuple(e.id for e in ledger.accepted_examples({clause.id}))
        stale = tuple(e.id for e in ledger.stale_examples({clause.id}))
        runner = runners.runner_for(call_of(ledger, clause))
        run = _ran(base, check, runner, kind=EXAMPLES, accepted=examples, verdicts=dict(check.verdicts),
                   detail=check.reason, sequences={}, stale=stale)  # fmt: skip
        recorded.append((run, check))
        recorded.append(
            _recorded_property(
                ledger,
                clause.id,
                check.properties,
                base,
                runner,
                replayed,
            ),
        )
    return recorded


def _ran(base: ClauseRun, outcome, runner: Runner, **found) -> ClauseRun:
    """`base` with what one kind of check found, and what it ran on if it ran at all."""
    if outcome is None or outcome.result is None:
        return replace(base, **{**found, "result": None})
    try:
        environment = runner.environment_hash()
    except CannotStart:
        environment = "unknown"  # never equal to a current one
    # A runner for a kit with no build step has an empty build_hash.
    build_hash = runner.build_hash
    return replace(
        base,
        result=outcome.result,
        code_hash=runner.code_hash,
        env_hash=environment,
        build_hash=build_hash,
        **found,
    )


def _recorded_property(
    ledger: Ledger,
    clause_id: str,
    found,
    base: ClauseRun,
    runner: Runner,
    replayed: dict,
) -> tuple[ClauseRun, PropertyCheck | None]:
    # Recorded even with no invariant left, so a deleted one is marked deleted.
    invariants = tuple(i.id for i in ledger.invariants if i.clause == clause_id)
    verdicts, sequences = {}, {}
    for result in found.invariants if found else ():
        found_wrong = result.result in (FAIL, FLAKY, ERROR)
        if found_wrong:
            verdicts[result.id] = result.result
        elif result.result == PASS and replayed.get((clause_id, result.id), True):
            verdicts[result.id] = PASS
        if found_wrong and result.sequence:
            sequences[result.id] = result.sequence
    replay_failed = tuple(n for (c, n), clean in replayed.items() if c == clause_id and not clean)
    detail = found.reason if found else ""
    run = _ran(base, found, runner, kind=PROPERTY, accepted=invariants, verdicts=verdicts, detail=detail,
               sequences=sequences, replay_failed=replay_failed)  # fmt: skip
    return run, found
