"""PR 6 (proposed): the C++ kit, for drafting and suggestions.

A binding names the module as the header path without its extension, then the function after the first colon:
`pricing:price` is `pricing.h` under a source root. A function in a namespace is written with its qualified
name: `pricing:shop::discount`. Overloads are refused. Functions with internal linkage (`static`, or in an
anonymous namespace) are not drafted, because a call cannot reach them.

Drafting tests read sources only and need no Docker. The check path, which compiles and runs the C++ in the
pinned `gcc` image, is in test_cpp_check.py.

Not yet approved: written for owner approval before code.
"""

import pytest
from spec_ledger.kits import SHIPPED_KITS, kit_directory, kit_for_module, load_kit
from spec_ledger.review.bindings import suggest_functions
from spec_ledger.signatures import functions_in

from spec_ledger.setup import draft_binding

GCC_IMAGE_DIGEST = "gcc@sha256:ae5dd864170e7b0829922d8f25a9bf69443d304ef2b86aef6f86b858a4899779"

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

static int hidden(int x) { return x; }

int price(int subtotal, int coupon) { return subtotal - coupon; }
"""

LIB_PRICE_H = """\
#ifndef LIB_PRICE_H
#define LIB_PRICE_H

/** Twice the amount, for the include-path case. */
inline int doubled(int amount) { return 2 * amount; }

#endif
"""


def write_cpp_project(root):
    """A project whose source root `src` holds the header `pricing.h`, its source, and `lib/price.h`, which
    `pricing.h`'s users reach through the include path."""
    sources = root / "src"
    (sources / "lib").mkdir(parents=True)
    (sources / "pricing.h").write_text(PRICING_H, encoding="utf-8")
    (sources / "pricing.cpp").write_text(PRICING_CPP, encoding="utf-8")
    (sources / "lib" / "price.h").write_text(LIB_PRICE_H, encoding="utf-8")
    (root / "spec.md").write_text("Pricing.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [spec.md]\nsource_roots: [src]\n", encoding="utf-8")
    return root


# --- the kit ------------------------------------------------------------------------------------------------


def test_cpp_kit_is_shipped_and_names_its_grammar_and_query():
    kit = load_kit(kit_directory("cpp"))

    assert "cpp" in SHIPPED_KITS
    assert kit.name == "cpp"
    assert kit.grammar == "tree_sitter_cpp"
    assert kit.signatures == "signatures.scm"


def test_cpp_kit_reads_headers_and_sources():
    kit = load_kit(kit_directory("cpp"))

    assert ".h" in kit.extensions and ".cpp" in kit.extensions


def test_cpp_kit_pins_its_compiler_image_by_digest():
    assert load_kit(kit_directory("cpp")).image == GCC_IMAGE_DIGEST


def test_a_header_belongs_to_the_cpp_kit(tmp_path):
    write_cpp_project(tmp_path)

    kit = kit_for_module(tmp_path, ["src"], "pricing")

    assert kit.name == "cpp"


# --- drafting -----------------------------------------------------------------------------------------------


def test_header_functions_are_read_and_the_namespace_is_kept_in_the_call(tmp_path):
    root = write_cpp_project(tmp_path)

    draft = draft_binding(root, "pricing:shop::discount")

    assert "call: pricing:shop::discount\n" in draft
    assert "    days: { type: int }\n" in draft
    assert "    member: { type: bool }\n" in draft


def test_static_functions_in_a_source_are_not_drafted():
    kit = load_kit(kit_directory("cpp"))

    names = [each.name for each in functions_in(PRICING_CPP.encode(), kit)]

    assert "hidden" not in names
    assert "price" in names


def test_a_function_declared_twice_is_refused(tmp_path):
    root = write_cpp_project(tmp_path)

    with pytest.raises(ValueError, match="overload"):
        draft_binding(root, "pricing:size")


def test_a_function_in_an_included_header_is_drafted_through_its_include_path(tmp_path):
    root = write_cpp_project(tmp_path)

    draft = draft_binding(root, "lib/price:doubled")

    assert "call: lib/price:doubled\n" in draft
    assert "    amount: { type: int }\n" in draft


def test_suggestions_find_cpp_functions_by_their_doc_comments(tmp_path):
    root = write_cpp_project(tmp_path)

    calls = [
        candidate.call for candidate in suggest_functions(root, "the price after a coupon, and the discount")
    ]

    assert "pricing:price" in calls
    assert "pricing:shop::discount" in calls
