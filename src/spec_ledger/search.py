"""Search for disagreement: sample candidates, discard the unusable, and group the rest by outcome.

Candidates only propose. Nothing here marks a clause verified.
"""

import ast
import hashlib
import json
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from spec_ledger.checks import ERROR, PASS, Run, check_clause, checkable_binding, read_reply
from spec_ledger.compare import encode
from spec_ledger.config import Config, Limits, load_config
from spec_ledger.docker_runner import DockerRunner
from spec_ledger.evidence import STATE_DIR
from spec_ledger.invariants import parse_invariant
from spec_ledger.ledger import Binding, Ledger, load_ledger
from spec_ledger.probes import Probe, make_probes
from spec_ledger.properties import judge_case
from spec_ledger.records import binding_of, record_errors
from spec_ledger.runner import CannotStart, Runner, Seeds
from spec_ledger.sampler import TEMPLATE_VERSION, Sample, Sampler, build_prompt, extract_code
from spec_ledger.store import replace_file

CANDIDATES = 8
COMPLETED, NOT_COMPLETED = "completed", "not completed"
RUN_SEEDS = (Seeds(random=1, hash=1), Seeds(random=2, hash=2))


@dataclass(frozen=True)
class Reading:
    shown: str
    count: int  # candidates behaving this way


@dataclass(frozen=True)
class Disagreement:
    inputs: dict[str, object]
    readings: tuple[Reading, ...]
    source: str


@dataclass(frozen=True)
class SearchResult:
    spec: str
    clause: str  # the clause that holds the binding
    state: str
    usable: int = 0
    probes: int = 0
    discarded: tuple[tuple[str, int], ...] = ()  # (reason, candidate number)
    disagreements: tuple[Disagreement, ...] = ()
    reason: str = ""


def searchable(root: Path) -> list[tuple[str, Ledger, str]]:
    """(spec, ledger, clause) for each bound function: the clause that holds a confirmed binding."""
    found = []
    for spec in load_config(root).specs:
        path = (root / spec).with_suffix(".ledger.yaml")
        if not path.exists():
            continue
        ledger = load_ledger(path)
        if record_errors(ledger):
            continue
        for clause in ledger.clauses:
            if isinstance(clause.binding, Binding) and checkable_binding(ledger, clause.id)[0]:
                found.append((spec, ledger, clause.id))
    return found


def search_project(root: Path, sampler: Sampler, count: int = CANDIDATES) -> list[SearchResult]:
    limits = load_config(root).limits
    return [
        _search_function(root, spec, ledger, clause, sampler, count, limits)
        for spec, ledger, clause in searchable(root)
    ]


def source_problem(source: str, binding: Binding) -> str | None:
    """Why this candidate cannot be used, judging from its text alone."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return "does not parse"
    module, _, function = binding.call.partition(":")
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
    root: Path, spec: str, ledger: Ledger, clause_id: str, sampler: Sampler, count: int, limits: Limits
) -> SearchResult:
    binding = binding_of(ledger, next(c for c in ledger.clauses if c.id == clause_id))
    ids = [c.id for c in ledger.clauses if binding_of(ledger, c) == binding]
    probes = make_probes(ledger, clause_id, seed=0)

    discarded: list[tuple[str, int]] = []
    outcomes: list[list[Run]] = []
    for number in range(count):
        sample = _cached_sample(root, sampler, build_prompt(ledger, clause_id, number), number)
        if sample.tool_calls:
            discarded.append(("its session used a tool", number))
            continue
        source = extract_code(sample.text)
        problem = "no single code block" if source is None else source_problem(source, binding)
        if problem:
            discarded.append((problem, number))
            continue
        answers, problem = _run_candidate(source, binding, ledger, ids, probes, limits)
        if problem:
            discarded.append((problem, number))
            continue
        outcomes.append(answers)

    result = SearchResult(spec, clause_id, NOT_COMPLETED, len(outcomes), len(probes), tuple(discarded))
    if len(outcomes) < 2:
        return result
    found = []
    for position, probe in enumerate(probes):
        readings = Counter(_shown(candidate[position]) for candidate in outcomes)
        # Crashes and timeouts are counted but form no group.
        groups = {shown: n for shown, n in readings.items() if shown is not None}
        if len(groups) > 1:
            ordered = tuple(Reading(shown, n) for shown, n in sorted(groups.items(), key=lambda g: -g[1]))
            found.append(Disagreement(probe.inputs, ordered, probe.source))
    return SearchResult(
        spec, clause_id, COMPLETED, len(outcomes), len(probes), tuple(discarded), tuple(found)
    )


def _run_candidate(
    source: str, binding: Binding, ledger: Ledger, ids: list[str], probes: list[Probe], limits: Limits
) -> tuple[list[Run], str]:
    """The candidate's outcome on each probe, or why it is set aside. It runs like repository code:
    in a container with no network, holding nothing but itself."""
    with tempfile.TemporaryDirectory(prefix="spec-ledger-candidate-") as directory:
        module = binding.call.partition(":")[0]
        path = Path(directory, "src", *module.split("."))
        path.parent.mkdir(parents=True)
        path.with_suffix(".py").write_text(source, encoding="utf-8")
        config = Config(specs=(), source_roots=("src",), limits=limits)
        with DockerRunner(Path(directory), config) as runner:
            for clause_id in ids:
                check = check_clause(ledger, clause_id, runner)
                if check.result not in (PASS, None):
                    names = ", ".join(i for i, verdict in check.verdicts if verdict != PASS)
                    return [], f"failed {names}"
            first, second = (_answers(runner, binding, probes, seeds) for seeds in RUN_SEEDS)
        if all(answer.verdict == ERROR for answer in first):
            return [], f"does not run: {first[0].reason}" if first else "no probes"
        if [a.outcome for a in first] != [a.outcome for a in second]:
            return [], "gave different results on repeated runs"
        broken = _broken_invariant(ledger, ids, binding, probes, first)
        return ([], f"failed {broken}") if broken else (first, "")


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
        if record.clause not in ids:
            continue
        invariant = parse_invariant(record.text, binding)
        for probe, answer in zip(probes, answers):
            if answer.verdict == PASS and judge_case(invariant, probe.inputs, answer)[0] == "fail":
                return record.id
    return ""


def _shown(answer: Run) -> str | None:
    """A candidate's behaviour on one input, as text that is equal when the behaviour is."""
    if answer.outcome is None:
        return None
    kind, got = answer.outcome
    if kind == "raised":
        return f"raises {got}"
    if kind == "invalid":
        return f"returns an invalid value: {got}"
    return ", ".join(f"{name}={_text(value)}" for name, value in sorted(got.items()))


def _text(value: object) -> str:
    # Equal decimals must read the same, whatever their trailing zeros.
    normalized: Callable | None = getattr(value, "normalize", None)
    if normalized:
        return f"{normalized():f}"
    if isinstance(value, list):
        return f"[{', '.join(map(_text, value))}]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_text(v)}" for k, v in sorted(value.items())) + "}"
    return repr(value) if isinstance(value, str) else str(value)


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
    path.parent.mkdir(parents=True, exist_ok=True)
    (root / STATE_DIR / ".gitignore").write_text("*\n", encoding="utf-8")
    kept = {"identity": sampler.identity, "prompt": prompt, "text": sample.text,
            "tool_calls": list(sample.tool_calls), "model": sample.model}  # fmt: skip
    replace_file(path, json.dumps(kept, indent=1))
    return sample
