"""The trust status of every clause, computed on each read and never stored."""

import subprocess
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from spec_ledger.ambiguity.questions import SEARCHED, Question, records_hash, search_for
from spec_ledger.config import CONFIG_NAME, Config, load_config, walk_project
from spec_ledger.judging import evidence, status
from spec_ledger.judging.checks import NO_CLAUSES, NO_LEDGER, check_project
from spec_ledger.judging.evidence import Evidence, Keys, check_hash, load_evidence
from spec_ledger.judging.failures import (
    EXAMPLES,
    PROPERTY,
    Failure,
    FailuresError,
    failures_path,
    load_failures,
)
from spec_ledger.judging.judge import PASS, binding_hash, checkable_binding
from spec_ledger.judging.status import UNCHECKED, Facts, headline
from spec_ledger.kits import kit_for_module, parse_call
from spec_ledger.runners.kit_runners import Fixed, KitRunners, RunnerChoice, call_of
from spec_ledger.runners.runner import CannotStart, Runner
from spec_ledger.spec.ledger import (
    CONFIRMING_OUTCOMES,
    DECISION_SOURCE_PREFIX,
    Binding,
    Clause,
    Ledger,
    LedgerError,
    ledger_path,
    load_ledger,
)
from spec_ledger.spec.moves import stray_record_errors
from spec_ledger.spec.reader import ORPHANED, SOURCE_CHANGED, match_clauses, spec_unreadable
from spec_ledger.spec.records import record_errors

NOT_COMMITTED = "records not committed"
NOT_COMPARABLE = "record changes cannot be checked"


@dataclass(frozen=True)
class ClauseStatus:
    """One clause's trust status. `evidence` is the headline and what the checks found or that none ran."""

    spec: str
    clause: str
    headline: str
    evidence: str
    flags: tuple[str, ...] = ()
    questions: tuple[Question, ...] = ()  # what the last search found, settled ones included
    spec_line: int | None = None  # 1-based line of the block the clause stands for; None when there is none
    search: str | None = None  # the state of the search; None for a spec with no accepted clause
    # Of the code as its binding's language kit hashes it. None without a binding or a run copy.
    code_hash: str | None = None

    @property
    def line(self) -> str:
        """The evidence and the state of the search, as the text report prints them."""
        return f"{self.evidence}; search: {self.search}" if self.search else self.evidence


@dataclass(frozen=True)
class Report:
    """The status of a project. `exit_code` is non-zero while a clause is failing, a failure is recorded or
    awaits confirmation, or a file is listed in `errors`. A spec that cannot be read is listed there."""

    clauses: tuple[ClauseStatus, ...]
    removed: tuple[Failure, ...]  # failures whose clause is gone, awaiting confirmation
    errors: tuple[str, ...]  # files that cannot be read, and records that are invalid
    exit_code: int
    # Of the code the statuses were checked against. None without a run copy, and when the clauses are bound
    # to code in several languages: each then has its own.
    code_hash: str | None = None


def shared_code_hash(clauses: Sequence[ClauseStatus], otherwise: str | None) -> str | None:
    """The code hash of the clauses that have one: None when they differ, `otherwise` when none has one."""
    hashes = {clause.code_hash for clause in clauses if clause.code_hash} or {otherwise}
    return hashes.pop() if len(hashes) == 1 else None


