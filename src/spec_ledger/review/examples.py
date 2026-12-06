"""Add an example from the review page. The person types the expected output first; it is written to the ledger
exactly as typed, and only then does the code run. Nothing here reads an expected value from the code, and the
result it reports is not a status: the judge's report alone says what the clause is."""

import secrets
import tempfile
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.failures import FailuresError, failures_path, load_failures
from spec_ledger.judging.judge import FAIL, PASS
from spec_ledger.runners.runner import Runner
from spec_ledger.spec.ledger import Binding, Ledger, LedgerError, ledger_path, load_ledger
from spec_ledger.spec.ledger_writer import append, edit_ledger
from spec_ledger.spec.reader import ensure_readable
from spec_ledger.spec.records import RAISES, binding_of, clause_by_id, record_errors
from spec_ledger.spec.values import ValueType, bounds, parse_value

NOT_RUN = "not_run"
ERROR = "error"
MAX_VALUE_CHARS = 1000


class Field(NamedTuple):
    """One box on the form. `described` is the declared type and range. `value` is always empty: the form never
    offers a value, least of all what the code returned."""

    name: str
    described: str
    value: str = ""


class ExampleForm(NamedTuple):
    inputs: tuple[Field, ...]
    outputs: tuple[Field, ...]
    errors: tuple[str, ...]  # the error names an example may expect instead of outputs


@dataclass(frozen=True)
class ExampleOutcome:
    """The example that was written, and how running it went: pass, fail or error, or not_run with the reason."""

    example: str
    result: str
    reason: str = ""


def example_form(root: Path, spec: str, clause: str) -> ExampleForm:
    """The fields for an example of this clause, from its binding. Raises ValueError without a binding."""
    ledger = _ledger(root, spec)
    binding = _binding(ledger, clause)
    return ExampleForm(
        tuple(Field(name, each.described()) for name, each in binding.inputs.items()),
        tuple(Field(name, each.described()) for name, each in binding.outputs.items()),
        binding.errors,
    )


def add_example(
    root: Path,
    spec: str,
    clause: str,
    given: Mapping[str, str],
    expect: Mapping[str, str],
    runner: Runner | None = None,
) -> ExampleOutcome:
    """Write the example as typed, then run the clause's checks and say how this example went. Raises
    ValueError, writing and running nothing, when the values do not fit the binding."""
    ledger = _ledger(root, spec)
    binding = _binding(ledger, clause)
    _check_given(binding, given)
    _check_expect(binding, expect)
    path = ledger_path(root, spec)
    read = path.read_text(encoding="utf-8")
    example_id = _new_id(root, spec, ledger)
    record = {
        "id": example_id,
        "clause": clause,
        "given": {name: given[name] for name in binding.inputs},
        "expect": dict(expect) if RAISES in expect else {name: expect[name] for name in binding.outputs},
        "source": "human",
    }

    def write(document: dict) -> None:
        append(document, "examples", record)

    _refuse_new_record_errors(path, read, write)
    edit_ledger(path, write, read)
    return _run(root, spec, clause, example_id, runner)


def _ledger(root: Path, spec: str) -> Ledger:
    ensure_readable(root, spec)
    path = ledger_path(root, spec)
    if not path.exists():
        raise ValueError("this spec has no ledger yet")
    return load_ledger(path)


def _binding(ledger: Ledger, clause: str) -> Binding:
    found = clause_by_id(ledger, clause)
    if found is None:
        raise ValueError(f"no clause {clause}")
    binding = binding_of(ledger, found)
    if binding is None:
        raise ValueError(f"{clause} has no binding; bind it first")
    return binding


def _check_size(values: Mapping[str, str]) -> None:
    for name, text in values.items():
        if len(text) > MAX_VALUE_CHARS:
            raise ValueError(f"{name}: longer than {MAX_VALUE_CHARS} characters")


def _check_given(binding: Binding, given: Mapping[str, str]) -> None:
    _check_size(given)
    if given.keys() != binding.inputs.keys():
        raise ValueError(f"give exactly these inputs: {', '.join(binding.inputs)}")
    for name, value_type in binding.inputs.items():
        _check_in_domain(f"input {name}", value_type, given[name])


