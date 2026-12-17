"""The Go kit, for drafting and suggestions.

A binding names the package by its folder under a source root, then an exported top-level function after the
colon: `pricing:Price` is `func Price` in any file of `pricing/`, and `internal/rates:Doubled` is in
`internal/rates/`. The package in the source root itself is `.`, as in `.:Version`. Methods, generic functions
and unexported functions are not drafted, because a binding cannot call them. Test files and `vendor/` are not
read.

These tests read sources only and need no Docker. The check path, which compiles and runs the Go code in the
pinned `golang` image, is in test_go_check.py.

Approved by the owner. Changes need the owner's approval.
"""

import pytest

from spec_ledger.kits import SHIPPED_KITS, kit_directory, kit_for_module, load_kit
from spec_ledger.review.bindings import suggest_functions
from spec_ledger.setup import draft_binding
from spec_ledger.signatures import functions_in

GO_IMAGE_DIGEST = "golang@sha256:d4287285014a0f2664e06158c254c19ac707abbdc2120e66cf6a5b6b6d29ed8f"

PRICING_GO = """\
package pricing

import (
	"math/big"
	"time"
)

type Cart struct{}

// Price is the price after a coupon.
// It is never rounded.
func Price(subtotal, coupon int, member bool) int { return subtotal - coupon }

// Total adds the tax, or says why it cannot.
func Total(net *big.Rat, label string) (*big.Rat, error) { return net, nil }

func Tags(tags []string, note *string, rates []big.Rat) []string { return tags }

func Due(from time.Time) time.Time { return from }

func (c Cart) Size(scale int) int { return scale }

func First[T any](items []T) T { return items[0] }

func hidden(x int) int { return x }
"""

PRICING_TEST_GO = """\
package pricing

// TestingPrice is a helper for the price after a coupon.
func TestingPrice(x int) int { return x }
"""

RATES_GO = """\
package rates

// Doubled is twice the amount.
func Doubled(amount int) int { return 2 * amount }
"""

VERSION_GO = """\
package shop

func Version() string { return "1" }
"""

VENDORED_GO = """\
package lib

// Price is the price after a coupon, in a dependency.
func Price(x int) int { return x }
"""


def write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def project(tmp_path):
    """A Go module whose source root is the project folder, with a package at the top, one in a folder, one
    under internal/ and a vendored dependency."""
    write(tmp_path, "go.mod", "module example.com/shop\n\ngo 1.24\n")
    write(tmp_path, "version.go", VERSION_GO)
    write(tmp_path, "pricing/pricing.go", PRICING_GO)
    write(tmp_path, "pricing/pricing_test.go", PRICING_TEST_GO)
    write(tmp_path, "internal/rates/rates.go", RATES_GO)
    write(tmp_path, "vendor/example.org/lib/lib.go", VENDORED_GO)
    write(tmp_path, "spec.md", "Pricing.\n")
    write(tmp_path, "spec-ledger.yaml", "specs: [spec.md]\nsource_roots: [.]\n")
    return tmp_path


# --- the kit ------------------------------------------------------------------------------------------------


def test_go_kit_is_shipped_and_names_its_grammar_and_query():
    kit = load_kit(kit_directory("go"))

    assert "go" in SHIPPED_KITS
    assert (kit.name, kit.extensions) == ("go", (".go",))
    assert kit.grammar == "tree_sitter_go"
    assert kit.signatures == "signatures.scm"


def test_go_kit_pins_its_image_by_digest():
    assert load_kit(kit_directory("go")).image == GO_IMAGE_DIGEST


@pytest.mark.parametrize("module", ["pricing", "internal/rates", "."])
def test_a_folder_of_go_files_belongs_to_the_go_kit(project, module):
    assert kit_for_module(project, ["."], module).name == "go"


# --- drafting -----------------------------------------------------------------------------------------------


def test_only_exported_plain_functions_are_read():
    # Arrange: Size is a method, First is generic and hidden is not exported.
    kit = load_kit(kit_directory("go"))

    # Act
    names = [each.name for each in functions_in(PRICING_GO.encode(), kit)]

    # Assert
    assert names == ["Price", "Total", "Tags", "Due"]


def test_parameters_that_share_a_type_are_each_an_input(project):
    draft = draft_binding(project, "pricing:Price")

    assert "call: pricing:Price\n" in draft
    assert (
        "    subtotal: { type: int }\n    coupon: { type: int }\n    member: { type: bool }\n"
        "  outputs:\n    result: { type: int }"
    ) in draft


def test_a_result_with_an_error_is_drafted_as_the_value_alone(project):
    draft = draft_binding(project, "pricing:Total")

    assert "    net: { type: decimal, places: TODO }\n    label: { type: str }\n" in draft
    assert "    result: { type: decimal, places: TODO }" in draft


def test_slices_are_lists_and_pointers_are_optional(project):
    draft = draft_binding(project, "pricing:Tags")

    assert "    tags: { type: list, items: { type: str } }\n" in draft
    assert "    note: { type: optional, of: { type: str } }\n" in draft


def test_a_slice_of_a_package_type_is_not_drafted_as_its_item(project):
    # []big.Rat is a list. Reading only the part after the dot would draft it as one decimal.
    draft = draft_binding(project, "pricing:Tags")

    assert "    rates: { type: TODO }\n" in draft


def test_a_time_is_left_for_the_person_because_it_may_be_a_date_or_a_datetime(project):
    draft = draft_binding(project, "pricing:Due")

    assert "    from: { type: TODO }\n" in draft


@pytest.mark.parametrize("call", ["internal/rates:Doubled", ".:Version"])
def test_a_nested_package_and_the_top_package_are_drafted_by_their_folder(project, call):
    assert f"call: {call}\n" in draft_binding(project, call)


@pytest.mark.parametrize("name", ["Size", "First", "hidden", "TestingPrice"])
def test_a_function_a_binding_cannot_call_is_not_drafted(project, name):
    with pytest.raises(ValueError, match=f"no function {name}"):
        draft_binding(project, f"pricing:{name}")


def test_suggestions_name_the_package_folder_and_skip_tests_and_vendor(project):
    calls = [each.call for each in suggest_functions(project, "the price after a coupon")]

    assert "pricing:Price" in calls
    assert not any("TestingPrice" in call or call.startswith("vendor") for call in calls)


def test_a_suggestion_shows_the_first_line_of_a_doc_comment(project):
    candidates = suggest_functions(project, "the price after a coupon")

    summary = next(each.summary for each in candidates if each.call == "pricing:Price")
    assert summary == "Price is the price after a coupon."
