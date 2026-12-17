"""`check` runs bindings to functions of a C++ project that CMake builds, dependencies included.

A project whose top folder has a CMakeLists.txt is configured and built by CMake in the container, and the calls
link against one of its library targets. What FetchContent downloads is fetched once, in the image build, which
has the network. The compile step and the check have none.

Only the source roots and the CMake files reach the container, so everything that is compiled is in the code hash.

Needs Docker, the pinned `gcc` image already pulled locally, and network access for the image build. Without
Docker these are skipped, and a skipped run is reported as not run, never as passed.
Approved by the owner. Changes need the owner's approval.
"""

import shutil
from pathlib import Path

import pytest

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.evidence import load_evidence
from spec_ledger.judging.judge import binding_hash
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

LABEL_H = """\
#pragma once
#include <string>

/** The amount, padded to five digits. */
std::string label(int amount);

/** The C++ standard the library was compiled with. */
int standard();
"""

FMT_LABEL_CPP = """\
#include "shop/label.h"
#include <fmt/format.h>

std::string label(int amount) { return fmt::format("{:05d}", amount); }
int standard() { return static_cast<int>(__cplusplus); }
"""

PLAIN_LABEL_CPP = """\
#include "shop/label.h"

std::string label(int amount) {
    std::string digits = std::to_string(amount);
    return std::string(5 - digits.size(), '0') + digits;
}
int standard() { return static_cast<int>(__cplusplus); }
"""

HEADER = """\
cmake_minimum_required(VERSION 3.20)
project(shop LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
"""

FMT_URL = "https://github.com/fmtlib/fmt/archive/refs/tags/11.2.0.tar.gz"
FMT_SHA256 = "bc23066d87ab3168f27cef3e97d545fa63314f5c79df5ea444d41d56f962c6af"

FETCH_FMT = f"""\
include(FetchContent)
FetchContent_Declare(fmt URL {FMT_URL} URL_HASH SHA256={FMT_SHA256})
FetchContent_MakeAvailable(fmt)
"""

SHOP = "add_library(shop src/label.cpp)\ntarget_include_directories(shop PUBLIC include)\n"
OTHER = "add_library(other src/label.cpp)\ntarget_include_directories(other PUBLIC include)\n"
LINK_FMT = "target_link_libraries(shop PRIVATE fmt::fmt)\n"

# One clause per case: (name, function, inputs, output type, example given, expected output).
CLAUSES = [
    ("label-right", "label", "amount: { type: int }", "str", "{ amount: 42 }", '"00042"'),
    ("label-wrong", "label", "amount: { type: int }", "str", "{ amount: 42 }", '"42"'),
    ("standard", "standard", "", "int", "{}", "201703"),
]
RESULTS = {"label-right": "pass", "label-wrong": "fail", "standard": "pass"}


def write_project(root: Path, cmake: str, label_cpp: str = PLAIN_LABEL_CPP, config: str = "") -> Path:
    """A CMake project with a public header in `include` and its source in `src`, and a confirmed clause for each
    of CLAUSES. `config` is added to spec-ledger.yaml."""
    files = {
        "CMakeLists.txt": cmake,
        "include/shop/label.h": LABEL_H,
        "src/label.cpp": label_cpp,
        "spec.md": "Labels.\n",
        "spec-ledger.yaml": "specs: [spec.md]\nsource_roots: [include, src]\n" + config,
    }
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    write_ledger(root / "spec.ledger.yaml")
    return root


def write_ledger(path: Path) -> None:
    """The ledger for CLAUSES, written twice: the second time with each binding's own digest as `confirmed`."""
    path.write_text(ledger_text({}), encoding="utf-8")
    confirmed = {clause.id: binding_hash(clause.binding) for clause in load_ledger(path).clauses}
    path.write_text(ledger_text(confirmed), encoding="utf-8")


def ledger_text(confirmed: dict[str, str]) -> str:
    clauses, examples = [], []
    for name, function, inputs, output_type, given, expected in CLAUSES:
        clauses.append(
            f"  - id: {name}\n    text: {name}.\n"
            "    anchor: { file: spec.md, headings: [], hash: abc }\n"
            f"    binding:\n      call: shop/label:{function}\n      inputs: {{ {inputs} }}\n"
            f"      outputs: {{ out: {{ type: {output_type} }} }}\n"
        )
        if name in confirmed:
            clauses.append(f"      confirmed: {confirmed[name]}\n")
        examples.append(
            f"  - {{ id: e-{name}, clause: {name}, given: {given}, expect: {{ out: {expected} }}, source: human }}\n"
        )
    return "version: 1\nclauses:\n" + "".join(clauses) + "examples:\n" + "".join(examples)


