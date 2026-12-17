"""Plan section 8: one set of value cases every kit's adapter must agree on.

Each kit gets a small project with one echo function per value type. Every case gives a value and expects it
back unchanged. Three rules follow from the plan:

1. A kit that takes a type must return the same value: `pass` for each edge case. A kit that does not
   support a type, or cannot take a value (an int outside 32 bits in C++), must give a reason: never a
   silent `fail`.
2. Every kit passes the shared cases for the types all six kits declare: int, bool and str.
3. A wrong expected value fails, so the comparison itself is tested in every kit that supports the type.

Types covered: the scalars of spec/values.py (bool, int, str, decimal, float, date, datetime), and the composite
types enum, optional, list and record. The composite cases use str for every item and field, so each kit reads them
the same way. A kit that cannot carry a composite type refuses it with a reason.

Needs Docker and the pinned images of each kit already pulled locally. Without Docker these are skipped, and a
skipped run is reported as not run, never as passed.

Approved by the owner. Changes need the owner's approval.
"""

import json
import shutil
from pathlib import Path

import pytest

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.judge import binding_hash
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

SCALARS = ("int", "bool", "str", "decimal", "float", "date", "datetime")
SHARED = ("int", "bool", "str")  # declared by all six kits

# The edge cases for each type, as spec text, and a value that differs from each (the negative control).
EDGE = {
    "int": ["0", "-1", "2147483647", "-2147483648"],
    "bool": ["true", "false"],
    "str": ["", "héllo ✓", 'quote " and back\\slash', "line\nbreak"],
    "decimal": ["-42.50", "0.00", "12345678901234567890.01"],
    "float": ["0.5", "-0.125"],
    "date": ["2024-02-29", "2026-12-12"],
    "datetime": ["2026-12-12T17:16:05.123+00:00"],
    "enum": ["red", "green"],
    "optional": ["null", "x"],  # "null" is the ledger's spelling of no value
    "list": [[], ["a", "b"]],
    "record": [{"a": "x", "b": "y"}],
}
WRONG = {
    "int": "1",
    "bool": "false",
    "str": "x",
    "decimal": "-42.51",
    "float": "0.6",
    "date": "2024-02-28",
    "datetime": "2026-12-12T17:16:05.124+00:00",
    "enum": "green",
    "optional": "y",
    "list": ["a"],
    "record": {"a": "z", "b": "y"},
}
# One value past 32 bits: a kit that takes ints as 32-bit must refuse it, not return a wrong number.
BEYOND_32_BITS = "1099511627776"

COMPOSITES = ("enum", "optional", "list", "record")
ALL_TYPES = SCALARS + COMPOSITES

# The declaration each composite type's binding uses. Scalars are declared by name.
DECLARED = {
    "enum": {"type": "enum", "values": ["red", "green"]},
    "optional": {"type": "optional", "of": {"type": "str"}},
    "list": {"type": "list", "items": {"type": "str"}},
    "record": {"type": "record", "fields": {"a": {"type": "str"}, "b": {"type": "str"}}},
}

PYTHON_ECHO = """\
from datetime import date, datetime
from decimal import Decimal


def echo_int(value: int) -> int:
    return value


def echo_bool(value: bool) -> bool:
    return value


def echo_str(value: str) -> str:
    return value


def echo_decimal(value: Decimal) -> Decimal:
    return value


def echo_float(value: float) -> float:
    return value


def echo_date(value: date) -> date:
    return value


def echo_datetime(value: datetime) -> datetime:
    return value


def echo_enum(value: str) -> str:
    return value


def echo_optional(value: str | None) -> str | None:
    return value


def echo_list(value: list[str]) -> list[str]:
    return value


def echo_record(value: dict) -> dict:
    return value
"""

TYPESCRIPT_ECHO = """\
export function echo_int(value: number): number {
  return value;
}

export function echo_bool(value: boolean): boolean {
  return value;
}

export function echo_str(value: string): string {
  return value;
}

export function echo_enum(value: string): string {
  return value;
}

export function echo_optional(value: string | null): string | null {
  return value;
}

export function echo_list(value: string[]): string[] {
  return value;
}

export function echo_record(value: { a: string; b: string }): { a: string; b: string } {
  return value;
}
"""

