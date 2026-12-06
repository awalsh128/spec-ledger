import datetime
from decimal import Decimal

import pytest

from spec_ledger.spec.values import UnsupportedTypeError, ValueType, parse_value


@pytest.mark.parametrize(
    ("value_type", "text", "expected"),
    [
        pytest.param(ValueType("bool"), "true", True, id="bool"),
        pytest.param(ValueType("int"), "-7", -7, id="int"),
        pytest.param(ValueType("decimal", places=2), "200.00", Decimal("200.00"), id="decimal"),
        pytest.param(ValueType("float", places=2), "0.5", 0.5, id="float"),
        pytest.param(ValueType("str"), "2026-11-26", "2026-11-26", id="str-stays-text"),
        pytest.param(ValueType("enum", values=("gold",)), "gold", "gold", id="enum"),
        pytest.param(ValueType("date"), "2026-11-26", datetime.date(2026, 11, 26), id="date"),
        pytest.param(
            ValueType("datetime"),
            "2026-11-30T23:30-08:00",
            datetime.datetime(2026, 11, 30, 23, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=-8))),
            id="datetime",
        ),
    ],
)
def test_parse_value_valid_text_gives_the_declared_python_type(value_type, text, expected):
    value = parse_value(value_type, text)

    assert value == expected
    assert type(value) is type(expected)


@pytest.mark.parametrize(
    ("value_type", "text"),
    [
        pytest.param(ValueType("bool"), "yes", id="bool-word"),
        pytest.param(ValueType("int"), "1.5", id="int-fraction"),
        pytest.param(ValueType("int"), "1_000", id="int-underscore"),
        pytest.param(ValueType("int"), " 7 ", id="int-spaces"),
        pytest.param(ValueType("date"), "20261126", id="date-without-dashes"),
        pytest.param(ValueType("date"), "2026-W48-4", id="date-week-form"),
        pytest.param(ValueType("decimal", places=2), "abc", id="decimal-word"),
        pytest.param(ValueType("decimal", places=2), "NaN", id="decimal-nan"),
        pytest.param(ValueType("float", places=2), "inf", id="float-infinity"),
        pytest.param(ValueType("enum", values=("gold",)), "silver", id="enum-unlisted"),
        pytest.param(ValueType("date"), "26/11/2026", id="date-format"),
        pytest.param(ValueType("datetime"), "2026-11-30T23:30", id="datetime-without-offset"),
    ],
)
def test_parse_value_text_outside_the_type_raises(value_type, text):
    with pytest.raises(ValueError):
        parse_value(value_type, text)


def test_parse_value_datetime_keeps_the_written_offset():
    moment = parse_value(ValueType("datetime"), "2026-11-30T23:30-08:00")

    assert moment.utcoffset() == datetime.timedelta(hours=-8)


def test_parse_value_unsupported_type_is_told_apart_from_a_bad_value():
    with pytest.raises(UnsupportedTypeError):
        parse_value(ValueType("set"), "x")


@pytest.mark.parametrize(
    ("value_type", "expected"),
    [
        pytest.param(ValueType("str"), "str", id="plain"),
        pytest.param(ValueType("int", min="0", max="1000"), "int (min 0, max 1000)", id="range"),
        pytest.param(ValueType("decimal", places=2), "decimal (2 places)", id="places"),
        pytest.param(ValueType("enum", values=("standard", "gold")), "enum (one of standard, gold)", id="enum"),
        pytest.param(ValueType("list", items=ValueType("int")), "list of int", id="list"),
        pytest.param(ValueType("optional", of=ValueType("date")), "optional date", id="optional"),
        pytest.param(
            ValueType("optional", of=ValueType("int"), min="0", max="5"),
            "optional int (min 0, max 5)",
            id="bounds-on-a-wrapper-are-shown",
        ),
        pytest.param(
            ValueType("record", fields={"x": ValueType("int"), "y": ValueType("str")}),
            "record {x: int, y: str}",
            id="record",
        ),
    ],
)
def test_value_type_described_reads_as_a_person_would_say_it(value_type, expected):
    assert value_type.described() == expected