def results_of(root: Path) -> dict[str, str | None]:
    return {check.clause: check.result for check in check_project(root)}


def reason_it_cannot_start(root: Path) -> str:
    """The one reason every clause shares when the project's build cannot run."""
    checks = check_project(root)
    assert {check.result for check in checks} == {None}
    return checks[0].reason


def keys_of(root: Path):
    """The hashes the evidence of a passing clause names after a check."""
    check_project(root)
    recorded = load_evidence(root)
    return next(evidence for (_, clause, _), evidence in recorded.items() if clause == "label-right").keys


# --- what runs ----------------------------------------------------------------------------------------------


def test_check_library_with_a_fetched_dependency_runs_at_the_projects_own_standard(tmp_path):
    write_project(tmp_path, HEADER + FETCH_FMT + SHOP + LINK_FMT, FMT_LABEL_CPP)

    assert results_of(tmp_path) == RESULTS


def test_check_shared_library_is_found_when_the_check_runs(tmp_path):
    write_project(tmp_path, HEADER + SHOP.replace("add_library(shop", "add_library(shop SHARED"))

    assert results_of(tmp_path) == RESULTS


def test_check_two_libraries_with_a_chosen_target_runs_that_one(tmp_path):
    write_project(tmp_path, HEADER + SHOP + OTHER, config="cmake: { target: shop }\n")

    assert results_of(tmp_path) == RESULTS


# --- what cannot start, and why -----------------------------------------------------------------------------


def test_check_two_libraries_without_a_choice_cannot_start_and_names_both(tmp_path):
    write_project(tmp_path, HEADER + SHOP + OTHER)

    reason = reason_it_cannot_start(tmp_path)

    assert "shop" in reason and "other" in reason
    assert "target" in reason and "spec-ledger.yaml" in reason


def test_check_a_chosen_target_that_does_not_exist_cannot_start_and_names_it(tmp_path):
    write_project(tmp_path, HEADER + SHOP, config="cmake: { target: shpo }\n")

    assert "shpo" in reason_it_cannot_start(tmp_path)


def test_check_project_with_no_library_target_cannot_start_and_says_so(tmp_path):
    write_project(tmp_path, HEADER + "add_executable(app src/label.cpp)\n")

    assert "library target" in reason_it_cannot_start(tmp_path)


def test_check_build_that_downloads_while_building_cannot_start(tmp_path):
    external = f"include(ExternalProject)\nExternalProject_Add(late URL {FMT_URL})\nadd_dependencies(shop late)\n"
    write_project(tmp_path, HEADER + SHOP + external)

    assert "download" in reason_it_cannot_start(tmp_path).lower()


def test_check_library_source_outside_the_source_roots_cannot_start_and_is_named(tmp_path):
    write_project(tmp_path, HEADER + SHOP + "target_sources(shop PRIVATE extra/rates.cpp)\n")
    (tmp_path / "extra").mkdir()
    (tmp_path / "extra" / "rates.cpp").write_text("int rate() { return 1; }\n", encoding="utf-8")

    assert "extra/rates.cpp" in reason_it_cannot_start(tmp_path)


# --- what the evidence names --------------------------------------------------------------------------------


def test_check_the_same_cmake_project_twice_records_the_same_build(tmp_path):
    write_project(tmp_path, HEADER + SHOP)
    first = keys_of(tmp_path)

    second = keys_of(tmp_path)

    assert len(first.build_hash) == 64
    assert second == first


def test_check_after_an_edit_to_the_cmake_file_records_different_code(tmp_path):
    write_project(tmp_path, HEADER + SHOP)
    first = keys_of(tmp_path)
    (tmp_path / "CMakeLists.txt").write_text(
        HEADER + SHOP + "target_compile_definitions(shop PRIVATE RATE=2)\n", encoding="utf-8"
    )

    second = keys_of(tmp_path)

    assert second.code_hash != first.code_hash


def test_check_after_choosing_another_target_records_different_code(tmp_path):
    write_project(tmp_path, HEADER + SHOP + OTHER, config="cmake: { target: shop }\n")
    first = keys_of(tmp_path)
    write_project(tmp_path, HEADER + SHOP + OTHER, config="cmake: { target: other }\n")

    second = keys_of(tmp_path)

    assert second.code_hash != first.code_hash