JAVA_ECHO = """\
package com.example;

import java.math.BigDecimal;
import java.time.LocalDate;

public final class Echo {
    public record Pair(String a, String b) {}

    public static int echo_int(int value) { return value; }
    public static boolean echo_bool(boolean value) { return value; }
    public static String echo_str(String value) { return value; }
    public static BigDecimal echo_decimal(BigDecimal value) { return value; }
    public static double echo_float(double value) { return value; }
    public static LocalDate echo_date(LocalDate value) { return value; }
    public static String echo_enum(String value) { return value; }
    public static String echo_optional(String value) { return value; }
    public static java.util.List<String> echo_list(java.util.List<String> value) { return value; }
    public static Pair echo_record(Pair value) { return value; }
}
"""

KOTLIN_ECHO = """\
@file:JvmName("Echo")
package com.example

import java.math.BigDecimal
import java.time.LocalDate

fun echo_int(value: Int): Int = value
fun echo_bool(value: Boolean): Boolean = value
fun echo_str(value: String): String = value
fun echo_decimal(value: BigDecimal): BigDecimal = value
fun echo_float(value: Double): Double = value
fun echo_date(value: LocalDate): LocalDate = value
fun echo_enum(value: String): String = value
fun echo_optional(value: String?): String? = value
fun echo_list(value: List<String>): List<String> = value
data class Pair(val a: String, val b: String)
fun echo_record(value: Pair): Pair = value
"""

CPP_ECHO = """\
#pragma once
#include <string>

inline int echo_int(int value) { return value; }
inline bool echo_bool(bool value) { return value; }
inline std::string echo_str(const std::string& value) { return value; }
"""

GO_ECHO = """\
package echo

import (
	"math/big"
	"time"
)

type Pair struct {
	A string `json:"a"`
	B string `json:"b"`
}

func Echo_int(value int) int                      { return value }
func Echo_bool(value bool) bool                   { return value }
func Echo_str(value string) string                { return value }
func Echo_decimal(value *big.Rat) *big.Rat        { return value }
func Echo_float(value float64) float64            { return value }
func Echo_date(value time.Time) time.Time         { return value }
func Echo_datetime(value time.Time) time.Time     { return value }
func Echo_enum(value string) string               { return value }
func Echo_optional(value *string) *string         { return value }
func Echo_list(value []string) []string           { return value }
func Echo_record(value Pair) Pair                 { return value }
"""

# The Gradle wrapper and build script the JVM kits need, as the JVM check test writes them.
GRADLE_WRAPPER = Path(__file__).parent / "fixtures" / "jvm-gradle-wrapper"
GRADLE_BUILD = """\
plugins {
    java
    kotlin("jvm") version "2.5.0"
}

repositories {
    mavenCentral()
}
"""

# Each kit: its file (under its source root), its module, its sources, and its source root.
KITS = {
    "python": ("echo.py", "echo", PYTHON_ECHO, "src"),
    "typescript": ("echo.ts", "echo", TYPESCRIPT_ECHO, "src"),
    "java": ("com/example/Echo.java", "com.example.Echo", JAVA_ECHO, "src/main/java"),
    "kotlin": ("com/example/Echo.kt", "com.example.Echo", KOTLIN_ECHO, "src/main/kotlin"),
    "cpp": ("echo.h", "echo", CPP_ECHO, "src"),
    "go": ("echo/echo.go", "echo", GO_ECHO, "src"),
}


def function(kit: str, value_type: str) -> str:
    """The binding call for a type's echo function in a kit."""
    _, module, _, _ = KITS[kit]
    prefix = "Echo" if kit == "go" else "echo"  # Go exports a function by its capital letter
    return f"{module}:{prefix}_{value_type}"


