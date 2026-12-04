"""The trust status of every clause, computed on each read and never stored."""

import subprocess
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from spec_ledger import evidence, status
from spec_ledger.checks import PASS, binding_hash, check_project, failures_path, ledger_path
from spec_ledger.config import CONFIG_NAME, NOT_SPECS, Config, load_config
from spec_ledger.docker_runner import DockerRunner
from spec_ledger.evidence import Evidence, Keys, check_hash, load_evidence
from spec_ledger.failures import Failure, FailuresError, load_failures
from spec_ledger.ledger import DECISION_SOURCE_PREFIX, Clause, Ledger, LedgerError, load_ledger
from spec_ledger.reader import ORPHANED, SOURCE_CHANGED, anchor_states, read_spec
from spec_ledger.records import GENERATED, binding_of, record_errors
from spec_ledger.runner import CannotStart, Runner
from spec_ledger.status import UNCHECKED, Facts, headline

NOT_COMMITTED = "records not committed"
NOT_COMPARABLE = "record changes cannot be checked"
CONFIRMING_OUTCOMES = ("picked", "in_spec")


@dataclass(frozen=True)
class ClauseStatus:
    spec: str
    clause: str
    headline: str
    line: str
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Report:
    clauses: tuple[ClauseStatus, ...]
    removed: tuple[Failure, ...]  # failures whose clause is gone, awaiting confirmation
    errors: tuple[str, ...]  # files that cannot be read as records
    exit_code: int


def report_project(root: Path, runner: Runner | None = None, fresh: bool = False) -> Report:
    """With `fresh`, run the oracle first and count only what that run recorded."""
    config = load_config(root)
    since = None
    if fresh:
        since = datetime.now(UTC)
        try:
            check_project(root, runner)
        except CannotStart:
            pass  # nothing newer than `since` exists, so nothing stored is counted

    stored = load_evidence(root)
    if since:
        stored = {k: e for k, e in stored.items() if datetime.fromisoformat(e.checked_at) >= since}

    clauses: list[ClauseStatus] = []
    errors: list[str] = []
    live: set[tuple[Path, str]] = set()
    still_failing = False
    with _opened(root, config, runner) as opened:
        for spec in config.specs:
            if not ledger_path(root, spec).exists():
                continue
            try:
                ledger = load_ledger(ledger_path(root, spec))
            except LedgerError as error:
                errors.append(str(error))
                continue
            context = _SpecContext.read(root, spec, ledger, opened, stored)
            # Counted whatever headline the clauses get, and when there are none.
            errors.extend(f"{spec}: {error}" for error in context.record_errors)
            for clause, state in zip(ledger.clauses, context.anchor_states):
                clauses.append(context.status(clause, state))
                live.add((failures_path(root, spec).resolve(), clause.id))
                still_failing |= clause.id in context.failures

    removed = []
    # Every failures file, so that deleting a ledger or dropping a spec hides nothing (Q-42).
    for path in sorted(root.rglob("*.failures.yaml")):
        if set(path.relative_to(root).parts) & set(NOT_SPECS):
            continue
        try:
            entries = load_failures(path)
        except FailuresError as error:
            errors.append(str(error))
            continue
        removed.extend(entry for entry in entries if (path.resolve(), entry.clause) not in live)

    failing = any(each.headline == "failing" for each in clauses)
    exit_code = int(bool(failing or still_failing or removed or errors))
    return Report(tuple(clauses), tuple(removed), tuple(errors), exit_code)


@contextmanager
def _opened(root: Path, config: Config, runner: Runner | None) -> Iterator[Runner | None]:
    """The runner that says what is current, or None when no run copy can be made."""
    try:
        with nullcontext(runner) if runner else DockerRunner(root, config) as opened:
            yield opened
    except CannotStart:
        yield None


