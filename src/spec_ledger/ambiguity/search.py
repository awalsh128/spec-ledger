"""Search for disagreement: sample candidates, discard the unusable, and group the rest by outcome.

Candidates only propose. Nothing here marks a clause verified.
"""

import ast
import hashlib
import json
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from spec_ledger.ambiguity.grouping import ReadingGroup, Split, merge
from spec_ledger.ambiguity.probes import Probe, make_probes
from spec_ledger.ambiguity.questions import (
    NOT_COMPLETED,
    RAISES,
    SEARCHED,
    Question,
    is_settled,
    store_search,
)
from spec_ledger.ambiguity.sampler import (
    TEMPLATE_VERSION,
    Sample,
    Sampler,
    build_prompt,
    candidate_name,
    extract_code,
)
from spec_ledger.config import Config, Limits, load_config
from spec_ledger.judging.compare import encode
from spec_ledger.judging.generator import to_written
from spec_ledger.judging.judge import (
    ERROR,
    PASS,
    Run,
    binding_hash,
    check_clause,
    checkable_binding,
    read_reply,
)
from spec_ledger.judging.properties import judge_case
from spec_ledger.runners.docker_runner import DockerRunner
from spec_ledger.runners.runner import CannotStart, Runner, Seeds
from spec_ledger.spec.invariants import parse_invariant
from spec_ledger.spec.ledger import Binding, Ledger, ledger_path, load_ledger
from spec_ledger.spec.records import record_errors
from spec_ledger.store import STATE_DIR, replace_file, state_dir

CANDIDATES = 8
# A search's state as `search` reports and logs it. The stored search says SEARCHED for the same state.
COMPLETED = "completed"
RUN_SEEDS = (Seeds(random=1, hash=1), Seeds(random=2, hash=2))
CANDIDATE_MODULE = "candidate"  # the module every candidate is written as
UNSTEADY = "gave different results on repeated runs"


@dataclass(frozen=True)
class Disagreement:
    """An input on which usable candidates behave differently."""

    inputs: dict[str, object]  # as a ledger writes them
    readings: tuple[ReadingGroup, ...]
    probes: int  # how many probes split this way


@dataclass(frozen=True)
class ProbeFailure:
    """An input on which some candidates gave no outcome."""

    inputs: dict[str, object]
    failed: int  # candidates that crashed, timed out or raised an unlisted exception here


class Discard(NamedTuple):
    """A candidate set aside, and why."""

    reason: str
    candidate: int  # its number in the order sampled


@dataclass(frozen=True)
class SearchResult:
    """What one search of one bound function found. `state` is COMPLETED only if at least one probe was
    answered by two candidates.
    """

    spec: str
    clause: str  # the clause that holds the binding
    state: str
    usable: int = 0
    probes: int = 0
    discarded: tuple[Discard, ...] = ()
    disagreements: tuple[Disagreement, ...] = ()  # open ones, ranked
    suppressed: int = 0  # dismissed or already settled by the records
    reason: str = ""
    compared: int = 0  # probes where at least two candidates gave an outcome
    failures: tuple[ProbeFailure, ...] = ()


@dataclass(frozen=True)
class Function:
    """One bound function: the clause holding a confirmed binding, or why a spec cannot be searched."""

    spec: str
    ledger: Ledger | None
    clause: str
    problem: str = ""


def searchable(root: Path) -> list[Function]:
    """The functions of every configured spec that have a confirmed binding of supported types, and an entry
    with `problem` for each ledger with record errors.
    """
    return [function for spec in load_config(root).specs for function in _functions_of(root, spec)]


def _functions_of(root: Path, spec: str) -> list[Function]:
    path = ledger_path(root, spec)
    if not path.exists():
        return []
    ledger = load_ledger(path)
    errors = record_errors(ledger)
    if errors:
        return [Function(spec, None, "-", f"record error: {'; '.join(errors)}")]
    return [
        Function(spec, ledger, clause.id)
        for clause in ledger.clauses
        if isinstance(clause.binding, Binding) and checkable_binding(ledger, clause.id)[0]
    ]


def search_project(
    root: Path,
    sampler: Sampler,
    count: int = CANDIDATES,
) -> list[SearchResult]:
    """Search each searchable function with `count` sampled candidates, storing the open questions. Raises
    CannotStart when no session or container can be run.
    """
    limits = load_config(root).limits
    results = []
    for function in searchable(root):
        if function.problem:
            results.append(
                SearchResult(function.spec, "-", NOT_COMPLETED, reason=function.problem),
            )
            continue
        try:
            results.append(_search_function(root, function, sampler, count, limits))
        except (ArithmeticError, ValueError) as error:
            reason = f"no probes can be made: {error}"
            results.append(
                SearchResult(
                    function.spec,
                    function.clause,
                    NOT_COMPLETED,
                    reason=reason,
                ),
            )
    return results