def _check_in_domain(where: str, value_type: ValueType, text: str) -> None:
    try:
        value = parse_value(value_type, text)
        low, high = bounds(value_type)
        outside = (low is not None and value < low) or (high is not None and value > high)  # type: ignore[operator]
    except (ValueError, TypeError) as error:
        raise ValueError(f"{where}: {error}") from error
    if outside:
        raise ValueError(f"{where}: {text} is outside {value_type.described()}")


def _check_expect(binding: Binding, expect: Mapping[str, str]) -> None:
    _check_size(expect)
    blank = [name for name, text in expect.items() if not text.strip()]
    if blank:
        raise ValueError(f"type the expected value of {', '.join(blank)} before running")
    if RAISES in expect:
        if len(expect) > 1:
            raise ValueError(f"expect either {RAISES} or outputs, not both")
        if expect[RAISES] not in binding.errors:
            raise ValueError(f"the binding does not list the error {expect[RAISES]}")
        return
    missing = [name for name in binding.outputs if name not in expect]
    if missing:  # the page does not send an empty box, so a blank one arrives as a missing name
        raise ValueError(f"type the expected value of {', '.join(missing)} before running")
    if expect.keys() != binding.outputs.keys():
        raise ValueError(f"expect exactly these outputs: {', '.join(binding.outputs)}")
    for name, value_type in binding.outputs.items():
        try:
            parse_value(value_type, expect[name])
        except ValueError as error:
            raise ValueError(f"expected {name}: {error}") from error


def _new_id(root: Path, spec: str, ledger: Ledger) -> str:
    """Never an id a record has, or a recorded failure has named."""
    used = {record.id for record in (*ledger.clauses, *ledger.examples, *ledger.invariants, *ledger.decisions)}
    try:
        for entry in load_failures(failures_path(root, spec)):
            used |= {entry.clause, *entry.failed, *entry.deleted}
    except FailuresError:
        pass
    number = 1
    while f"e{number}" in used:
        number += 1
    return f"e{number}"


def _refuse_new_record_errors(path: Path, read: str, write) -> None:
    """Load what the write would produce, so an example that contradicts another never reaches the ledger."""
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / path.name
        copy.write_text(read, encoding="utf-8")
        before = set(record_errors(load_ledger(copy)))
        try:
            edit_ledger(copy, write)
            new = [error for error in record_errors(load_ledger(copy)) if error not in before]
        except LedgerError as error:
            raise ValueError(str(error)) from error
    if new:
        raise ValueError("; ".join(new))


def _run(root: Path, spec: str, clause: str, example_id: str, runner: Runner | None) -> ExampleOutcome:
    """Run the project's checks as `check` does, which stores the evidence the report reads."""
    try:
        checks = check_project(root, runner=runner)
    except Exception as error:  # noqa: BLE001  the example is already written: whatever went wrong, say it is saved
        return ExampleOutcome(example_id, NOT_RUN, f"the example is saved, but the check did not finish: {error}")
    mine = next((each for each in checks if each.clause == clause and each.spec in ("", spec)), None)
    if mine is None or mine.result is None:
        return ExampleOutcome(example_id, NOT_RUN, mine.reason if mine else "the clause was not checked")
    verdict = next((each.verdict for each in mine.verdicts if each.example == example_id), None)
    if verdict in (PASS, FAIL):
        return ExampleOutcome(example_id, verdict)
    return ExampleOutcome(example_id, ERROR, mine.reason)


class SubmitOnce:
    """One-use form tokens, so a reload or a double click of the example form writes one example. In memory and
    bounded: the oldest unused tokens are forgotten, and a restarted page issues fresh ones."""

    LIMIT = 10_000  # a few hundred page views of a project with dozens of bound clauses

    def __init__(self) -> None:
        self._unused: dict[str, None] = {}
        self._lock = threading.Lock()

    def issue(self) -> str:
        token = secrets.token_urlsafe(16)
        with self._lock:
            self._unused[token] = None
            while len(self._unused) > self.LIMIT:
                del self._unused[next(iter(self._unused))]
        return token

    def give_back(self, token: str) -> None:
        """Make a token usable again, for a submit that was refused and wrote nothing."""
        with self._lock:
            self._unused[token] = None

    def use(self, token: str) -> bool:
        """True the first time a token issued here is presented, false for any other."""
        with self._lock:
            return self._unused.pop(token, 0) is None