def report_project(
    root: Path,
    runner: Runner | None = None,
    fresh: bool = False,
    clock: Callable[[], datetime] | None = None,
    failed_builds: dict[str, CannotStart] | None = None,
) -> Report:
    """With `fresh`, run the oracle first and count only what that run recorded. A caller that just
    ran the checks gives the `failed_builds` of that run: "cannot run checks" is then decided by what a check
    needs, not by a cheap question to the daemon: the image, the project's own build and a container that
    Docker agrees to start."""
    config = load_config(root)
    since = None
    if fresh:
        clock = clock or (lambda: datetime.now(UTC))
        since = clock()
        failed_builds = {}
        # On CannotStart nothing newer than `since` exists, so nothing stored is counted.
        with suppress(CannotStart):
            check_project(root, runner, clock, failed_builds=failed_builds)

    stored = load_evidence(root)
    if since:
        stored = {k: e for k, e in stored.items() if datetime.fromisoformat(e.checked_at) >= since}

    clauses: list[ClauseStatus] = []
    errors: list[str] = []
    live: set[tuple[Path, str]] = set()
    still_failing = False
    calls: list[str] = []  # of the bindings that `check` would run
    # Only a run of the checks may build the image; a plain report looks it up (D-183).
    with _opened(root, config, runner, failed_builds) as opened:
        for spec, context in _spec_contexts(root, config.specs, opened, stored, errors):
            if not record_errors(context.ledger):
                clauses_run = [each for each in context.ledger.clauses if _would_run(context.ledger, each)]
                calls.extend(call_of(context.ledger, each) for each in clauses_run)
            # Counted whatever headline the clauses get, and when there are none.
            errors.extend(f"{spec}: {error}" for error in context.record_errors)
            if context.read_error:
                errors.append(context.read_error)
            anchors = zip(context.ledger.clauses, context.anchor_states, context.anchor_lines, strict=True)
            statuses = [context.status(clause, state, line) for clause, state, line in anchors]
            clauses.extend(statuses)
            ids = {clause.id for clause in context.ledger.clauses}
            live |= {(failures_path(root, spec).resolve(), clause_id) for clause_id in ids}
            still_failing |= any(key[0] in ids for key in context.failures)

        # Nothing was checked or confirmed current, which a gate on the exit code must not read as a pass.
        errors.extend(_cannot_run(root, config, opened, calls, failed_builds))
        python = opened.runner_for("") if opened else None
        code_hash = shared_code_hash(clauses, otherwise=python.code_hash if python else None)

    clauses.extend(_without_records(root, config.specs))
    clauses.sort(key=lambda each: config.specs.index(each.spec))
    removed = _removed_failures(root, live, errors)
    errors.extend(stray_record_errors(root, config.specs))
    failing = any(each.headline == "failing" for each in clauses)
    exit_code = int(bool(failing or still_failing or removed or errors))
    return Report(tuple(clauses), tuple(removed), tuple(errors), exit_code, code_hash)


def report_as_json(report: Report) -> dict:
    """The report as one JSON object: the code hash, the count of clauses by status, one entry per
    clause, the removed clauses and the errors. An entry's `reason` is its status line without the leading
    label."""
    counts = Counter(status.headline for status in report.clauses)
    clauses = [
        {
            "spec": status.spec,
            "clause": status.clause,
            "line": status.spec_line,
            "status": status.headline,
            "reason": status.line.partition(": ")[2],
            "code_hash": status.code_hash,
        }
        for status in report.clauses
    ]
    return {
        "code_hash": report.code_hash,
        "counts": dict(counts),
        "clauses": clauses,
        "removed": [removed_line(failure) for failure in report.removed],
        "errors": list(report.errors),
    }


def removed_line(failure: Failure) -> str:
    """The removed clause, and why it still counts against the project."""
    names = ", ".join(failure.failed)
    return f"{failure.clause}: recorded {failure.result} ({names}), awaiting your confirmation"


def _would_run(ledger: Ledger, clause: Clause) -> bool:
    """Whether `check` would run something for the clause of a ledger without record errors: a binding it may
    run, and an example or invariant."""
    binding, _ = checkable_binding(ledger, clause.id)
    if binding is None:
        return False
    return bool(ledger.accepted_examples({clause.id})) or any(
        i.clause == clause.id for i in ledger.invariants
    )


def _cannot_run(
    root: Path,
    config: Config,
    runners: RunnerChoice | None,
    calls: list[str],
    failed_builds: dict[str, CannotStart] | None,
) -> list[str]:
    """One error for each language that `calls` need and that cannot run, because its image or code cannot be
    built or Docker refused to start every container of it. One for all, naming no language, when no check ran
    just now (`failed_builds` is None), when Docker itself is down, or when the Python runner is the only one
    needed."""
    if not calls:
        return []
    cheap = failed_builds is None
    python = runners.runner_for("") if runners else None
    by_module = {parse_call(call).module: call for call in calls}
    needed = {
        kit_for_module(root, config.source_roots, module).label: runners.runner_for(call)
        for module, call in by_module.items()
        if runners
    }
    only_python = all(runner is python for runner in needed.values())
    if cheap or only_python or _cannot_start(python, cheap=True):
        problem = _cannot_start(python, cheap)
        if problem or cheap:
            return [f"cannot run checks: {problem}"] if problem else []
        # A slow daemon can look down and still start an image, so each language is asked.
    failed = failed_builds or {}
    problems = {
        label: _cannot_start(runner, cheap=False) or failed.get(label) for label, runner in needed.items()
    }
    return [
        f"cannot run checks: {problem}" + ("" if only_python else f" (needed for {label})")
        for label, problem in problems.items()
        if problem
    ]


