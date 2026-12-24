"""From the candidates' behaviour on each input to a few ranked, shrunk disagreements. No model."""

import datetime
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any, NamedTuple, cast

from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import ValueType

SHRINK_ROUNDS = 20


class ReadingGroup(NamedTuple):
    """One behaviour on an input and how many candidates showed it."""

    shown: str
    output: dict
    candidates: int


@dataclass(frozen=True)
class Split:
    """The candidates' behaviour on one input."""

    inputs: dict[str, object]
    shown: tuple[str | None, ...]  # by candidate; None for a crash or timeout
    outputs: tuple[dict | None, ...]  # by candidate, as a ledger writes them

    @property
    def groups(self) -> frozenset[frozenset[int]]:
        """Which candidates answer alike."""
        alike: dict[str | None, set[int]] = {}
        for candidate, shown in enumerate(self.shown):
            alike.setdefault(shown, set()).add(candidate)
        return frozenset(frozenset(members) for members in alike.values())

    def same_dispute(self, other: "Split") -> bool:
        """The same candidates alike, the same ones failing, and the same fields in question."""
        failed = [n for n, shown in enumerate(self.shown) if shown is None]
        return (
            self.groups == other.groups
            and failed == [n for n, shown in enumerate(other.shown) if shown is None]
            and self.differing_fields == other.differing_fields
        )

    @property
    def disagrees(self) -> bool:
        """Whether two candidates gave different outcomes. A failure to answer is not a behaviour."""
        return len({s for s in self.shown if s is not None}) > 1

    @property
    def differing_fields(self) -> frozenset[str]:
        """The output fields on which the answering candidates differ."""
        return differing_fields(self.outputs)

    def readings(self) -> list[ReadingGroup]:
        """(shown, output, candidates), the most supported first."""
        counts = Counter(s for s in self.shown if s is not None)
        outputs: dict[str, dict] = {}
        for shown, output in zip(self.shown, self.outputs, strict=False):
            if shown is not None and output is not None:
                outputs[shown] = output
        return [
            ReadingGroup(s, outputs[s], n) for s, n in sorted(counts.items(), key=lambda c: (-c[1], c[0]))
        ]

    @property
    def length(self) -> tuple[int, str]:
        """How long the inputs read, then the text itself, so the shorter of two sorts first."""
        text = repr(sorted(self.inputs.items()))
        return len(text), text

    def shrink(
        self,
        binding: Binding,
        examples: list[dict],
        split_all: Callable[[list[dict]], list["Split"]],
        rounds: int = SHRINK_ROUNDS,
    ) -> "Split":
        """A simpler input on which the candidates divide the same way. A local minimum, not a proof."""
        best = self
        for _ in range(rounds):
            before = best
            for name, value_type in binding.inputs.items():
                used = [e[name] for e in examples]
                best = _simplified(best, self, name, value_type, used, split_all)
            if best is before:
                break
        return best


@dataclass(frozen=True)
class Merged:
    """Probes that divide the candidates the same way, shown as one of them."""

    witness: Split
    probes: int  # how many probes split this way


def merge(splits: list[Split]) -> list[Merged]:
    """One entry for each way of grouping the candidates and set of differing fields, ranked by the
    share of probes that split that way, then by how evenly the candidates divide.
    """
    alike: dict[tuple, list[Split]] = {}
    for split in splits:
        if split.disagrees:
            alike.setdefault((split.groups, split.differing_fields), []).append(split)
    merged = [Merged(min(each, key=lambda split: split.length), len(each)) for each in alike.values()]
    return sorted(
        merged,
        key=lambda m: (
            -m.probes,
            max(n for _, _, n in m.witness.readings()),
            m.witness.length,
        ),
    )


def _simplified(
    best: Split,
    witness: Split,
    name: str,
    value_type: ValueType,
    used: list,
    split_all: Callable[[list[dict]], list[Split]],
) -> Split:
    """`best` with this input made simpler if the dispute stays the same, else `best`."""
    simpler = simpler_values(value_type, best.inputs[name], used)
    if not simpler:
        return best
    tried = split_all([{**best.inputs, name: value} for value in simpler])
    return next((split for split in tried if split.same_dispute(witness)), best)


def simpler_values(value_type: ValueType, value: object, used: list, halve_ints: bool = False) -> list:
    """Values in the domain strictly simpler than this one, so that shrinking always ends. With `halve_ints` a
    whole number only gets 0 and its half, which ends near the limit it breaks and not at a round number."""
    if value_type.name == "optional":
        if value_type.of is None:
            return []
        return [] if value is None else [None, *simpler_values(value_type.of, value, used, halve_ints)]
    match value_type.name:
        case "int" | "decimal" | "float":
            kind = {"int": int, "decimal": Decimal, "float": float}[value_type.name]
            if not isinstance(value, int | float | Decimal):
                return []
            half = int(Fraction(value) / 2)  # exact, and an int may be too large for a float
            if halve_ints and value_type.name == "int":
                bounds = value_type.bounds()
                return [n for n in (0, half) if abs(n) < abs(value) and _inside_bounds(n, *bounds)]
            near = [
                0,
                1,
                10,
                100,
                1000,
                half,
                int(value),
                value - 1 if value > 0 else value + 1,
            ]
            choices = [*used, *(kind(n) for n in near)]
        case "bool":
            choices = [False]
        case "str":
            if not isinstance(value, str):
                return []
            choices = [*used, "", "a", value[: len(value) // 2], value[:-1]]
        case "list":
            if not isinstance(value, list):
                return []
            choices = [[], value[: len(value) // 2], value[1:], value[:-1]]
        case "enum":
            choices = list(value_type.values)
        case "date":
            if not isinstance(value, datetime.date):
                return []
            choices = [
                *used,
                datetime.date(2000, 1, 1),
                datetime.date(value.year, 1, 1),
            ]
        case _:
            return []
    rank = _simplicity(value_type, used)
    low, high = value_type.bounds()
    found = []
    for choice in sorted((c for c in choices if c is not None), key=rank):
        inside = _inside_bounds(choice, low, high)
        if inside and rank(choice) < rank(value) and choice not in found:
            found.append(choice)
    return found


def differing_fields(outputs: Sequence[dict | None]) -> frozenset[str]:
    """The fields on which the outputs differ. None stands for a missing output, which is left out."""
    known = [output for output in outputs if output is not None]
    names = {name for output in known for name in output}
    return frozenset(name for name in names if any(o.get(name) != known[0].get(name) for o in known))


def _inside_bounds(choice: object, low: object, high: object) -> bool:
    try:
        comparable = cast(Any, choice)
        return (low is None or comparable >= low) and (high is None or comparable <= high)
    except TypeError:
        return False


def _simplicity(value_type: ValueType, used: list) -> Callable:
    def rank(value: object) -> tuple:
        unused = value not in used
        match value_type.name:
            case "int" | "decimal" | "float":
                if not isinstance(value, int | float | Decimal):
                    return unused, 0, 0, False
                return unused, len(f"{value}".strip("-0.")), abs(value), value < 0
            case "str" | "list":
                if not isinstance(value, str | list):
                    return unused, 0, repr(value)
                return unused, len(value), repr(value)
            case "enum":
                if isinstance(value, str):
                    return 0, value_type.values.index(value)
                return 0, len(value_type.values)
            case _:
                return unused, value

    return rank