def source_problem(source: str, binding: Binding) -> str | None:
    """Why this candidate cannot be used, judging from its text alone."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return "does not parse"
    function = candidate_name(binding)
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module if node.level == 0 and node.module else ".")
    for name in imported:
        if name.partition(".")[0] not in sys.stdlib_module_names:
            return f"imports {name}, outside the standard library"

    defined = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    if function not in defined:
        return f"does not define {function}"
    arguments = defined[function].args
    named = [a.arg for a in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs)]
    if set(named) != set(binding.inputs) or arguments.posonlyargs:
        return f"signature is not {', '.join(binding.inputs)}"
    return None


def _search_function(
    root: Path,
    function: Function,
    sampler: Sampler,
    count: int,
    limits: Limits,
) -> SearchResult:
    ledger, clause_id = function.ledger, function.clause
    if ledger is None:
        raise ValueError(f"{function.spec}: no ledger to search")
    binding = ledger.required_binding_of(
        next(c for c in ledger.clauses if c.id == clause_id),
    )
    ids = [c.id for c in ledger.sharing(binding)]
    probes = make_probes(ledger, clause_id, seed=0)
    runnable, candidate = _bound_to_candidate(ledger, binding)

    discarded: list[Discard] = []
    outcomes: list[list[Run]] = []
    sources: list[str] = []
    first_failure: CannotStart | None = None
    failed_sessions = 0
    for number in range(count):
        try:
            sample = _cached_sample(
                root,
                sampler,
                build_prompt(ledger, clause_id, number),
                number,
            )
        except CannotStart as error:
            first_failure = first_failure or error
            failed_sessions += 1
            discarded.append(Discard(f"no session: {error}", number))
            continue
        answers, problem = _candidate(sample, candidate, runnable, ids, probes, limits)
        if problem:
            discarded.append(Discard(problem, number))
            continue
        source = extract_code(sample.text)
        assert source is not None  # a sample without one was discarded above
        outcomes.append(answers)
        sources.append(source)
    # Nothing could be sampled at all: that is a setup problem, not a result.
    if first_failure is not None and failed_sessions == count:
        raise first_failure

    found = _Found()
    if len(outcomes) >= 2:
        splits = [
            _split(probe.inputs, [answers[n] for answers in outcomes]) for n, probe in enumerate(probes)
        ]
        found = _found(runnable, candidate, ids, splits, sources, limits)
    summary = (
        f"{sampler.identity}, {len(outcomes)} candidates, {len(probes)} probes, "
        f"{len(discarded)} discarded, {found.suppressed} settled or suppressed"
    )
    state = SEARCHED if found.compared else NOT_COMPLETED
    store_search(root, function.spec, clause_id, ledger, found.questions, state, summary)
    return SearchResult(
        function.spec,
        clause_id,
        COMPLETED if found.compared else NOT_COMPLETED,
        usable=len(outcomes),
        probes=len(probes),
        discarded=tuple(discarded),
        disagreements=found.disagreements,
        suppressed=found.suppressed,
        compared=found.compared,
        failures=found.failures,
    )


def _bound_to_candidate(ledger: Ledger, binding: Binding) -> tuple[Ledger, Binding]:
    """The ledger with this function's clauses bound to a candidate's plain Python function, and that binding.
    The project's own call names a module in the project's language, such as `.` in Go or `lib/price` in C++,
    which Python may not be able to import."""
    call = f"{CANDIDATE_MODULE}:{candidate_name(binding)}"
    unconfirmed = replace(binding, call=call)
    # The person confirmed the project's binding, and only its call differs.
    candidate = replace(unconfirmed, confirmed=binding_hash(unconfirmed))
    clauses = [replace(c, binding=candidate) if c.binding == binding else c for c in ledger.clauses]
    return replace(ledger, clauses=tuple(clauses)), candidate


@dataclass(frozen=True)
class _Found:
    """What comparing the candidates found; empty when fewer than two could be compared."""

    disagreements: tuple[Disagreement, ...] = ()
    failures: tuple[ProbeFailure, ...] = ()
    compared: int = 0  # probes where at least two candidates gave an outcome
    suppressed: int = 0
    questions: list[Question] = field(default_factory=list)  # open ones ranked, then settled ones


def _found(
    ledger: Ledger,
    binding: Binding,
    ids: list[str],
    splits: list[Split],
    sources: list[str],
    limits: Limits,
) -> _Found:
    """The disagreements and questions to keep: open ones shrunk, merged and ranked, then settled ones."""
    compared = sum(sum(s is not None for s in split.shown) >= 2 for split in splits)
    failures = tuple(
        ProbeFailure(split.inputs, split.shown.count(None)) for split in splits if None in split.shown
    )
    live: list[Split] = []
    settled: list[Question] = []
    # Suppression applies to each disagreement, before any are merged.
    for split in splits:
        if not split.disagrees:
            continue
        question = _question(split)
        if is_settled(ledger, binding, question.inputs, question.readings):
            settled.append(question)
        else:
            live.append(split)

    examples = [
        {name: t.parse(e.given[name]) for name, t in binding.inputs.items()}
        for e in ledger.accepted_examples(set(ids))
        if set(e.given) == set(binding.inputs)
    ]

    def split_all(inputs: list[dict]) -> list[Split]:
        probes = [Probe(each, "shrink") for each in inputs]
        answers = [_run_source(source, binding, probes, limits) for source in sources]
        return [_split(each, [a[n] for a in answers]) for n, each in enumerate(inputs)]

    disagreements, questions = [], []
    for merged in merge(live):
        original = _question(merged.witness)
        small = merged.witness.shrink(binding, examples, split_all)
        question = _question(small)
        # A smaller input the records already settle would hide the question, so keep the original.
        if is_settled(ledger, binding, question.inputs, question.readings):
            small, question = merged.witness, original
        disagreements.append(
            Disagreement(question.inputs, tuple(small.readings()), merged.probes),
        )
        questions.append(question)
    # Every settled input is kept, so that removing the record behind one reopens it.
    questions += settled
    return _Found(tuple(disagreements), failures, compared, len(settled), questions)


def _split(inputs: dict, answers: list[Run]) -> Split:
    behaviours = [_behaviour(answer) for answer in answers]
    return Split(
        inputs,
        tuple(shown for shown, _ in behaviours),
        tuple(output for _, output in behaviours),
    )


def _question(split: Split) -> Question:
    readings = split.readings()
    return Question(
        to_written(split.inputs),
        [reading.output for reading in readings],
        counts=[reading.candidates for reading in readings],
    )


def _behaviour(answer: Run) -> tuple[str | None, dict | None]:
    """A candidate's behaviour on one input: as text that is equal when the behaviour is, and as a ledger
    writes it. Both None when it gave no outcome.
    """
    if answer.outcome is None:
        return None, None
    kind, got = answer.outcome
    if kind == "raised":
        return f"raises {got}", {RAISES: got}
    if kind == "invalid":
        return f"returns an invalid value: {got}", {"invalid": str(got)}
    shown = ", ".join(f"{name}={shown_value(value)}" for name, value in sorted(got.items()))
    return shown, to_written(got)


def _candidate(
    sample: Sample,
    binding: Binding,
    ledger: Ledger,
    ids: list[str],
    probes: list[Probe],
    limits: Limits,
) -> tuple[list[Run], str]:
    """The candidate's outcome on each probe, or no outcomes and why it is set aside."""
    if sample.tool_calls:
        return [], "its session used a tool"
    source = extract_code(sample.text)
    if source is None:
        return [], "no single code block"
    problem = source_problem(source, binding)
    if problem:
        return [], problem
    try:
        with _runner_of(source, limits) as runner:
            # Checked one clause at a time, stopping at the first that fails.
            problems = (_breaks_examples(ledger, clause_id, runner) for clause_id in ids)
            problem = next(filter(None, problems), "")
            if problem:
                return [], problem
            first, second = _run_twice(runner, binding, probes)
    except CannotStart as error:
        # The container itself works if Docker does; this is the candidate's function missing.
        if "function not found" not in str(error):
            raise
        return [], f"does not run: {error}"
    if all(answer.verdict == ERROR for answer in first):
        return [], f"does not run: {first[0].reason}" if first else "no probes"
    if [a.outcome for a in first] != [a.outcome for a in second]:
        return [], UNSTEADY
    broken = _broken_invariant(ledger, ids, binding, probes, first)
    return ([], f"failed {broken}") if broken else (first, "")


