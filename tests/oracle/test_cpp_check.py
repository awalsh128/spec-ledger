"""PR 6 (proposed): `check` runs bindings to C++ functions through the C++ kit.

The same end-to-end shape as test_jvm_check.py: a real project with a header, sources and an include-path
header,
the pinned `gcc` image, one result per clause. The compile step builds every source root with g++ (C++20,
flags pinned in the kit) with no network and no build file. Each case runs in a child process: a segfault or a
timeout is an error for that case, and the examples after it in the same clause still run.

Projects that need a build system, or a header that is missing, cannot start, and the reason says so.

Needs Docker and the pinned `gcc` image already pulled locally. Without Docker these are skipped, and a
skipped run is reported as not run, never as passed.

Not yet approved: written for owner approval before any code.
"""

import shutil
from pathlib import Path

import pytest

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.judge import binding_hash
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

PRICING_H = """\
#ifndef PRICING_H
#define PRICING_H

#include <string>

/** The price after a coupon. */
int price(int subtotal, int coupon);

namespace shop {
/** The discount for a number of days. */
int discount(int days, bool member);
}

int raises(int x);
int spins(int x);
int segfault_at_zero(int x);
int size(int value);
int size(const std::string& value);
std::string reach();

#endif
"""

PRICING_CPP = """\
#include "pricing.h"

#include <netdb.h>
#include <cstring>
#include <stdexcept>

static_assert(__cplusplus >= 202002L, "the kit compiles C++20");

int price(int subtotal, int coupon) { return subtotal - coupon; }

namespace shop {
int discount(int days, bool member) { return member ? days * 2 : days; }
}

int raises(int x) {
    if (x > 0) throw std::runtime_error("no coupon");
    return x;
}

int spins(int x) {
    if (x == 1) {
        for (;;) {
        }
    }
    return x;
}

int segfault_at_zero(int x) {
    if (x == 0) {
        *static_cast<volatile int*>(nullptr) = 1;
    }
    return x;
}

int size(int value) { return value; }
int size(const std::string& value) { return static_cast<int>(value.size()); }

std::string reach() {
    addrinfo hints{};
    addrinfo* found = nullptr;
    if (getaddrinfo("example.com", "80", &hints, &found) == 0) {
        freeaddrinfo(found);
        return "reached";
    }
    return "blocked";
}
"""

LIB_PRICE_H = """\
#ifndef LIB_PRICE_H
#define LIB_PRICE_H

/** Twice the amount, reached through the include path. */
inline int doubled(int amount) { return 2 * amount; }

#endif
"""

# One clause per case: (name, binding call, inputs, output type, examples, expected result). Each example is
# (id, given, expected output), written in the ledger's own syntax.
CLAUSES = [
    (
        "price-right",
        "pricing:price",
        {"subtotal": "int", "coupon": "int"},
        "int",
        [("e-price-right", "{ subtotal: 10, coupon: 3 }", "7")],
        "pass",
    ),
    (
        "price-wrong",
        "pricing:price",
        {"subtotal": "int", "coupon": "int"},
        "int",
        [("e-price-wrong", "{ subtotal: 10, coupon: 3 }", "8")],
        "fail",
    ),
    (
        "include-path",
        "lib/price:doubled",
        {"amount": "int"},
        "int",
        [("e-include-path", "{ amount: 4 }", "8")],
        "pass",
    ),
    (
        "namespace",
        "pricing:shop::discount",
        {"days": "int", "member": "bool"},
        "int",
        [("e-namespace", "{ days: 4, member: true }", "8")],
        "pass",
    ),
    (
        "raises",
        "pricing:raises",
        {"x": "int"},
        "int",
        [("e-raises", "{ x: 1 }", "1")],
        "error",
    ),
    (
        "segfault",
        "pricing:segfault_at_zero",
        {"x": "int"},
        "int",
        [("e-segfault", "{ x: 0 }", "0")],
        "error",
    ),
    (
        "spins",
        "pricing:spins",
        {"x": "int"},
        "int",
        [("e-spins", "{ x: 1 }", "1")],
        "error",
    ),
    (
        "no-network",
        "pricing:reach",
        {},
        "str",
        [("e-no-network", "{}", '"blocked"')],
        "pass",
    ),
    (
        "overloaded",
        "pricing:size",
        {"value": "int"},
        "int",
        [("e-overloaded", "{ value: 1 }", "1")],
        None,
    ),
    (
        # Crash isolation: the example after a segfault still runs in its own child, and is not in the reason.
        "crash-batch",
        "pricing:segfault_at_zero",
        {"x": "int"},
        "int",
        [("e-crash", "{ x: 0 }", "0"), ("e-after-crash", "{ x: 5 }", "5")],
        "error",
    ),
    (
        # Timeout isolation: the example after a timeout still runs, and is not in the reason.
        "spin-batch",
        "pricing:spins",
        {"x": "int"},
        "int",
        [("e-spin", "{ x: 1 }", "1"), ("e-after-spin", "{ x: 5 }", "5")],
        "error",
    ),
]


