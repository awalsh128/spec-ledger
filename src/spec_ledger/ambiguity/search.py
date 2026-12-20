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
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

from spec_ledger.judging.judge import ERROR, PASS, Run, check_clause, checkable_binding, read_reply
from spec_ledger.judging.compare import encode
from spec_ledger.config import Config, Limits, load_config
from spec_ledger.runners.docker_runner import DockerRunner
from spec_ledger.judging.generator import to_written
from spec_ledger.ambiguity.grouping import Split, merge, shrink
from spec_ledger.spec.invariants import ParsedInvariant, parse_invariant
from spec_ledger.spec.ledger import Binding, Ledger, load_ledger, ledger_path
from spec_ledger.ambiguity.probes import Probe, make_probes
from spec_ledger.judging.properties import judge_case
from spec_ledger.ambiguity.questions import RAISES, SEARCHED, Question, is_settled, store_search
from spec_ledger.spec.records import accepted_examples, binding_of, record_errors, sharing
from spec_ledger.runners.runner import CannotStart, Runner, Seeds
from spec_ledger.ambiguity.sampler import (
    TEMPLATE_VERSION,
    Sample,
    Sampler,
    build_prompt,
    candidate_name,
    extract_code,
)
from spec_ledger.kits import parse_call
from spec_ledger.store import STATE_DIR, replace_file, state_dir
from spec_ledger.spec.values import parse_value

CANDIDATES = 8
COMPLETED, NOT_COMPLETED = "completed", "not completed"
RUN_SEEDS = (Seeds(random=1, hash=1), Seeds(random=2, hash=2))


@dataclass(frozen=True)
class CandidateReading:
    """One behaviour among the candidates on an input."""

    shown: str
    count: int  # candidates behaving this way
    output: dict


@dataclass(frozen=True)
class Disagreement:
    """An input on which usable candidates behave differently."""

    inputs: dict[str, object]  # as a ledger writes them
    readings: tuple[CandidateReading, ...]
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


class _Found(NamedTuple):
    result: "SearchResult"
    questions: list[Question]