def _run_source(
    source: str,
    binding: Binding,
    probes: list[Probe],
    limits: Limits,
) -> list[Run]:
    """The candidate's outcome on each input tried while shrinking. An outcome that differs between the two
    runs counts as none, so a candidate that answers unsteadily cannot make the witness of a question.
    """
    with _runner_of(source, limits) as runner:
        first, second = _run_twice(runner, binding, probes)
    return [
        one if one.outcome == other.outcome else Run(ERROR, None, UNSTEADY)
        for one, other in zip(first, second, strict=True)
    ]


def _run_twice(
    runner: Runner,
    binding: Binding,
    probes: list[Probe],
) -> tuple[list[Run], list[Run]]:
    """Each probe's outcome in two runs, with different seeds, the second in reverse order so that a
    result depending on earlier calls shows.
    """
    first = _answers(runner, binding, probes, RUN_SEEDS[0])
    second = _answers(runner, binding, probes[::-1], RUN_SEEDS[1])[::-1]
    return first, second


@contextmanager
def _runner_of(source: str, limits: Limits) -> Iterator[Runner]:
    """A candidate runs like repository code: in a container with no network, holding only itself."""
    with tempfile.TemporaryDirectory(prefix="spec-ledger-candidate-") as directory:
        path = Path(directory, "src", f"{CANDIDATE_MODULE}.py")
        path.parent.mkdir()
        path.write_text(source, encoding="utf-8")
        config = Config(specs=(), source_roots=("src",), limits=limits)
        with DockerRunner(Path(directory), config) as runner:
            yield runner