def write_project(root: Path, sources: dict[str, str], source_root: str = "src") -> Path:
    """A project whose source root holds `sources` (relative path to text) and a spec with one clause per
    binding in CLAUSES, each confirmed against its own binding."""
    for relative, text in sources.items():
        path = root / source_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "spec.md").write_text("Pricing.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text(
        f"specs: [spec.md]\nsource_roots: [{source_root}]\n"
        "limits:\n  case_seconds: 2\n  process_seconds: 600\n",
        encoding="utf-8",
    )
    return root


@pytest.fixture
def project(tmp_path):
    """A C++ project with the pricing header, its source and an include-path header, and a ledger with a
    clause for each of CLAUSES."""
    write_project(
        tmp_path,
        {"pricing.h": PRICING_H, "pricing.cpp": PRICING_CPP, "lib/price.h": LIB_PRICE_H},
    )
    write_ledger(tmp_path)
    return tmp_path


def write_ledger(root: Path) -> None:
    """The ledger for CLAUSES, each clause confirmed against its own binding."""
    clauses, examples = [], []
    for name, call, inputs, output_type, cases, _ in CLAUSES:
        input_text = ", ".join(f"{key}: {{ type: {value} }}" for key, value in inputs.items())
        clauses.append(
            f"  - id: {name}\n    text: {name}.\n"
            "    anchor: { file: spec.md, headings: [], hash: abc }\n"
            f"    binding:\n      call: {call}\n      inputs: {{ {input_text} }}\n"
            f"      outputs: {{ out: {{ type: {output_type} }} }}\n"
        )
        for example_id, given, expected in cases:
            examples.append(
                f"  - {{ id: {example_id}, clause: {name}, given: {given}, "
                f"expect: {{ out: {expected} }}, source: human }}"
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


def test_check_runs_each_cpp_binding_in_its_kit(project):
    # Act
    checks = check_project(project)

    # Assert: each clause's result, by the kit's rules (no network, per-case limits, declared outputs).
    results = {check.clause: check.result for check in checks}
    assert results == {name: result for name, *_, result in CLAUSES}


def test_an_overloaded_function_does_not_start_and_the_reason_says_so(project):
    checks = check_project(project)

    reasons = {check.clause: check.reason for check in checks}
    assert "overload" in reasons["overloaded"]


def test_a_segfault_does_not_stop_the_example_after_it(project):
    checks = check_project(project)

    reasons = {check.clause: check.reason for check in checks}
    assert "e-crash" in reasons["crash-batch"]
    assert "e-after-crash" not in reasons["crash-batch"]


def test_a_timeout_does_not_stop_the_example_after_it(project):
    checks = check_project(project)

    reasons = {check.clause: check.reason for check in checks}
    assert "e-spin" in reasons["spin-batch"]
    assert "e-after-spin" not in reasons["spin-batch"]


def test_a_missing_header_does_not_start_and_the_reason_names_it(tmp_path):
    # Arrange: one source includes a header that is not in the project.
    write_project(
        tmp_path,
        {"pricing.h": PRICING_H, "pricing.cpp": PRICING_CPP, "broken.cpp": '#include "missing/nothing.h"\n'},
    )
    write_ledger(tmp_path)

    # Act
    checks = check_project(tmp_path)

    # Assert: every clause shares the one compile, so each reports the same cannot-start reason.
    price = next(check for check in checks if check.clause == "price-right")
    assert price.result is None
    assert "missing/nothing.h" in price.reason


def test_a_project_with_a_cmake_file_says_it_needs_a_build_system(tmp_path):
    # Arrange: the project's own build file, which the C++ kit does not run.
    write_project(
        tmp_path,
        {
            "pricing.h": PRICING_H,
            "pricing.cpp": PRICING_CPP,
            "CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\n",
        },
    )
    write_ledger(tmp_path)

    # Act
    checks = check_project(tmp_path)

    # Assert: it says so plainly, and names the file, rather than failing in the compiler.
    price = next(check for check in checks if check.clause == "price-right")
    assert price.result is None
    assert "build system" in price.reason
    assert "CMakeLists.txt" in price.reason