@dataclass(frozen=True)
class _SpecContext:
    """What every clause of one spec is judged against."""

    spec: str
    ledger: Ledger
    runner: Runner | None
    stored: dict[tuple[str, str], Evidence]
    anchor_states: list[str]
    failures: dict[str, Failure]
    record_errors: tuple[str, ...]
    flags: tuple[str, ...]

    @classmethod
    def read(cls, root, spec, ledger, runner, stored) -> "_SpecContext":
        errors = record_errors(ledger)
        try:
            failures = {entry.clause: entry for entry in load_failures(failures_path(root, spec))}
        except FailuresError as error:
            failures = {}
            errors.append(str(error))
        try:
            reading = read_spec((root / spec).read_text(encoding="utf-8"))
            anchors = [(c.anchor.headings, c.anchor.hash) for c in ledger.clauses]
            states = anchor_states(anchors, reading)
        except (OSError, UnicodeDecodeError):
            states = [ORPHANED] * len(ledger.clauses)
        records = [root / spec, ledger_path(root, spec), failures_path(root, spec), root / CONFIG_NAME]
        flags = _git_flags(root, records)
        return cls(spec, ledger, runner, stored, states, failures, tuple(errors), flags)

    def status(self, clause: Clause, anchor_state: str) -> ClauseStatus:
        examples = [e for e in self.ledger.examples if e.clause == clause.id and e.source != GENERATED]
        found = self.stored.get((self.spec, clause.id))
        stale = self._why_not_current(clause, found) if found else ""
        current_pass = found is not None and not stale and found.result == PASS
        failure = self.failures.get(clause.id)
        decisions = {
            f"{DECISION_SOURCE_PREFIX}{d.id}"
            for d in self.ledger.decisions
            if d.clause == clause.id and d.outcome in CONFIRMING_OUTCOMES
        }
        facts = Facts(
            source_changed=anchor_state == SOURCE_CHANGED,
            failing=bool(failure or self.record_errors),
            ambiguous=False,  # open questions arrive with search (M6)
            property_checked=False,  # invariants are not run yet (M4)
            example_verified=bool(examples) and current_pass,
            human_confirmed=found is None and any(e.source in decisions for e in examples),
        )
        name = status.ORPHANED if anchor_state == ORPHANED else headline(facts)

        parts = []
        if name == "example_verified":
            parts = self._verified_parts(clause, examples, found)
        elif name == "failing" and self.record_errors:
            parts = [f"record error: {'; '.join(self.record_errors)}", "not checked"]
        elif name == "human_confirmed":
            parts = ["not checked"]
        elif name == UNCHECKED:
            parts = self._unchecked_parts(clause, examples, found, stale)
        elif not failure:
            parts = ["not checked"]
        if failure:
            parts.extend(self._failure_parts(clause, failure))
        label = name.replace("_", "-") if name != "source_changed" else "source changed"
        line = f"{label}: {'; '.join(parts)}"
        return ClauseStatus(self.spec, clause.id, name, line, self.flags)

    def _why_not_current(self, clause: Clause, found: Evidence) -> str:
        """Empty when all four keys equal their current values."""
        if self.runner is None:
            return "cannot confirm it is current: no run copy of the source can be made"
        try:
            environment = self.runner.environment_hash()
        except CannotStart as error:
            return f"cannot confirm it is current: {error}"
        now = Keys(
            self.runner.code_hash, check_hash(self.ledger, clause.id), environment, evidence.ORACLE_VERSION
        )
        changed = now.changed_since(found.keys)
        return f"out of date, changed: {', '.join(changed)}" if changed else ""

    def _verified_parts(self, clause: Clause, examples: list, found: Evidence) -> list[str]:
        answered = sum(e.source.startswith(DECISION_SOURCE_PREFIX) for e in examples)
        parts = [
            f"{len(examples)} of {len(examples)} examples at {found.keys.code_hash[:12]}",
            f"sources: {len(examples) - answered} human, {answered} from an answer",
            "invariants are as written in the ledger and authorship is not established",
            "not detected: behavior outside these examples, or that depends on the clock",
        ]
        binding = binding_of(self.ledger, clause)
        listed = {name for example in examples for name in example.expect}
        unchecked = [name for name in binding.outputs if name not in listed]
        if unchecked:
            parts.append(f"no example checks: {', '.join(unchecked)}")
        parts.extend(f"{i.id} not checked" for i in self.ledger.invariants if i.clause == clause.id)
        return parts

    def _unchecked_parts(self, clause: Clause, examples: list, found: Evidence | None, stale: str) -> list[str]:
        if found and stale:
            return [f"{stale}; was {found.result} at {found.keys.code_hash[:12]}"]
        if found:
            return [f"{found.result} at {found.keys.code_hash[:12]}"]
        if binding_of(self.ledger, clause) is None:
            return ["not checked: no binding"]
        if not examples:
            return ["not checked: no accepted example"]
        return ["not checked"]

    def _failure_parts(self, clause: Clause, failure: Failure) -> list[str]:
        parts = [
            f"recorded {failure.result} ({', '.join(failure.failed)}) at {failure.code_hash[:12]}",
        ]
        if failure.deleted:
            parts.append(f"deleted, awaiting your confirmation: {', '.join(failure.deleted)}")
        binding = binding_of(self.ledger, clause)
        if binding is None or binding_hash(binding) != failure.binding_hash:
            parts.append("the binding changed, awaiting your confirmation")
        return parts


def _git_flags(root: Path, records: list[Path]) -> tuple[str, ...]:
    """Whether any record differs from the last commit, ignored and untracked files included."""
    paths = [str(path.resolve()) for path in records]
    command = ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all", "--ignored", "--"]
    try:
        found = subprocess.run([*command, *paths], capture_output=True)
    except OSError:
        return (NOT_COMPARABLE,)
    if found.returncode != 0:
        return (NOT_COMPARABLE,)
    return (NOT_COMMITTED,) if found.stdout.strip() else ()
