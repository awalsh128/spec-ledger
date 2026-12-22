"""Compare what a function returned with what an example expects, by declared type.

A runner reply encodes each value with the type it saw, as {"type": ..., "value": ...}.
"""

import datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext

from spec_ledger.spec.values import Value, ValueType, decimal_places

# The largest float has 309 digits; the default context keeps only 28.
FLOAT_DIGITS = 1000


class Mismatch(Exception):
    """The returned value is not a valid value of the declared type."""


def encode(value_type: ValueType, value: Value) -> dict:
    """A parsed input, as sent to the runner."""
    if value is None:
        return {"type": "none"}
    match value_type.name:
        case "optional":
            return encode(value_type.inner_type, value)
        case "list":
            return {
                "type": "list",
                "value": [encode(value_type.item_type, item) for item in value],
            }
        case "record":
            parts = {name: encode(part, value[name]) for name, part in value_type.fields.items()}
            return {"type": "dict", "value": parts}
        case "bool":
            return {"type": "bool", "value": value}
        case "int" | "decimal" | "str":
            return {"type": value_type.name, "value": str(value)}
        case "enum":
            return {"type": "str", "value": value}
        case "float":
            return {"type": "float", "value": repr(value)}
        case _:
            return {"type": value_type.name, "value": value.isoformat()}


def decode(value_type: ValueType, encoded: object) -> Value:
    """A returned value as a Python value of the declared type, or Mismatch."""
    if not isinstance(encoded, dict):
        raise Mismatch("not an encoded value")
    seen = encoded.get("type")
    if value_type.name == "optional":
        return None if seen == "none" else decode(value_type.inner_type, encoded)

    wire_names = {"enum": "str", "record": "dict"}
    if seen != wire_names.get(value_type.name, value_type.name):
        raise Mismatch(f"expected {value_type.name}, got {seen}")
    return _decode_value(value_type, encoded.get("value"))


def _decode_value(value_type: ValueType, value: object) -> Value:
    name = value_type.name
    if name == "list" and isinstance(value, list):
        return [decode(value_type.item_type, item) for item in value]
    if name == "record" and isinstance(value, dict) and value.keys() == value_type.fields.keys():
        return {part: decode(declared, value[part]) for part, declared in value_type.fields.items()}
    if name == "bool" and isinstance(value, bool):
        return value
    if name in ("list", "record", "bool") or not isinstance(value, str):
        raise Mismatch(f"not a {name} value")
    try:
        match name:
            case "str":
                return value
            case "enum" if value in value_type.values:
                return value
            case "int":
                return int(value)
            case "decimal":
                return Decimal(value)
            case "float":
                return float(value)
            case "date":
                return datetime.date.fromisoformat(value)
            case "datetime":
                return datetime.datetime.fromisoformat(value)
    except (ValueError, InvalidOperation):
        pass
    raise Mismatch(f"not a {name} value: {value!r}")


def canonical(value_type: ValueType, value: Value) -> Value:
    """The form two values of a type are compared in. Raises Mismatch for a value the type excludes."""
    if value is None:
        return None
    match value_type.name:
        case "optional":
            return canonical(value_type.inner_type, value)
        case "list":
            return [canonical(value_type.item_type, item) for item in value]
        case "record":
            return {name: canonical(part, value[name]) for name, part in value_type.fields.items()}
        case "decimal":
            return _canonical_decimal(value_type, value)
        case "float":
            return _canonical_float(value_type, value)
        case "datetime":
            if value.tzinfo is None:
                raise Mismatch("date-time has no offset")
            # Text keeps the offset; comparing datetimes would equate the same instant.
            return value.isoformat()
        case _:
            return value


def _canonical_decimal(value_type: ValueType, value: Decimal) -> Decimal:
    """Never rounded (Q-35): more places than declared is not a value of the type."""
    if not value.is_finite():
        raise Mismatch(f"not a finite number: {value}")
    if value_type.places is not None and decimal_places(value) > value_type.places:
        raise Mismatch(f"more than {value_type.places} places: {value}")
    return value


def _canonical_float(value_type: ValueType, value: float) -> Decimal:
    """Rounded to the declared precision, half to even, so equality stays transitive."""
    exact = Decimal(value)
    if not exact.is_finite():
        raise Mismatch(f"not a finite number: {value}")
    if value_type.places is None:
        return exact
    with localcontext() as context:
        context.prec = FLOAT_DIGITS
        return exact.quantize(
            Decimal(1).scaleb(-value_type.places),
            rounding=ROUND_HALF_EVEN,
        )
