"""The ledger file beside a spec: its records, and loading them.

Every scalar is read as text and converted later by the declared type, so YAML never guesses one.
Loading checks the file's shape only. Rules about what the records say belong to the checks.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

from dataclasses_json import DataClassJsonMixin
from ruamel.yaml import YAML, YAMLError

from spec_ledger.spec.values import EMPTY_SPELLINGS, Value, ValueType

FORMAT_VERSION = "1"
DECISION_SOURCE_PREFIX = "decision:"
GENERATED = "generated"  # the source of an example the tool wrote, which never counts
# A decision's outcomes: the first two confirm a behavior, the last two dismiss a question.
PICKED, IN_SPEC, EITHER, NOT_REAL = "picked", "in_spec", "either", "not_real"
CONFIRMING_OUTCOMES = (PICKED, IN_SPEC)
DISMISSING_OUTCOMES = (EITHER, NOT_REAL)
# How git starts the lines around each side of a conflict; "=======" is matched as a whole line.
CONFLICT_MARKERS = ("<<<<<<< ", "||||||| ", ">>>>>>> ")


class LedgerError(Exception):
    """The file cannot be read as a ledger. The message lists every problem found."""


@dataclass(frozen=True)
class Anchor(DataClassJsonMixin):
    """Where in the spec a clause was taken from, and the hash of what it said there."""

    file: str
    headings: tuple[str, ...]
    hash: str


@dataclass(frozen=True)
class Binding(DataClassJsonMixin):
    """The function a clause is about: its signature as declared types, and the errors it may raise.
    `confirmed` must equal the binding hash for it to run; who wrote it is not established.
    """

    call: str
    inputs: dict[str, ValueType]
    outputs: dict[str, ValueType]
    errors: tuple[str, ...]
    confirmed: str | None

    def parse_inputs(self, written: Mapping) -> dict[str, Value]:
        """Every input as its declared type. Raises KeyError for a missing one, ValueError for a bad one."""
        return {name: value_type.parse(written[name]) for name, value_type in self.inputs.items()}


@dataclass(frozen=True)
class Clause:
    """One statement of the spec, as recorded in the ledger."""

    id: str
    text: str
    anchor: Anchor
    binding: Binding | str | None  # a str names the clause that holds the binding


@dataclass(frozen=True)
class Example:
    """Inputs and what the function must give for them. `source` says who wrote it: human, generated or
    decision:<id>.
    """

    id: str
    clause: str
    given: dict[str, object]  # as written; typed by the clause's binding when checked
    expect: dict[str, object]
    source: str


@dataclass(frozen=True)
class Invariant:
    """A boolean expression that must hold on every case of the clause's function."""

    id: str
    clause: str
    text: str


@dataclass(frozen=True)
class Witness:
    """Where a dismissal was asked. A pick names its example instead and has none."""

    given: object  # as written; typed by the binding when compared


@dataclass(frozen=True)
class ShownReading:
    """One behaviour the person was shown when they decided."""

    output: object  # as written


@dataclass(frozen=True)
class Decision:
    """A recorded answer to a question."""

    id: str
    clause: str
    outcome: str
    fields: dict[str, object]  # the rest, as written
    witness: Witness | None = None
    readings: tuple[ShownReading, ...] | None = None  # None when none are listed

    @property
    def stale(self) -> bool:
        """Made against text since changed, and not ticked again (Q-166)."""
        return "stale" in self.fields


@dataclass(frozen=True)
class Ledger:
    """The four human-written record types of one spec."""

    clauses: tuple[Clause, ...]
    examples: tuple[Example, ...]
    invariants: tuple[Invariant, ...]
    decisions: tuple[Decision, ...]

    def clause_by_id(self, clause_id: str) -> Clause | None:
        return next((clause for clause in self.clauses if clause.id == clause_id), None)

    def binding_of(self, clause: Clause) -> Binding | None:
        """The clause's own binding, or the one held by the clause it names."""
        if not isinstance(clause.binding, str):
            return clause.binding
        for other in self.clauses:
            if other.id == clause.binding and isinstance(other.binding, Binding):
                return other.binding
        return None

    def required_binding_of(self, clause: Clause) -> Binding:
        """The clause's resolved binding. Raises ValueError when there is none."""
        binding = self.binding_of(clause)
        if binding is None:
            raise ValueError(f"{clause.id}: no binding")
        return binding

    def sharing(self, binding: Binding) -> list[Clause]:
        """The clauses on this bound function, in ledger order."""
        return [clause for clause in self.clauses if self.binding_of(clause) == binding]

    def accepted_examples(self, clause_ids: Collection[str]) -> list[Example]:
        """The examples that count for these clauses. A generated example never does, nor one whose pick is
        stale until ticked again (Q-176, Q-179).
        """
        stale = self.stale_sources()
        return [
            e
            for e in self.examples
            if e.clause in clause_ids and e.source != GENERATED and e.source not in stale
        ]

    def stale_examples(self, clause_ids: Collection[str]) -> list[Example]:
        """The examples of these clauses that a stale pick wrote: still in the ledger, not counting."""
        stale = self.stale_sources()
        return [e for e in self.examples if e.clause in clause_ids and e.source in stale]

    def stale_sources(self) -> set[str]:
        """The sources of examples written by a pick that has since gone stale."""
        return {f"{DECISION_SOURCE_PREFIX}{decision.id}" for decision in self.decisions if decision.stale}