@dataclass(frozen=True)
class SearchResult:
    """What one search of one bound function found. `state` is COMPLETED only if at least one probe was
    answered by two candidates."""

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
    with `problem` for each ledger with record errors."""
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


def search_project(root: Path, sampler: Sampler, count: int = CANDIDATES) -> list[SearchResult]:
    """Search each searchable function with `count` sampled candidates, storing the open questions. Raises
    CannotStart when no session or container can be run."""
    limits = load_config(root).limits
    results = []
    for function in searchable(root):
        if function.problem:
            results.append(SearchResult(function.spec, "-", NOT_COMPLETED, reason=function.problem))
            continue
        try:
            results.append(_search_function(root, function, sampler, count, limits))
        except (ArithmeticError, ValueError) as error:
            reason = f"no probes can be made: {error}"
            results.append(SearchResult(function.spec, function.clause, NOT_COMPLETED, reason=reason))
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
    root: Path, function: Function, sampler: Sampler, count: int, limits: Limits
) -> SearchResult:
    ledger, clause_id = function.ledger, function.clause
    binding = binding_of(ledger, next(c for c in ledger.clauses if c.id == clause_id))
    ids = [c.id for c in sharing(ledger, binding)]
    probes = make_probes(ledger, clause_id, seed=0)

    discarded: list[Discard] = []
    outcomes: list[list[Run]] = []
    sources: list[str] = []
    sessions_failed: list[CannotStart] = []
    for number in range(count):
        try:
            sample = _cached_sample(root, sampler, build_prompt(ledger, clause_id, number), number)
        except CannotStart as error:
            sessions_failed.append(error)
            discarded.append(Discard(f"no session: {error}", number))
            continue
        answers, problem = _try_candidate(sample, binding, ledger, ids, probes, limits)
        if problem:
            discarded.append(Discard(problem, number))
            continue
        outcomes.append(answers)
        sources.append(extract_code(sample.text))
    # Nothing could be sampled at all: that is a setup problem, not a result.
    if len(sessions_failed) == count:
        raise sessions_failed[0]

    result = SearchResult(
        function.spec, clause_id, NOT_COMPLETED, len(outcomes), len(probes), tuple(discarded)
    )
    questions: list[Question] = []
    if len(outcomes) >= 2:
        splits = [
            _split(probe.inputs, [answers[n] for answers in outcomes], binding)
            for n, probe in enumerate(probes)
        ]
        result, questions = _found(result, ledger, binding, splits, sources, limits)
    state = SEARCHED if result.state == COMPLETED else NOT_COMPLETED
    summary = (
        f"{sampler.identity}, {len(outcomes)} candidates, {len(probes)} probes, "
        f"{len(discarded)} discarded, {result.suppressed} settled or suppressed"
    )
    store_search(root, function.spec, clause_id, ledger, questions, state, summary)
    return result


def _found(
    result: SearchResult, ledger: Ledger, binding: Binding, splits: list[Split], sources: list[str], limits
) -> _Found:
    """The result, and the questions to keep: open ones shrunk, merged and ranked, then settled ones."""
    compared = sum(sum(s is not None for s in split.shown) >= 2 for split in splits)
    failures = tuple(
        ProbeFailure(split.inputs, split.shown.count(None)) for split in splits if None in split.shown
    )
    live, settled = [], []
    # Suppression applies to each disagreement, before any are merged.
    for split in splits:
        if not split.disagrees:
            continue
        question = _question(binding, split)
        done = is_settled(ledger, binding, question.inputs, question.readings)
        (settled if done else live).append(split)

    ids = {c.id for c in sharing(ledger, binding)}
    examples = [
        {name: parse_value(t, e.given[name]) for name, t in binding.inputs.items()}
        for e in accepted_examples(ledger, ids)
        if set(e.given) == set(binding.inputs)
    ]

    def split_all(inputs: list[dict]) -> list[Split]:
        probes = [Probe(each, "shrink") for each in inputs]
        answers = [_run_source(source, binding, probes, limits) for source in sources]
        return [_split(each, [a[n] for a in answers], binding) for n, each in enumerate(inputs)]

    disagreements, questions = [], []
    for merged in merge(live):
        small = shrink(merged.witness, binding, examples, split_all)
        question = _question(binding, small)
        # A smaller input the records already settle would hide the question, so keep the original.
        if is_settled(ledger, binding, question.inputs, question.readings):
            small, question = merged.witness, _question(binding, merged.witness)
        readings = tuple(CandidateReading(shown, count, output) for shown, output, count in small.readings())
        disagreements.append(Disagreement(question.inputs, readings, merged.probes))
        questions.append(question)
    # Every settled input is kept, so that removing the record behind one reopens it.
    questions += [_question(binding, split) for split in settled]
    result = replace(
        result,
        state=COMPLETED if compared else NOT_COMPLETED,
        disagreements=tuple(disagreements),
        suppressed=len(settled),
        failures=failures,
        compared=compared,
    )
    return _Found(result, questions)


def _split(inputs: dict, answers: list[Run], binding: Binding) -> Split:
    return Split(inputs, tuple(map(_shown, answers)), tuple(_output(a, binding) for a in answers))


def _question(binding: Binding, split: Split) -> Question:
    readings = split.readings()
    return Question(
        to_written(split.inputs),
        [output for _, output, _ in readings],
        counts=[count for _, _, count in readings],
    )


def _output(answer: Run, binding: Binding) -> dict | None:
    if answer.outcome is None:
        return None
    kind, got = answer.outcome
    if kind == "raised":
        return {RAISES: got}
    if kind == "invalid":
        return {"invalid": str(got)}
    return to_written(got)


def _try_candidate(
    sample: Sample, binding: Binding, ledger: Ledger, ids: list[str], probes: list[Probe], limits: Limits
) -> tuple[list[Run], str]:
    if sample.tool_calls:
        return [], "its session used a tool"
    source = extract_code(sample.text)
    if source is None:
        return [], "no single code block"
    problem = source_problem(source, binding)
    if problem:
        return [], problem
    try:
        return _run_candidate(source, binding, ledger, ids, probes, limits)
    except CannotStart as error:
        # The container itself works if Docker does; this is the candidate's function missing.
        if "function not found" not in str(error):
            raise
        return [], f"does not run: {error}"


def _run_candidate(
    source: str, binding: Binding, ledger: Ledger, ids: list[str], probes: list[Probe], limits: Limits
) -> tuple[list[Run], str]:
    """The candidate's outcome on each probe, or why it is set aside."""
    with _runner_of(source, binding, limits) as runner:
        # Checked one clause at a time, stopping at the first that fails.
        problems = (_breaks_examples(ledger, clause_id, runner) for clause_id in ids)
        problem = next(filter(None, problems), "")
        if problem:
            return [], problem
        first = _answers(runner, binding, probes, RUN_SEEDS[0])
        # Reversed, so that a result depending on earlier calls shows.
        second = _answers(runner, binding, probes[::-1], RUN_SEEDS[1])[::-1]
    if all(answer.verdict == ERROR for answer in first):
        return [], f"does not run: {first[0].reason}" if first else "no probes"
    if [a.outcome for a in first] != [a.outcome for a in second]:
        return [], "gave different results on repeated runs"
    broken = _broken_invariant(ledger, ids, binding, probes, first)
    return ([], f"failed {broken}") if broken else (first, "")


