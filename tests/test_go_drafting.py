"""Go drafting beyond the approved cases: which comments are a function's, and results the kit leaves
alone.
"""

import pytest

from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.signatures import functions_in


def only_function(source):
    (found,) = functions_in(f"package p\n\n{source}".encode(), load_kit(kit_directory("go")))
    return found


def test_functions_in_go_doc_comment_keeps_every_line_and_drops_comments_above_a_gap():
    found = only_function("// Section.\n\n// Price is one.\n// It is two.\nfunc Price() int { return 1 }\n")

    assert found.docstring == "Price is one.\nIt is two."


@pytest.mark.parametrize(
    ("result", "returns"),
    [
        pytest.param("", "", id="none"),
        pytest.param("int", "int", id="one"),
        pytest.param("(int, error)", "int", id="value-and-error"),
        pytest.param("(total int, err error)", "int", id="named-value-and-error"),
        pytest.param("(int, string)", "", id="two-values"),
        pytest.param("(int, string, error)", "", id="two-values-and-error"),
    ],
)
def test_functions_in_go_result_is_read_only_when_it_is_one_value(result, returns):
    found = only_function(f"func Price(x int) {result} {{ panic(x) }}\n")

    assert found.returns == returns


def test_functions_in_go_variadic_parameter_has_no_type_to_draft():
    found = only_function("func Join(sep string, parts ...string) int { return 0 }\n")

    assert [(each.name, each.annotation) for each in found.parameters] == [("sep", "string"), ("parts", "")]