def _cannot_start(runner: Runner | None, cheap: bool) -> str | None:
    """Why no check can run, or None when one can. When `cheap`, a runner that offers an `unavailable()`
    method (the Docker runner does; it is not part of the `Runner` protocol) is asked only that, so a status
    report never builds an image. Otherwise the runner is asked for its environment, as a check needs."""
    if runner is None:
        return "no run copy of the source can be made"
    ask = getattr(runner, "unavailable", None)
    if cheap and callable(ask):
        return cast("str | None", ask())
    try:
        runner.environment_hash()
    except CannotStart as error:
        return str(error)
    return None


def _without_records(root: Path, specs: tuple[str, ...]) -> list[ClauseStatus]:
    """One unchecked line for each readable spec that has no ledger, or a ledger with no accepted clause,
    as `check` says (`-` for no clause). A ledger that cannot be loaded is already in `errors`."""
    lines = []
    for spec in specs:
        if spec_unreadable(root, spec):
            continue
        path = ledger_path(root, spec)
        if not path.exists():
            reason = NO_LEDGER
        else:
            try:
                accepted = load_ledger(path).clauses
            except LedgerError:
                continue
            if accepted:
                continue
            reason = NO_CLAUSES
        lines.append(ClauseStatus(spec, "-", UNCHECKED, f"{UNCHECKED}: not checked: {reason}"))
    return lines


def status_label(name: str) -> str:
    """The headline as every status line prints it, such as `example-verified`."""
    return "source changed" if name == "source_changed" else name.replace("_", "-")


@contextmanager
def _opened(
    root: Path, config: Config, runner: Runner | None, failed_builds: dict[str, CannotStart] | None
) -> Iterator[RunnerChoice | None]:
    """The runners that say what is current, or None when no run copy can be made. Without `failed_builds`,
    the real ones only look up the images `check` built, and never build one."""
    build = failed_builds is not None
    try:
        with Fixed(runner) if runner else KitRunners(root, config, build, failed_builds) as opened:
            yield opened
    except CannotStart:
        yield None


def _spec_contexts(
    root: Path, specs: tuple[str, ...], runners: RunnerChoice | None, stored: dict, errors: list[str]
) -> "Iterator[tuple[str, _SpecContext]]":
    """Each spec with a ledger that can be read; one that cannot is noted in `errors`."""
    for spec in specs:
        context = _read_spec_context(root, spec, runners, stored, errors)
        if context is not None:
            yield spec, context


def _read_spec_context(
    root: Path, spec: str, runners: RunnerChoice | None, stored: dict, errors: list[str]
) -> "_SpecContext | None":
    """None for a spec with no ledger, or one that cannot be read, which is noted in `errors`."""
    if not ledger_path(root, spec).exists():
        # Nothing to judge, but a spec that cannot be read is still said so (Q-208).
        problem = spec_unreadable(root, spec)
        if problem:
            errors.append(problem)
        return None
    try:
        ledger = load_ledger(ledger_path(root, spec))
    except LedgerError as error:
        errors.append(str(error))
        return None
    return _SpecContext.read(root, spec, ledger, runners, stored)


def _removed_failures(root: Path, live: set[tuple[Path, str]], errors: list[str]) -> list[Failure]:
    """Recorded failures of clauses no longer there, from every failures file, so that deleting a
    ledger or dropping a spec hides nothing (Q-42)."""
    removed = []
    for path in sorted(walk_project(root, ".failures.yaml")):
        try:
            entries = load_failures(path)
        except FailuresError as error:
            errors.append(str(error))
            continue
        removed.extend(entry for entry in entries if (path.resolve(), entry.clause) not in live)
    return removed


