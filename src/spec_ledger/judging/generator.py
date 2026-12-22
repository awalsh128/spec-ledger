"""Make inputs from a binding's domain. The same binding and seed give the same list, in any process.

Our own generator because Hypothesis changed its cases after an unrelated source edit (Q-50). Only
`random.Random` is used, seeded with an integer, and nothing here reads files or iterates a set.
"""

import datetime
import itertools
import random
from decimal import Decimal

from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import EMPTY_SPELLINGS, Value, ValueType

CASE_COUNT = 200  # leaves room for refused cases above the 100 a pass needs (Q-20)
SMALL_DOMAIN = 100  # a smaller domain is listed in full (Q-30)
ATTEMPTS_PER_CASE = 20
UNBOUNDED = 10**9
EDGE_SHARE = 0.2  # how often a bound or another telling value is chosen
ALPHABET = "abcXYZ019 _-.,'\"\\/\t\néß漢é🙂"


def generate_cases(
    binding: Binding,
    seed: int,
    count: int = CASE_COUNT,
) -> list[dict[str, object]]:
    """Up to `count` distinct inputs; fewer when the domain does not hold that many."""
    source = random.Random(seed)
    cases: dict[str, dict] = {}
    for _ in range(count * ATTEMPTS_PER_CASE):
        if len(cases) == count:
            break
        try:
            case = {name: _draw(value_type, source) for name, value_type in binding.inputs.items()}
        except _EmptyDomain:
            break
        cases.setdefault(repr(case), case)
    return list(cases.values())


def list_domain(binding: Binding) -> list[dict[str, object]] | None:
    """Every input the binding allows, when there are fewer than SMALL_DOMAIN; otherwise None."""
    choices = []
    total = 1
    for value_type in binding.inputs.values():
        values = _list_values(value_type)
        if values is None:
            return None
        total *= len(values)
        if total >= SMALL_DOMAIN:
            return None
        choices.append(values)
    return [
        dict(zip(binding.inputs, combination, strict=True)) for combination in itertools.product(*choices)
    ]


class _EmptyDomain(Exception):
    pass


def _bounds(value_type: ValueType) -> tuple[Value, Value]:
    low, high = value_type.bounds()
    return low, high


def _scale(value_type: ValueType) -> int:
    return value_type.places if value_type.places is not None else 2


def _units(value_type: ValueType) -> tuple[int, int]:
    """The bounds of a number or date as whole steps."""
    low, high = _bounds(value_type)
    match value_type.name:
        case "date":
            return (low or datetime.date(1900, 1, 1)).toordinal(), (
                high or datetime.date(2100, 1, 1)
            ).toordinal()
        case "int":
            scale = 1
        case _:
            scale = 10 ** _scale(value_type)
    default_low = -UNBOUNDED if high is None else min(-UNBOUNDED, int(Decimal(str(high))) - UNBOUNDED)
    first = default_low * scale if low is None else _ceiling(Decimal(str(low)) * scale)
    default_high = UNBOUNDED if low is None else max(UNBOUNDED, int(Decimal(str(low))) + UNBOUNDED)
    last = default_high * scale if high is None else _floor(Decimal(str(high)) * scale)
    return first, last


def _floor(number: Decimal) -> int:
    return int(number.to_integral_value(rounding="ROUND_FLOOR"))


def _ceiling(number: Decimal) -> int:
    return int(number.to_integral_value(rounding="ROUND_CEILING"))


def _from_units(value_type: ValueType, units: int) -> Value:
    match value_type.name:
        case "int":
            return units
        case "date":
            return datetime.date.fromordinal(units)
        case "decimal":
            return Decimal(units).scaleb(-_scale(value_type))
        case _:
            return float(Decimal(units).scaleb(-_scale(value_type)))


def _draw_steps(value_type: ValueType, source: random.Random) -> Value:
    first, last = _units(value_type)
    if first > last:
        raise _EmptyDomain
    chance = source.random()
    if chance < EDGE_SHARE:
        scale = 1 if value_type.name in ("int", "date") else 10 ** _scale(value_type)
        edges = [first, first + 1, last, last - 1, 0, scale, -scale]
        units = source.choice([edge for edge in edges if first <= edge <= last])
    elif chance < 2 * EDGE_SHARE:
        near = min(max(0, first), last)
        units = source.randint(max(first, near - 1000), min(last, near + 1000))
    else:
        units = source.randint(first, last)
    return _from_units(value_type, units)


def _draw(value_type: ValueType, source: random.Random) -> Value:
    match value_type.name:
        case "bool":
            return source.random() < 0.5
        case "enum":
            if not value_type.values:
                raise _EmptyDomain
            return source.choice(value_type.values)
        case "int" | "decimal" | "float" | "date":
            return _draw_steps(value_type, source)
        case "str":
            return "".join(source.choice(ALPHABET) for _ in range(source.choice((0, 1, 2, 3, 5, 8, 13, 40))))
        case "datetime":
            moment = datetime.datetime(2000, 1, 1) + datetime.timedelta(
                seconds=source.randrange(-(10**9), 10**9),
            )
            offset = datetime.timedelta(
                minutes=source.choice((0, 60, -300, 330, 765, -720)),
            )
            return moment.replace(tzinfo=datetime.timezone(offset))
        case "list":
            return [_draw(value_type.item_type, source) for _ in range(source.choice((0, 1, 2, 3, 5)))]
        case "record":
            return {name: _draw(part, source) for name, part in value_type.fields.items()}
        case _:  # optional
            if source.random() < EDGE_SHARE:
                return None
            value = _draw(value_type.inner_type, source)
            # The ledger reads these spellings as absent, so a stored case could not be replayed.
            return None if value in EMPTY_SPELLINGS else value


def _list_values(value_type: ValueType) -> list | None:
    match value_type.name:
        case "bool":
            return [False, True]
        case "enum":
            return list(value_type.values)
        case "int" | "decimal" | "date":
            if value_type.min is None or value_type.max is None:
                return None
            if value_type.name == "decimal" and value_type.places is None:
                return None
            first, last = _units(value_type)
            if last - first >= SMALL_DOMAIN:
                return None
            return [_from_units(value_type, units) for units in range(first, last + 1)]
        case "optional":
            values = _list_values(value_type.inner_type)
            return None if values is None else [None, *values]
        case "record":
            parts = [_list_values(part) for part in value_type.fields.values()]
            listed = [part for part in parts if part is not None]
            if len(listed) < len(parts) or _product_size(listed) >= SMALL_DOMAIN:
                return None
            return [dict(zip(value_type.fields, each, strict=True)) for each in itertools.product(*listed)]
        case _:
            return None


def _product_size(parts: list[list]) -> int:
    size = 1
    for part in parts:
        size *= len(part)
    return size


def to_written(value: Value) -> Value:
    """A value in the text form a ledger would hold it in, so `ValueType.parse` reads it back."""
    match value:
        case None:
            return "null"
        case bool():
            return "true" if value else "false"
        case float():
            return repr(value)
        case datetime.date():
            return value.isoformat()
        case list():
            return [to_written(item) for item in value]
        case dict():
            return {name: to_written(part) for name, part in value.items()}
        case _:
            return str(value)
