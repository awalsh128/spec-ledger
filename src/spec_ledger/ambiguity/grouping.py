"""From the candidates' behaviour on each input to a few ranked, shrunk disagreements. No model."""

import datetime
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple

from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import bounds, ValueType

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
        known = [o for o in self.outputs if o is not None]
        names = {name for o in known for name in o}
        return frozenset(n for n in names if any(o.get(n) != known[0].get(n) for o in known))

    def readings(self) -> list[ReadingGroup]:
        """(shown, output, candidates), the most supported first."""
        counts = Counter(s for s in self.shown if s is not None)
        outputs = dict(zip(self.shown, self.outputs))
        return [ReadingGroup(s, outputs[s], n) for s, n in sorted(counts.items(), key=lambda c: (-c[1], c[0]))]


@dataclass(frozen=True)
class Merged:
    """Probes that divide the candidates the same way, shown as one of them."""

    witness: Split
    probes: int  # how many probes split this way


def merge(splits: list[Split]) -> list[Merged]:
    """One entry for each way of grouping the candidates and set of differing fields, ranked by the
    share of probes that split that way, then by how evenly the candidates divide."""
    alike: dict[tuple, list[Split]] = {}
    for split in splits:
        if split.disagrees:
            alike.setdefault((split.groups, split.differing_fields), []).append(split)
    merged = [Merged(min(each, key=_length), len(each)) for each in alike.values()]
    return sorted(
        merged,
        key=lambda m: (-m.probes, max(n for _, _, n in m.witness.readings()), _length(m.witness)),
    )


def shrink(
    witness: Split,
    binding: Binding,
    examples: list[dict],
    split_all: Callable[[list[dict]], list[Split]],
    rounds: int = SHRINK_ROUNDS,
) -> Split:
    """A simpler input on which the candidates divide the same way. A local minimum, not a proof."""
    best = witness
    for _ in range(rounds):
        before = best
        for name, value_type in binding.inputs.items():
            used = [e[name] for e in examples]
            best = _simplified(best, witness, name, value_type, used, split_all)
        if best is before:
            break
    return best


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


def simpler_values(value_type: ValueType, value: object, used: list) -> list:
    """Values in the domain strictly simpler than this one, so that shrinking always ends."""
    if value_type.name == "optional":
        return [] if value is None else [None, *simpler_values(value_type.of, value, used)]
    match value_type.name:
        case "int" | "decimal" | "float":
            kind = {"int": int, "decimal": Decimal, "float": float}[value_type.name]
            near = [0, 1, 10, 100, 1000, int(value / 2), int(value), value - 1 if value > 0 else value + 1]
            choices = [*used, *(kind(n) for n in near)]
        case "bool":
            choices = [False]
        case "str":
            choices = [*used, "", "a", value[: len(value) // 2], value[:-1]]
        case "list":
            choices = [[], value[: len(value) // 2], value[1:], value[:-1]]
        case "enum":
            choices = list(value_type.values)
        case "date":
            choices = [*used, datetime.date(2000, 1, 1), datetime.date(value.year, 1, 1)]
        case _:
            return []
    rank = _simplicity(value_type, used)
    low, high = bounds(value_type)
    found = []
    for choice in sorted((c for c in choices if c is not None), key=rank):
        inside = (low is None or choice >= low) and (high is None or choice <= high)
        if inside and rank(choice) < rank(value) and choice not in found:
            found.append(choice)
    return found


def _simplicity(value_type: ValueType, used: list) -> Callable:
    def rank(value: object) -> tuple:
        unused = value not in used
        match value_type.name:
            case "int" | "decimal" | "float":
                return unused, len(f"{value}".strip("-0.")), abs(value), value < 0
            case "str" | "list":
                return unused, len(value), repr(value)
            case "enum":
                return 0, value_type.values.index(value)
            case _:
                return unused, value

    return rank


def _length(split: Split) -> tuple:
    text = repr(sorted(split.inputs.items()))
    return len(text), text