def ledger_path(root: Path, spec: str) -> Path:
    return (root / spec).with_suffix(".ledger.yaml")


def conflict_marker_problem(text: str) -> str | None:
    """Where a merge conflict was left unresolved in a records file, or None. Git writes its markers at the
    start of a line, where YAML could otherwise read some of them as values."""
    for number, line in enumerate(text.splitlines(), start=1):
        if line.rstrip() == "=======" or line.startswith(CONFLICT_MARKERS):
            return (
                f"line {number}: merge conflict marker left in; "
                "resolve the conflict by hand (see the user guide)"
            )
    return None


def load_ledger(path: Path) -> Ledger:
    """Raises LedgerError for a file that cannot be read, has conflict markers or has the wrong shape."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise LedgerError(f"{path}: cannot be read: {error}") from error
    marker = conflict_marker_problem(text)
    if marker:
        raise LedgerError(f"{path}: {marker}")
    try:
        document = YAML(typ="base", pure=True).load(text)
    except YAMLError as error:
        raise LedgerError(f"{path}: not valid YAML: {error}") from error

    problems: list[str] = []
    ledger = _parse_ledger(document, problems)
    if problems:
        raise LedgerError("\n".join(f"{path}: {problem}" for problem in problems))
    return ledger


def _parse_ledger(document: object, problems: list[str]) -> Ledger:
    top = _mapping(document, "ledger", problems)
    sections = ("clauses", "examples", "invariants", "decisions")
    _reject_unknown_keys(top, ("version", *sections), "ledger", problems)
    if top.get("version") != FORMAT_VERSION:
        problems.append(f"version: expected {FORMAT_VERSION}")

    return Ledger(
        clauses=_records(top, "clauses", _parse_clause, problems),
        examples=_records(top, "examples", _parse_example, problems),
        invariants=_records(top, "invariants", _parse_invariant, problems),
        decisions=_records(top, "decisions", _parse_decision, problems),
    )


def _records[Record](
    top: dict,
    section: str,
    parse: Callable[[dict, str, list[str]], Record],
    problems: list[str],
) -> tuple[Record, ...]:
    items = top.get(section, [])
    if not isinstance(items, list):
        problems.append(f"{section}: expected a list")
        return ()
    records = []
    for index, item in enumerate(items):
        where = f"{section}[{index}]"
        records.append(parse(_mapping(item, where, problems), where, problems))
    return tuple(records)


def _parse_clause(record: dict, where: str, problems: list[str]) -> Clause:
    anchor_where = f"{where}.anchor"
    anchor = _mapping(record.get("anchor"), anchor_where, problems)
    binding = record.get("binding")
    if isinstance(binding, dict):
        binding = _parse_binding(binding, f"{where}.binding", problems)
    elif "binding" in record:
        binding = _text(record, "binding", where, problems)
    _reject_unknown_keys(record, ("id", "text", "anchor", "binding"), where, problems)
    _reject_unknown_keys(anchor, ("file", "headings", "hash"), anchor_where, problems)

    return Clause(
        id=_text(record, "id", where, problems),
        text=_text(record, "text", where, problems),
        anchor=Anchor(
            file=_text(anchor, "file", anchor_where, problems),
            headings=_texts(
                anchor.get("headings", []),
                f"{anchor_where}.headings",
                problems,
            ),
            hash=_text(anchor, "hash", anchor_where, problems),
        ),
        binding=binding,
    )


def _parse_binding(record: dict, where: str, problems: list[str]) -> Binding:
    confirmed = None
    if "confirmed" in record:
        confirmed = _text(record, "confirmed", where, problems)
    _reject_unknown_keys(
        record,
        ("call", "inputs", "outputs", "errors", "confirmed"),
        where,
        problems,
    )
    return Binding(
        call=_text(record, "call", where, problems),
        inputs=_parse_types(record.get("inputs"), f"{where}.inputs", problems),
        outputs=_parse_types(record.get("outputs"), f"{where}.outputs", problems),
        errors=_texts(record.get("errors", []), f"{where}.errors", problems),
        confirmed=confirmed,
    )


def _parse_types(
    value: object,
    where: str,
    problems: list[str],
) -> dict[str, ValueType]:
    declared = _mapping(value, where, problems)
    return {name: _parse_type(part, f"{where}.{name}", problems) for name, part in declared.items()}


def _parse_type(value: object, where: str, problems: list[str]) -> ValueType:
    record = _mapping(value, where, problems)
    known = ("type", "places", "min", "max", "values", "items", "fields", "of")
    _reject_unknown_keys(record, known, where, problems)

    places = record.get("places")
    if places is not None:
        if isinstance(places, str) and places.isascii() and places.isdigit():
            places = int(places)
        else:
            problems.append(f"{where}.places: expected a whole number")
            places = None

    return ValueType(
        name=_text(record, "type", where, problems),
        places=places,
        min=_text(record, "min", where, problems) if "min" in record else None,
        max=_text(record, "max", where, problems) if "max" in record else None,
        values=_texts(record.get("values", []), f"{where}.values", problems),
        items=_parse_type(record["items"], f"{where}.items", problems) if "items" in record else None,
        fields=_parse_types(record["fields"], f"{where}.fields", problems) if "fields" in record else {},
        of=_parse_type(record["of"], f"{where}.of", problems) if "of" in record else None,
    )


def _parse_example(record: dict, where: str, problems: list[str]) -> Example:
    _reject_unknown_keys(
        record,
        ("id", "clause", "given", "expect", "source"),
        where,
        problems,
    )
    source = _text(record, "source", where, problems)
    known_source = source in ("human", "generated") or source.startswith(
        DECISION_SOURCE_PREFIX,
    )
    if source not in EMPTY_SPELLINGS and not known_source:
        problems.append(f"{where}.source: expected human, generated or decision:<id>")
    return Example(
        id=_text(record, "id", where, problems),
        clause=_text(record, "clause", where, problems),
        given=_mapping(record.get("given"), f"{where}.given", problems),
        expect=_mapping(record.get("expect"), f"{where}.expect", problems),
        source=source,
    )


def _parse_invariant(record: dict, where: str, problems: list[str]) -> Invariant:
    _reject_unknown_keys(record, ("id", "clause", "text"), where, problems)
    return Invariant(
        id=_text(record, "id", where, problems),
        clause=_text(record, "clause", where, problems),
        text=_text(record, "text", where, problems),
    )


def _parse_decision(record: dict, where: str, problems: list[str]) -> Decision:
    named = ("id", "clause", "outcome")
    # A witness or reading of another shape matches nothing; it is not a loading problem.
    witness = record.get("witness")
    shown = record.get("readings")
    readings = None
    if isinstance(shown, list):
        readings = tuple(ShownReading(each.get("output")) for each in shown if isinstance(each, dict))
    return Decision(
        id=_text(record, "id", where, problems),
        clause=_text(record, "clause", where, problems),
        outcome=_text(record, "outcome", where, problems),
        fields={key: value for key, value in record.items() if key not in named},
        witness=Witness(witness.get("given")) if isinstance(witness, dict) else None,
        readings=readings,
    )


def _reject_unknown_keys(
    record: dict,
    known: tuple[str, ...],
    where: str,
    problems: list[str],
) -> None:
    """A misspelled key would otherwise vanish, and with it what the person meant to say."""
    for key in record:
        if key not in known:
            problems.append(f"{where}: unknown key {key}")


def _mapping(value: object, where: str, problems: list[str]) -> dict:
    if isinstance(value, dict):
        return value
    problems.append(f"{where}: expected a mapping")
    return {}


def _text(record: dict, key: str, where: str, problems: list[str]) -> str:
    if key not in record:
        problems.append(f"{where}: missing {key}")
        return ""
    value = record[key]
    if not isinstance(value, str):
        problems.append(f"{where}.{key}: expected text")
        return ""
    if value in EMPTY_SPELLINGS:
        problems.append(f"{where}.{key}: is empty")
    return value


def _texts(value: object, where: str, problems: list[str]) -> tuple[str, ...]:
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    problems.append(f"{where}: expected a list of text")
    return ()
