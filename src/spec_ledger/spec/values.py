"""The closed set of value types a binding declares, and reading ledger values as those types."""

import datetime
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from dataclasses_json import DataClassJsonMixin

WHOLE_NUMBER = re.compile(r"-?[0-9]+")
# Ledger text is read as written, so a YAML null arrives as one of these.
EMPTY_SPELLINGS = ("", "~", "null", "Null", "NULL")
SCALAR_NAMES = ("bool", "int", "decimal", "float", "str", "enum", "date", "datetime")

# A value of a declared type. Its Python type follows the ValueType at run time, which a type checker
# cannot see, so it is Any rather than object.
Value = Any


class UnsupportedTypeError(ValueError):
    """The binding names a type outside the closed set, so the clause cannot be checked."""


@dataclass(frozen=True)
class ValueType(DataClassJsonMixin):
    """A declared type. Each optional part applies only to the type names that use it."""

    name: str
    places: int | None = None
    min: str | None = None
    max: str | None = None
    values: tuple[str, ...] = ()
    items: "ValueType | None" = None  # list
    fields: dict[str, "ValueType"] = field(default_factory=dict)  # record
    of: "ValueType | None" = None  # optional

    def described(self) -> str:
        """The type as a person reads it, such as `int (min 0, max 1000)` or `list of str`. Every part that
        the binding hash covers is shown, so what the person confirms is what runs.
        """
        core = self.name
        if self.name == "list" and self.items is not None:
            core = f"list of {self.items.described()}"
        elif self.name == "optional" and self.of is not None:
            core = f"optional {self.of.described()}"
        elif self.name == "record" and self.fields:
            fields = ", ".join(f"{name}: {part.described()}" for name, part in self.fields.items())
            core = f"record {{{fields}}}"
        details = []
        if self.places is not None:
            details.append(f"{self.places} places")
        if self.min is not None:
            details.append(f"min {self.min}")
        if self.max is not None:
            details.append(f"max {self.max}")
        if self.values:
            details.append(f"one of {', '.join(self.values)}")
        return f"{core} ({', '.join(details)})" if details else core

    @property
    def step_places(self) -> int:
        """The decimal places that made-up inputs of this type vary in: the declared ones, or 2."""
        return 2 if self.places is None else self.places

    @property
    def item_type(self) -> "ValueType":
        """The element type of a list. Raises ValueError when none is declared."""
        if self.items is None:
            raise ValueError(f"{self.name} declares no item type")
        return self.items

    @property
    def inner_type(self) -> "ValueType":
        """The type an optional holds. Raises ValueError when none is declared."""
        if self.of is None:
            raise ValueError(f"{self.name} declares no inner type")
        return self.of

    def bounds(self) -> tuple[Value, Value]:
        """The domain's ends as values of the type, None where there is none."""
        low = None if self.min is None else self.parse(self.min)
        high = None if self.max is None else self.parse(self.max)
        return low, high

    def parse(self, raw: object) -> Value:
        """Read a ledger value as this type. Raises ValueError when it is not one."""
        match self.name:
            case "optional" if self.of is not None:
                if isinstance(raw, str) and raw in EMPTY_SPELLINGS:
                    return None
                return self.of.parse(raw)
            case "list" if self.items is not None:
                if not isinstance(raw, list):
                    raise ValueError(f"not a list: {raw!r}")
                return [self.items.parse(item) for item in raw]
            case "record" if self.fields:
                if not isinstance(raw, dict) or raw.keys() != self.fields.keys():
                    raise ValueError(
                        f"not a record with fields {', '.join(self.fields)}: {raw!r}",
                    )
                return {name: part.parse(raw[name]) for name, part in self.fields.items()}
            case name if name in SCALAR_NAMES:
                if not isinstance(raw, str):
                    raise ValueError(f"not a single {name} value: {raw!r}")
                return _parse_scalar(self, raw)
            case _:
                raise UnsupportedTypeError(f"unsupported type: {self.name}")

    def unsupported_names(self) -> Iterator[str]:
        """Names, at any depth, that cannot be checked."""
        if self.name == "list" and self.items is not None:
            yield from self.items.unsupported_names()
        elif self.name == "record" and self.fields:
            for part in self.fields.values():
                yield from part.unsupported_names()
        elif self.name == "optional" and self.of is not None:
            yield from self.of.unsupported_names()
        elif self.name not in SCALAR_NAMES:
            yield self.name


def _parse_scalar(value_type: ValueType, text: str) -> Value:
    match value_type.name:
        case "str":
            return text
        case "bool":
            if text not in ("true", "false"):
                raise ValueError(f"not true or false: {text!r}")
            return text == "true"
        case "int":
            if not WHOLE_NUMBER.fullmatch(text):
                raise ValueError(f"not a whole number: {text!r}")
            return int(text)
        case "decimal":
            return _parse_decimal(text)
        case "float":
            number = float(text)
            if not math.isfinite(number):
                raise ValueError(f"not a finite number: {text!r}")
            return number
        case "enum":
            if text not in value_type.values:
                raise ValueError(f"not one of {', '.join(value_type.values)}: {text!r}")
            return text
        case "date":
            day = datetime.date.fromisoformat(text)
            if day.isoformat() != text:
                raise ValueError(f"not a YYYY-MM-DD date: {text!r}")
            return day
        case _:
            moment = datetime.datetime.fromisoformat(text)
            if moment.tzinfo is None:
                raise ValueError(f"date-time has no offset: {text!r}")
            return moment


def _parse_decimal(text: str) -> Decimal:
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"not a decimal: {text!r}") from None
    if not number.is_finite():
        raise ValueError(f"not a finite number: {text!r}")
    return number


def decimal_places(number: Decimal) -> int:
    """Places after the point that carry a digit; trailing zeros do not count.

    Raises ValueError for a number that is not finite.
    """
    _, digits, exponent = number.as_tuple()
    if not isinstance(exponent, int):
        raise ValueError(f"not a finite number: {number}")
    trailing_zeros = 0
    for digit in reversed(digits):
        if digit != 0:
            break
        trailing_zeros += 1
    if trailing_zeros == len(digits):
        return 0
    return max(0, -(exponent + trailing_zeros))


def written_text(value: Value) -> str:
    """Written values for a person to read."""
    if isinstance(value, dict):
        return ", ".join(f"{name}={written_text(item)}" for name, item in value.items())
    if isinstance(value, list | tuple):
        return f"[{'; '.join(map(written_text, value))}]"
    return repr(value) if value == "" else str(value)