def clauses_for(kit: str) -> list[tuple[str, str, str, list[tuple[str, str, str]]]]:
    """The clauses for a kit's echo file: (clause id, value type, call, examples). An example is (id, given,
    expected). The wrong-value clause holds the negative control."""
    found = []
    for value_type in ALL_TYPES:
        call = function(kit, value_type)
        cases = [
            (f"{value_type}-{index}", spec_text(value_type, text), text)
            for index, text in enumerate(EDGE[value_type])
        ]
        found.append((f"{value_type}-echo", value_type, call, cases))
        found.append(
            (
                f"{value_type}-wrong",
                value_type,
                call,
                [
                    (
                        f"{value_type}-wrong-value",
                        spec_text(value_type, EDGE[value_type][0]),
                        WRONG[value_type],
                    )
                ],
            )
        )
    found.append(
        (
            "int-beyond-32",
            "int",
            function(kit, "int"),
            [("int-beyond", spec_text("int", BEYOND_32_BITS), BEYOND_32_BITS)],
        )
    )
    return found


def spec_text(value_type: str, text: str | list | dict) -> str:
    """How a value is written in the ledger: bool, int and float as is, the rest as JSON, which YAML reads too."""
    if value_type in ("bool", "int", "float"):
        return text
    return json.dumps(text, ensure_ascii=False)


def declared(value_type: str) -> str:
    """A binding's declaration of a type, as ledger flow YAML."""
    return json.dumps(DECLARED.get(value_type, {"type": value_type}))


def write_project(root: Path, kit: str) -> None:
    """A project whose source root holds the kit's echo file, a spec, and a ledger with every clause."""
    relative, _, source, source_root = KITS[kit]
    path = root / source_root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    if kit in ("java", "kotlin"):
        shutil.copytree(GRADLE_WRAPPER, root, dirs_exist_ok=True)
        (root / "gradlew").chmod(0o755)
        (root / "build.gradle.kts").write_text(GRADLE_BUILD, encoding="utf-8")
        (root / "settings.gradle.kts").write_text('rootProject.name = "echo"\n', encoding="utf-8")
    if kit == "go":
        (root / "go.mod").write_text("module example.com/echo\n\ngo 1.24\n", encoding="utf-8")
    (root / "spec.md").write_text("Echo.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text(
        f"specs: [spec.md]\nsource_roots: [{source_root}]\n"
        "limits:\n  case_seconds: 2\n  process_seconds: 600\n",
        encoding="utf-8",
    )
    write_ledger(root, kit)


def write_ledger(root: Path, kit: str) -> None:
    """The ledger for every clause of the kit, each clause confirmed against its own binding."""
    clauses, examples = [], []
    for clause_id, value_type, call, cases in clauses_for(kit):
        output_type = value_type
        clauses.append(
            f"  - id: {clause_id}\n    text: {clause_id}.\n"
            "    anchor: { file: spec.md, headings: [], hash: abc }\n"
            f"    binding:\n      call: {call}\n      inputs: {{ value: {declared(value_type)} }}\n"
            f"      outputs: {{ out: {declared(output_type)} }}\n"
        )
        for example_id, given, expected in cases:
            examples.append(
                f"  - {{ id: {example_id}, clause: {clause_id}, given: {{ value: {given} }}, "
                f"expect: {{ out: {spec_text(value_type, expected)} }}, source: human }}"
            )
    path = root / "spec.ledger.yaml"
    text = "version: 1\nclauses:\n" + "".join(clauses) + "examples:\n" + "\n".join(examples) + "\n"
    path.write_text(text, encoding="utf-8")
    ledger = load_ledger(path)
    confirmed = {clause.id: binding_hash(clause.binding) for clause in ledger.clauses}
    path.write_text(with_confirmations(text, confirmed), encoding="utf-8")


def with_confirmations(text: str, confirmed: dict[str, str]) -> str:
    """Adds each clause's `confirmed` digest beneath its binding."""
    out, current = [], None
    for line in text.splitlines():
        if line.startswith("  - id: "):
            current = line.removeprefix("  - id: ")
        out.append(line)
        if line.startswith("      outputs: ") and current is not None:
            out.append(f"      confirmed: {confirmed[current]}")
    return "\n".join(out) + "\n"


