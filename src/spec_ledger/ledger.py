"""The ledger file beside a spec: its records, and loading them.

Every scalar is read as text and converted later by the declared type, so YAML never guesses one.
Loading checks the file's shape only. Rules about what the records say belong to the checks.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML, YAMLError

from spec_ledger.values import ValueType

FORMAT_VERSION = "1"


class LedgerError(Exception):
    """The file cannot be read as a ledger. The message lists every problem found."""


@dataclass(frozen=True)
class Anchor:
    file: str
    headings: tuple[str, ...]
    hash: str


@dataclass(frozen=True)
class Binding:
    call: str
    inputs: dict[str, ValueType]
    outputs: dict[str, ValueType]
    errors: tuple[str, ...]
    confirmed: str | None


@dataclass(frozen=True)
class Clause:
    id: str
    text: str
    anchor: Anchor
    binding: Binding | str | None  # a str names the clause that holds the binding


@dataclass(frozen=True)
class Example:
    id: str
    clause: str
    given: dict[str, object]  # as written; typed by the clause's binding when checked
    expect: dict[str, object]
    source: str


@dataclass(frozen=True)
class Invariant:
    id: str
    clause: str
    text: str


@dataclass(frozen=True)
class Decision:
    id: str
    clause: str
    outcome: str
    fields: dict[str, object]  # the rest, as written; typed when answers are written (M7)


@dataclass(frozen=True)
class Ledger:
    clauses: tuple[Clause, ...]
    examples: tuple[Example, ...]
    invariants: tuple[Invariant, ...]
    decisions: tuple[Decision, ...]


def load_ledger(path: Path) -> Ledger:
    try:
        document = YAML(typ="base", pure=True).load(path.read_text(encoding="utf-8"))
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
    for key in top.keys() - {"version", *sections}:
        problems.append(f"unknown key {key}")
    if top.get("version") != FORMAT_VERSION:
        problems.append(f"version: expected {FORMAT_VERSION}")

    return Ledger(
        clauses=_records(top, "clauses", _parse_clause, problems),
        examples=_records(top, "examples", _parse_example, problems),
        invariants=_records(top, "invariants", _parse_invariant, problems),
        decisions=_records(top, "decisions", _parse_decision, problems),
    )


def _records[Record](
    top: dict, section: str, parse: Callable[[dict, str, list[str]], Record], problems: list[str]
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
    elif binding is not None and not isinstance(binding, str):
        problems.append(f"{where}.binding: expected a mapping or a clause id")

    return Clause(
        id=_text(record, "id", where, problems),
        text=_text(record, "text", where, problems),
        anchor=Anchor(
            file=_text(anchor, "file", anchor_where, problems),
            headings=_texts(anchor.get("headings", []), f"{anchor_where}.headings", problems),
            hash=_text(anchor, "hash", anchor_where, problems),
        ),
        binding=binding,
    )


def _parse_binding(record: dict, where: str, problems: list[str]) -> Binding:
    confirmed = None
    if "confirmed" in record:
        confirmed = _text(record, "confirmed", where, problems)
    return Binding(
        call=_text(record, "call", where, problems),
        inputs=_parse_types(record.get("inputs"), f"{where}.inputs", problems),
        outputs=_parse_types(record.get("outputs"), f"{where}.outputs", problems),
        errors=_texts(record.get("errors", []), f"{where}.errors", problems),
        confirmed=confirmed,
    )


def _parse_types(value: object, where: str, problems: list[str]) -> dict[str, ValueType]:
    types = {}
    for name, declared in _mapping(value, where, problems).items():
        type_where = f"{where}.{name}"
        record = _mapping(declared, type_where, problems)
        places = record.get("places")
        if places is not None:
            if isinstance(places, str) and places.isdigit():
                places = int(places)
            else:
                problems.append(f"{type_where}.places: expected a whole number")
                places = None
        types[name] = ValueType(
            name=_text(record, "type", type_where, problems),
            places=places,
            min=record.get("min"),
            max=record.get("max"),
            values=_texts(record.get("values", []), f"{type_where}.values", problems),
        )
    return types


def _parse_example(record: dict, where: str, problems: list[str]) -> Example:
    return Example(
        id=_text(record, "id", where, problems),
        clause=_text(record, "clause", where, problems),
        given=_mapping(record.get("given"), f"{where}.given", problems),
        expect=_mapping(record.get("expect"), f"{where}.expect", problems),
        source=_text(record, "source", where, problems),
    )


def _parse_invariant(record: dict, where: str, problems: list[str]) -> Invariant:
    return Invariant(
        id=_text(record, "id", where, problems),
        clause=_text(record, "clause", where, problems),
        text=_text(record, "text", where, problems),
    )


def _parse_decision(record: dict, where: str, problems: list[str]) -> Decision:
    named = ("id", "clause", "outcome")
    return Decision(
        id=_text(record, "id", where, problems),
        clause=_text(record, "clause", where, problems),
        outcome=_text(record, "outcome", where, problems),
        fields={key: value for key, value in record.items() if key not in named},
    )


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
    return value


def _texts(value: object, where: str, problems: list[str]) -> tuple[str, ...]:
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    problems.append(f"{where}: expected a list of text")
    return ()