@dataclass(frozen=True)
class _SpecContext:
    """What every clause of one spec is judged against."""

    root: Path
    spec: str
    ledger: Ledger
    runners: RunnerChoice | None
    stored: dict[tuple[str, str, str], Evidence]
    anchor_states: list[str]
    anchor_lines: list[int | None]  # the line of the block each clause now stands for, in the same order
    failures: dict[tuple[str, str], Failure]  # by clause and kind
    record_errors: tuple[str, ...]
    flags: tuple[str, ...]
    read_error: str = ""  # why the spec could not be read, which leaves every clause orphaned (Q-199)

    @classmethod
    def read(cls, root, spec, ledger, runners, stored) -> "_SpecContext":
        errors = record_errors(ledger)
        try:
            failures = {(e.clause, e.kind): e for e in load_failures(failures_path(root, spec))}
        except FailuresError as error:
            failures = {}
            errors.append(str(error))
        read_error = ""
        try:
            matches = match_clauses(root, spec, ledger.clauses)
        except (OSError, UnicodeDecodeError) as error:
            # Every clause reads orphaned, which is not the same as the spec saying nothing of it (Q-199).
            matches = [(ORPHANED, None)] * len(ledger.clauses)
            read_error = f"{root / spec}: cannot be read: {error}"
        states = [state for state, _ in matches]
        lines = [block.line if block else None for _, block in matches]
        records = [root / spec, ledger_path(root, spec), failures_path(root, spec), root / CONFIG_NAME]
        flags = _git_flags(root, records)
        errors_found = tuple(errors)
        return cls(
            root, spec, ledger, runners, stored, states, lines, failures, errors_found, flags, read_error
        )

    def status(self, clause: Clause, anchor_state: str, spec_line: int | None) -> ClauseStatus:
        binding = self.ledger.binding_of(clause)
        examples = self.ledger.accepted_examples({clause.id})
        invariants = [i for i in self.ledger.invariants if i.clause == clause.id]
        found = self.stored.get((self.spec, clause.id, EXAMPLES))
        properties = self.stored.get((self.spec, clause.id, PROPERTY))
        examples_pass = self._is_current_pass(clause, found)
        properties_pass = bool(invariants) and self._is_current_pass(clause, properties)
        failures = [
            self.failures[clause.id, k] for k in (EXAMPLES, PROPERTY) if (clause.id, k) in self.failures
        ]
        decisions = {
            f"{DECISION_SOURCE_PREFIX}{d.id}"
            for d in self.ledger.decisions
            if d.clause == clause.id
            and d.outcome in CONFIRMING_OUTCOMES
            # A pick made against text since changed, and not ticked again (Q-166).
            and not d.stale
        }
        search = search_for(self.root, self.spec, self.ledger, binding) if binding else None
        questions = search.questions if search else ()
        open_questions = sum(not question.settled for question in questions)
        facts = Facts(
            source_changed=anchor_state == SOURCE_CHANGED,
            failing=bool(failures or self.record_errors),
            ambiguous=bool(open_questions),
            property_checked=properties_pass and (not examples or examples_pass),
            example_verified=bool(examples) and examples_pass,
            human_confirmed=not (found or properties) and any(e.source in decisions for e in examples),
        )
        name = status.ORPHANED if anchor_state == ORPHANED else headline(facts)
        # Under "ambiguous", the line still says what the checks found.
        ambiguous = name == "ambiguous"
        if ambiguous:
            name = headline(replace(facts, ambiguous=False))

        parts = []
        if name == "property_checked":
            assert binding is not None and properties is not None  # the headline needs both
            parts = self._verified_parts(binding, examples, properties)
        elif name == "example_verified":
            assert binding is not None and found is not None  # the headline needs both
            parts = self._verified_parts(binding, examples, found)
            if invariants:
                parts.extend(self._invariant_parts(clause, invariants, properties))
        elif name == "failing" and self.record_errors:
            parts = [f"record error: {'; '.join(self.record_errors)}", "not checked"]
        elif name == "human_confirmed":
            parts = ["not checked"]
        elif name == UNCHECKED:
            parts = self._unchecked_parts(clause, examples, found or properties)
        elif not failures:
            parts = ["not checked"]
        for failure in failures:
            parts.extend(self._failure_parts(clause, binding, failure))
        if self.read_error:
            parts.insert(0, "the spec cannot be read")
        line = f"{status_label(name)}: {'; '.join(parts)}"
        if ambiguous:
            line = f"ambiguous: {open_questions} open question(s); beneath it, {line}"
            name = "ambiguous"
        searched = self._search_line(binding, search)
        runner = self.runners.runner_for(binding.call) if self.runners and binding else None
        code_hash = runner.code_hash or None if runner else None
        return ClauseStatus(
            self.spec, clause.id, name, line, self.flags, questions, spec_line, searched, code_hash
        )

    def _search_line(self, binding, search) -> str:
        if search is None:
            return "not searched"
        text = search.state
        if search.records_hash != records_hash(self.ledger, binding):
            text = "searched before records changed" if search.state == SEARCHED else search.state
        return f"{text} ({search.summary})" if search.summary else text

    def _is_current_pass(self, clause: Clause, found: Evidence | None) -> bool:
        return found is not None and found.result == PASS and not self._why_not_current(clause, found)

    def _invariant_parts(self, clause: Clause, invariants: list, found: Evidence | None) -> list[str]:
        """Why the invariants do not count, beside a verified examples line."""
        if found is None:
            return [f"{invariant.id} not checked" for invariant in invariants]
        stale = self._why_not_current(clause, found)
        return [f"invariants: {stale or found.detail}"]

    def _why_not_current(self, clause: Clause, found: Evidence) -> str:
        """Empty when every key equals its current value."""
        if self.runners is None:
            return "cannot confirm it is current: no run copy of the source can be made"
        runner = self.runners.runner_for(call_of(self.ledger, clause))
        try:
            environment = runner.environment_hash()
        except CannotStart as error:
            return f"cannot confirm it is current: {error}"
        # A status read does not build, so it has no build to compare: the recorded build is taken as current.
        build_hash = runner.build_hash or found.keys.build_hash
        now = Keys(
            runner.code_hash,
            check_hash(self.ledger, clause.id),
            environment,
            evidence.ORACLE_VERSION,
            build_hash,
        )
        changed = now.changed_since(found.keys)
        return f"out of date, changed: {', '.join(changed)}" if changed else ""

    def _verified_parts(self, binding: Binding, examples: list, found: Evidence) -> list[str]:
        answered = sum(e.source.startswith(DECISION_SOURCE_PREFIX) for e in examples)
        code = found.keys.code_hash[:12]
        if found.kind == PROPERTY:
            parts = [f"{found.detail} at {code}", f"{len(examples)} examples"]
        else:
            parts = [f"{len(examples)} of {len(examples)} examples at {code}"]
        parts += [
            f"sources: {len(examples) - answered} human, {answered} from an answer",
            "invariants are as written in the ledger and authorship is not established",
            "not detected: behavior outside these checks, or that depends on the clock",
        ]
        listed = {name for example in examples for name in example.expect}
        unchecked = [name for name in binding.outputs if name not in listed]
        if unchecked:
            parts.append(f"no example checks: {', '.join(unchecked)}")
        return parts

    def _unchecked_parts(self, clause: Clause, examples: list, found: Evidence | None) -> list[str]:
        if found:
            was = f"{found.result} at {found.keys.code_hash[:12]}"
            stale = self._why_not_current(clause, found)
            return [f"{stale}; was {was}"] if stale else [was, found.detail]
        binding = self.ledger.binding_of(clause)
        if binding is None:
            return ["not checked: no binding"]
        if not examples and not any(i.clause == clause.id for i in self.ledger.invariants):
            return ["not checked: no accepted example or invariant"]
        if binding.confirmed and binding.confirmed != binding_hash(binding):
            # Typically a merge or a hand edit; plain `report` keeps its exit code (D-207).
            return ["not checked: binding changed since it was confirmed; confirm it on the review page"]
        _, reason = checkable_binding(self.ledger, clause.id)
        return [f"not checked: {reason}" if reason else "not checked"]

    def _failure_parts(self, clause: Clause, binding: Binding | None, failure: Failure) -> list[str]:
        parts = [f"recorded {failure.result} ({', '.join(failure.failed)}) at {failure.code_hash[:12]}"]
        stale = [e.id for e in self.ledger.stale_examples({clause.id}) if e.id in failure.failed]
        if stale:
            parts.append(f"stale pick: {', '.join(stale)}")
        if failure.deleted:
            parts.append(f"deleted, awaiting your confirmation: {', '.join(failure.deleted)}")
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
