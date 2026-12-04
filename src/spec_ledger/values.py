"""The closed set of value types a binding declares, and reading ledger text as those types."""

import datetime
import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


@dataclass(frozen=True)
class ValueType:
    """A declared type. `places`, `min`, `max` and `values` apply only to the names that use them."""

    name: str
    places: int | None = None
    min: str | None = None
    max: str | None = None
    values: tuple[str, ...] = ()


def parse_value(value_type: ValueType, text: str) -> object:
    """Read ledger text as the declared type. Raises ValueError when it is not one."""
    match value_type.name:
        case "str":
            return text
        case "bool":
            if text not in ("true", "false"):
                raise ValueError(f"not true or false: {text!r}")
            return text == "true"
        case "int":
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
            return datetime.date.fromisoformat(text)
        case "datetime":
            moment = datetime.datetime.fromisoformat(text)
            if moment.tzinfo is None:
                raise ValueError(f"date-time has no offset: {text!r}")
            return moment
        case _:
            raise ValueError(f"unsupported type: {value_type.name}")


def _parse_decimal(text: str) -> Decimal:
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"not a decimal: {text!r}") from None
    if not number.is_finite():
        raise ValueError(f"not a finite number: {text!r}")
    return number
