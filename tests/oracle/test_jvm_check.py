"""PR 5 (proposed): `check` runs bindings to Java and Kotlin functions through the JVM kits.

The same end-to-end shape as test_typescript_check.py: a real project, the project's own Gradle wrapper, the
pinned JDK image, one result per clause. The build step fetches the Gradle distribution, the Kotlin plugin and
the JDK's dependencies with the network; check itself runs with none.

Needs Docker, the pinned `eclipse-temurin:21-jdk` image already pulled locally, and network access for the
build step. Without Docker these are skipped, and a skipped run is reported as not run, never as passed.

Not yet approved: written for owner approval before any code. The Gradle wrapper files come from
tests/oracle/fixtures/jvm-gradle-wrapper (Gradle 9.6.0).
"""

import shutil
from pathlib import Path

import pytest

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.judge import binding_hash
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

FIXTURE = Path(__file__).parent / "fixtures" / "jvm-gradle-wrapper"

PRICING = """\
package com.example;

import java.math.BigDecimal;

public class Pricing {
    public static int price(int subtotal, int coupon) {
        return subtotal - coupon;
    }

    public static BigDecimal total(BigDecimal subtotal, boolean taxed) {
        return taxed ? subtotal.multiply(new BigDecimal("1.20")) : subtotal;
    }

    public static int raises(int x) {
        throw new IllegalStateException("no coupon");
    }

    public static String reach() {
        try {
            new java.net.URL("https://example.com").openConnection().connect();
            return "reached";
        } catch (Exception error) {
            return "blocked";
        }
    }
}
"""

OVERLOADS = """\
package com.example;

public class Overloads {
    public static int size(int value) {
        return value;
    }

    public static int size(String value) {
        return value.length();
    }
}
"""

DISCOUNT = """\
package com.example

/** The discount for a number of days. */
fun discount(days: Int, member: Boolean): Int = if (member) days * 2 else days
"""

BUILD = """\
plugins {
    java
    kotlin("jvm") version "2.5.0"
}

repositories {
    mavenCentral()
}
"""

# One clause per case: (id, binding call, inputs, output name, output type, example given, expected, result).
CLAUSES = [
    # name, call, inputs, output, output type, example given, expected output, expected result
    (
        "price-right",
        "com.example.Pricing:price",
        {"subtotal": "int", "coupon": "int"},
        "out",
        "int",
        "{ subtotal: 10, coupon: 3 }",
        "7",
        "pass",
    ),  # fmt: skip
    (
        "price-wrong",
        "com.example.Pricing:price",
        {"subtotal": "int", "coupon": "int"},
        "out",
        "int",
        "{ subtotal: 10, coupon: 3 }",
        "8",
        "fail",
    ),  # fmt: skip
    (
        "total-decimal",
        "com.example.Pricing:total",
        {"subtotal": "decimal", "taxed": "bool"},
        "out",
        "decimal",
        '{ subtotal: "100.00", taxed: true }',
        "120.0000",
        "pass",
    ),  # fmt: skip
    ("raises", "com.example.Pricing:raises", {"x": "int"}, "out", "int", "{ x: 1 }", "1", "error"),
    (
        "kotlin-top-level",
        "com.example.DiscountKt:discount",
        {"days": "int", "member": "bool"},
        "out",
        "int",
        "{ days: 4, member: true }",
        "8",
        "pass",
    ),  # fmt: skip
    ("no-network", "com.example.Pricing:reach", {}, "out", "str", "{}", '"blocked"', "pass"),
    (
        "overloaded",
        "com.example.Overloads:size",
        {"value": "int"},
        "out",
        "int",
        "{ value: 1 }",
        "1",
        None,
    ),
]


@pytest.fixture
def project(tmp_path):
    """A Gradle project with Java and Kotlin sources, and a ledger with a clause for each of CLAUSES."""
    sources = tmp_path / "src" / "main"
    (sources / "java" / "com" / "example").mkdir(parents=True)
    (sources / "kotlin" / "com" / "example").mkdir(parents=True)
    (sources / "java" / "com" / "example" / "Pricing.java").write_text(PRICING, encoding="utf-8")
    (sources / "java" / "com" / "example" / "Overloads.java").write_text(OVERLOADS, encoding="utf-8")
    (sources / "kotlin" / "com" / "example" / "Discount.kt").write_text(DISCOUNT, encoding="utf-8")
    shutil.copytree(FIXTURE, tmp_path, dirs_exist_ok=True)
    (tmp_path / "gradlew").chmod(0o755)
    (tmp_path / "build.gradle.kts").write_text(BUILD, encoding="utf-8")
    (tmp_path / "settings.gradle.kts").write_text('rootProject.name = "pricing"\n', encoding="utf-8")
    (tmp_path / "spec.md").write_text("Pricing and discounts.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text(
        "specs: [spec.md]\nsource_roots: [src/main/java, src/main/kotlin]\n"
        "limits:\n  case_seconds: 5\n  process_seconds: 600\n",
        encoding="utf-8",
    )
    write_ledger(tmp_path)
    return tmp_path


def write_ledger(root: Path) -> None:
    """The ledger for CLAUSES, each clause confirmed against its own binding."""
    clauses, examples = [], []
    for name, call, inputs, output, output_type, given, expected, _ in CLAUSES:
        input_text = ", ".join(f"{key}: {{ type: {value} }}" for key, value in inputs.items())
        clauses.append(
            f"  - id: {name}\n    text: {name}.\n"
            "    anchor: { file: spec.md, headings: [], hash: abc }\n"
            f"    binding:\n      call: {call}\n      inputs: {{ {input_text} }}\n"
            f"      outputs: {{ {output}: {{ type: {output_type} }} }}\n"
        )
        examples.append(
            f"  - {{ id: e-{name}, clause: {name}, given: {given}, expect: {{ {output}: {expected} }}, "
            "source: human }"
        )
    path = root / "spec.ledger.yaml"
    text = "version: 1\nclauses:\n" + "".join(clauses) + "examples:\n" + "\n".join(examples) + "\n"
    path.write_text(text, encoding="utf-8")
    ledger = load_ledger(path)
    confirmed = {clause.id: binding_hash(clause.binding) for clause in ledger.clauses}
    path.write_text(_with_confirmations(text, confirmed), encoding="utf-8")


def _with_confirmations(text: str, confirmed: dict[str, str]) -> str:
    """Adds each clause's `confirmed` digest beneath its binding."""
    out, current = [], None
    for line in text.splitlines():
        if line.startswith("  - id: "):
            current = line.removeprefix("  - id: ")
        out.append(line)
        if line.startswith("      outputs: ") and current is not None:
            out.append(f"      confirmed: {confirmed[current]}")
    return "\n".join(out) + "\n"


def test_check_runs_each_java_and_kotlin_binding_in_its_kit(project):
    # Act
    checks = check_project(project)

    # Assert: each clause's result, by its kit's rules (no network, per-case limits, declared outputs).
    results = {check.clause: check.result for check in checks}
    assert results == {name: result for name, *_, result in CLAUSES}
    # The overloaded binding does not start, and the reason says why.
    reasons = {check.clause: check.reason for check in checks}
    assert "overload" in reasons["overloaded"]