def _breaks_examples(ledger: Ledger, clause_id: str, runner: Runner) -> str:
    check = check_clause(ledger, clause_id, runner)
    if check.result in (PASS, None):
        return ""
    if check.result == ERROR and not check.verdicts:
        return f"does not run: {check.reason}"
    names = ", ".join(example for example, verdict in check.verdicts if verdict != PASS)
    return f"failed {names}"


def _answers(
    runner: Runner,
    binding: Binding,
    probes: list[Probe],
    seeds: Seeds,
) -> list[Run]:
    requests = [
        json.dumps(
            {
                "id": str(number),
                "call": binding.call,
                "inputs": {name: encode(t, probe.inputs[name]) for name, t in binding.inputs.items()},
            },
        )
        for number, probe in enumerate(probes)
    ]
    output = runner.run(requests, seeds)
    if output.failure is not None or len(output.lines) != len(probes):
        return [Run(ERROR, None, output.failure or "replies are missing")] * len(probes)
    return [read_reply(line, str(n), binding, runner) for n, line in enumerate(output.lines)]


def _broken_invariant(
    ledger: Ledger,
    ids: list[str],
    binding: Binding,
    probes: list[Probe],
    answers: list[Run],
) -> str:
    """The id of the first invariant of these clauses that a passing answer breaks, or ""."""
    for record in ledger.invariants:
        if record.clause not in ids:
            continue
        invariant = parse_invariant(record.text, binding)
        if any(
            answer.verdict == PASS and judge_case(invariant, probe.inputs, answer)[0] == "fail"
            for probe, answer in zip(probes, answers, strict=True)
        ):
            return record.id
    return ""


def shown_value(value: object) -> str:
    """A value as text that is equal when the value is, for grouping and showing."""
    if isinstance(value, Decimal):
        return _decimal_text(value)
    if isinstance(value, list):
        return f"[{', '.join(map(shown_value, value))}]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {shown_value(v)}" for k, v in sorted(value.items())) + "}"
    return repr(value) if isinstance(value, str) else str(value)


def _decimal_text(number: Decimal) -> str:
    """Equal decimals read the same, without rounding or writing out a huge exponent."""
    if number == 0:
        return "0"
    sign, digits, exponent = number.as_tuple()
    if not isinstance(exponent, int):
        return str(number)  # infinity or NaN
    while digits[-1] == 0:
        digits, exponent = digits[:-1], exponent + 1
    trimmed = Decimal((sign, digits, exponent))
    return f"{trimmed:f}" if abs(trimmed.adjusted()) < 40 else str(trimmed)


def _cached_sample(root: Path, sampler: Sampler, prompt: str, number: int) -> Sample:
    """Sessions cost the person money, so a sample is kept in the disposable state directory."""
    key = json.dumps([sampler.identity, TEMPLATE_VERSION, number, prompt])
    path = root / STATE_DIR / "candidates" / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        return Sample(kept["text"], tuple(kept["tool_calls"]), kept["model"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    sample = sampler.sample(prompt)
    if sample.tool_calls:
        # A session that used a tool may have read the login, so its words are not kept.
        sample = replace(sample, text="")
    path.parent.mkdir(parents=True, exist_ok=True)
    state_dir(root)
    kept = {"identity": sampler.identity, "prompt": prompt, "text": sample.text,
            "tool_calls": list(sample.tool_calls), "model": sample.model}  # fmt: skip
    replace_file(path, json.dumps(kept, indent=1))
    return sample
