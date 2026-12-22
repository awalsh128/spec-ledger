"""The C++ glue: what the core writes for a check's bindings, and the refusals that keep a binding from
calling anything. The compiler is not run here: test_cpp_check.py does that in the pinned image."""

import pytest

from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.runners.glue import generate
from spec_ledger.runners.runner import CannotStart
from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import ValueType

HEADER = """\
#ifndef PRICING_H
#define PRICING_H
/** The price after a coupon. */
int price(int subtotal, int coupon);
namespace shop {
int discount(int days, bool member);
}
int size(int value);
int size(const char* value);
std::string reach();
#endif
"""


def binding(call, inputs, outputs):
    return Binding(
        call=call,
        inputs={name: ValueType(kind) for name, kind in inputs.items()},
        outputs={name: ValueType(kind) for name, kind in outputs.items()},
        errors=(),
        confirmed=None,
    )


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "pricing.h").write_text(HEADER, encoding="utf-8")
    return tmp_path


def entry_lines(glue):
    return [line for line in glue.source.splitlines() if line.startswith("    {")]


def test_a_call_is_written_with_its_inputs_in_parameter_order_and_its_header_included(project):
    glue = generate(
        load_kit(kit_directory("cpp")),
        project,
        ["src"],
        (binding("pricing:price", {"coupon": "int", "subtotal": "int"}, {"out": "int"}),),
    )
    assert glue is not None

    assert '#include "pricing.h"' in glue.source
    assert (
        'return encoded("int", price(as_int(inputs, "subtotal"), as_int(inputs, "coupon")));' in glue.source
    )
    assert glue.roots == "src\n"


def test_a_namespaced_function_is_called_by_its_qualified_name(project):
    glue = generate(
        load_kit(kit_directory("cpp")),
        project,
        ["src"],
        (binding("pricing:shop::discount", {"days": "int", "member": "bool"}, {"out": "int"}),),
    )
    assert glue is not None

    assert 'shop::discount(as_int(inputs, "days"), as_bool(inputs, "member"))' in glue.source


@pytest.mark.parametrize(
    ("call", "inputs", "outputs", "reason"),
    [
        ("pricing:size", {"value": "int"}, {"out": "int"}, "overloaded"),
        ("pricing:missing", {"x": "int"}, {"out": "int"}, "function not found: no function missing"),
        ("pricing:price", {"subtotal": "int"}, {"out": "int"}, "are not the parameters of price"),
        ("pricing:price", {"subtotal": "int", "coupon": "int"}, {"a": "int", "b": "int"}, "one value"),
        ("pricing:price", {"subtotal": "int", "coupon": "int"}, {"out": "list"}, "does not return list"),
        ("pricing:price", {"subtotal": "int", "coupon": "float"}, {"out": "int"}, "does not take float"),
        (
            "nowhere:price",
            {"subtotal": "int", "coupon": "int"},
            {"out": "int"},
            "no header for module nowhere",
        ),
    ],
)
def test_a_binding_the_glue_cannot_call_is_refused_with_its_reason(project, call, inputs, outputs, reason):
    glue = generate(load_kit(kit_directory("cpp")), project, ["src"], (binding(call, inputs, outputs),))
    assert glue is not None

    (entry,) = [line for line in entry_lines(glue) if line.startswith(f'    {{"{call}"')]
    assert 'nullptr, "' in entry and reason in entry  # the row has no handler and says why
    assert "call_" not in glue.source  # nothing is written for a call that is refused


def test_a_project_with_a_build_file_cannot_start_and_the_reason_says_so(project):
    (project / "src" / "CMakeLists.txt").write_text("project(pricing)\n", encoding="utf-8")

    with pytest.raises(CannotStart, match="build system") as raised:
        generate(load_kit(kit_directory("cpp")), project, ["src"], ())

    assert "src/CMakeLists.txt" in str(raised.value)


def test_generate_with_a_cmake_file_in_the_top_folder_writes_the_glue(project):
    (project / "CMakeLists.txt").write_text("project(pricing)\n", encoding="utf-8")
    (project / "src" / "CMakeLists.txt").write_text("add_library(pricing pricing.cpp)\n", encoding="utf-8")

    glue = generate(load_kit(kit_directory("cpp")), project, ["src"], ())
    assert glue is not None

    assert glue.roots == "src\n"


def test_a_kit_without_a_glue_writes_none(project):
    assert generate(load_kit(kit_directory("python")), project, ["src"], ()) is None


def test_the_table_ends_with_a_sentinel_row_and_the_count(project):
    glue = generate(load_kit(kit_directory("cpp")), project, ["src"], ())
    assert glue is not None

    assert glue.source.rstrip().endswith(
        "const std::size_t ENTRY_COUNT = sizeof ENTRIES / sizeof ENTRIES[0];"
    )
    assert '{"", "", "", 0, nullptr, "no binding of this kit has that call", "", ""}' in glue.source


def test_two_bindings_of_one_function_each_get_a_row_with_their_own_inputs(project):
    glue = generate(
        load_kit(kit_directory("cpp")),
        project,
        ["src"],
        (
            binding("pricing:price", {"total": "int", "coupon": "int"}, {"out": "int"}),
            binding("pricing:price", {"subtotal": "int", "coupon": "int"}, {"out": "int"}),
        ),
    )
    assert glue is not None

    refused, called = [line for line in entry_lines(glue) if line.startswith('    {"pricing:price"')]
    assert refused.endswith('"coupon:int,total:int", "out:int"},') and "nullptr, " in refused
    assert called.endswith('call_1, nullptr, "coupon:int,subtotal:int", "out:int"},')