def _run_source(source: str, binding: Binding, probes: list[Probe], limits: Limits) -> list[Run]:
    with _runner_of(source, binding, limits) as runner:
        return _answers(runner, binding, probes, RUN_SEEDS[0])


def _callable_source(source: str, binding: Binding) -> str:
    """The candidate's module, holding what the binding calls. A candidate writes a method as a plain function,
    so for a method a class of the right name is added that holds it."""
    call = parse_call(binding.call)
    if not call.owner:
        return source
    return f"{source}\n\nclass {call.owner}:\n    {call.function} = staticmethod({call.function})\n"


@contextmanager
def _runner_of(source: str, binding: Binding, limits: Limits) -> Iterator[Runner]:
    """A candidate runs like repository code: in a container with no network, holding only itself."""
    with tempfile.TemporaryDirectory(prefix="spec-ledger-candidate-") as directory:
        module = parse_call(binding.call).module
        path = Path(directory, "src", *module.split("."))
        path.parent.mkdir(parents=True)
        path.with_suffix(".py").write_text(_callable_source(source, binding), encoding="utf-8")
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


def _answers(runner: Runner, binding: Binding, probes: list[Probe], seeds: Seeds) -> list[Run]:
    requests = [
        json.dumps({
            "id": str(number),
            "call": binding.call,
            "inputs": {name: encode(t, probe.inputs[name]) for name, t in binding.inputs.items()},
        })
        for number, probe in enumerate(probes)
    ]
    output = runner.run(requests, seeds)
    if output.failure is not None or len(output.lines) != len(probes):
        return [Run(ERROR, None, output.failure or "replies are missing")] * len(probes)
    return [read_reply(line, str(n), binding, runner) for n, line in enumerate(output.lines)]


def _broken_invariant(
    ledger: Ledger, ids: list[str], binding: Binding, probes: list[Probe], answers: list[Run]
) -> str:
    for record in ledger.invariants:
        if record.clause in ids and _breaks(parse_invariant(record.text, binding), probes, answers):
            return record.id
    return ""


def _breaks(invariant: ParsedInvariant, probes: list[Probe], answers: list[Run]) -> bool:
    return any(
        answer.verdict == PASS and judge_case(invariant, probe.inputs, answer)[0] == "fail"
        for probe, answer in zip(probes, answers)
    )


def _shown(answer: Run) -> str | None:
    """A candidate's behaviour on one input, as text that is equal when the behaviour is."""
    if answer.outcome is None:
        return None
    kind, got = answer.outcome
    if kind == "raised":
        return f"raises {got}"
    if kind == "invalid":
        return f"returns an invalid value: {got}"
    return ", ".join(f"{name}={shown_value(value)}" for name, value in sorted(got.items()))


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