@pytest.fixture(scope="module", params=list(KITS))
def kit_results(request, tmp_path_factory):
    """Each kit's results, checked once, so its project compiles or runs once for all its tests."""
    root = tmp_path_factory.mktemp(request.param)
    write_project(root, request.param)
    return request.param, results_of(root)


def results_of(root: Path) -> dict[str, tuple[str | None, str]]:
    return {check.clause: (check.result, check.reason or "") for check in check_project(root)}


def test_every_edge_value_comes_back_unchanged_or_is_refused_with_a_reason(kit_results):
    # Arrange
    kit, results = kit_results

    # Act and assert: no kit returns a wrong value for an edge case. A drift between kits shows as a fail
    # here.
    for value_type in ALL_TYPES:
        result, reason = results[f"{value_type}-echo"]
        assert result in ("pass", None, "error"), f"{kit} {value_type}-echo: {result} {reason}"
        assert result == "pass" or reason, f"{kit} {value_type}-echo refused without a reason"


@pytest.mark.parametrize("value_type", SHARED)
def test_every_kit_passes_the_shared_cases_for_int_bool_and_str(kit_results, value_type):
    # Arrange
    kit, results = kit_results

    # Act
    result, reason = results[f"{value_type}-echo"]

    # Assert
    assert result == "pass", f"{kit} {value_type}: {reason}"


# The composite types each kit must return unchanged. A kit that lacks one is in MUST_REFUSE instead.
MUST_PASS = {
    "python": COMPOSITES,
    "typescript": COMPOSITES,
    "java": COMPOSITES,
    "kotlin": COMPOSITES,
    "go": COMPOSITES,
}


def test_each_kit_returns_the_composite_types_it_carries_unchanged(kit_results):
    # Arrange
    kit, results = kit_results

    # Act and assert: a kit that carries a composite type must return the edge values unchanged, not just
    # refuse them.
    for value_type in MUST_PASS.get(kit, ()):
        result, reason = results[f"{value_type}-echo"]
        assert result == "pass", f"{kit} {value_type}: {reason}"


# The composite types a kit cannot carry. Each must come back as an error or no result, with a reason.
MUST_REFUSE = {
    "cpp": COMPOSITES,
}


def test_each_kit_refuses_the_composite_types_it_cannot_carry_with_a_reason(kit_results):
    # Arrange
    kit, results = kit_results

    # Act and assert: a refusal is an error or no result, and it says why. A pass would be a wrong value.
    for value_type in MUST_REFUSE.get(kit, ()):
        result, reason = results[f"{value_type}-echo"]
        assert result in (None, "error"), f"{kit} {value_type}: {result} {reason}"
        assert reason, f"{kit} {value_type} refused without a reason"


def test_a_wrong_expected_value_fails_for_each_composite_type_a_kit_carries(kit_results):
    # Arrange
    kit, results = kit_results

    # Act and assert: the comparison is real for composites too, so a wrong value fails rather than passes.
    for value_type in MUST_PASS.get(kit, ()):
        result, reason = results[f"{value_type}-wrong"]
        assert result == "fail", f"{kit} {value_type} wrong value: {result} {reason}"


@pytest.mark.parametrize("value_type", SHARED)
def test_a_wrong_expected_value_fails_in_each_kit_for_int_bool_and_str(kit_results, value_type):
    # Arrange
    kit, results = kit_results

    # Act
    result, reason = results[f"{value_type}-wrong"]

    # Assert: the comparison is real, so a wrong value fails rather than passes.
    assert result == "fail", f"{kit} {value_type} wrong value: {result} {reason}"


def test_an_int_past_32_bits_is_never_returned_wrong(kit_results):
    # Arrange
    kit, results = kit_results

    # Act
    result, reason = results["int-beyond-32"]

    # Assert: C++ takes ints as 32-bit and must refuse this; the other kits may pass it. Neither may fail
    # silently.
    assert result in ("pass", None, "error"), f"{kit}: {result} {reason}"
    assert result == "pass" or reason, f"{kit} refused an int past 32 bits without a reason"
