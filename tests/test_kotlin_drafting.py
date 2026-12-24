"""Drafting for Kotlin parameters: a type the kit does not map is drafted as TODO, never left out, and an
extension function's receiver is drafted first, under the name the compiled method gives it."""

import pytest

from support import draft_from


@pytest.mark.parametrize(
    "written_type",
    ["String?", "List<String>?", "(Int) -> Int", "((Int) -> Int)?", "(String)", "T & Any"],
    ids=[
        "nullable",
        "nullable-list",
        "function",
        "nullable-function",
        "parenthesised",
        "definitely-non-null",
    ],
)
def test_draft_binding_unmapped_parameter_type_is_todo_in_its_place(tmp_path, written_type):
    source = f"fun <T> size(first: Int, value: {written_type}, last: Boolean): Int = 0\n"

    draft = draft_from(tmp_path, "Text.kt", source, "TextKt:size")

    assert "    first: { type: int }\n    value: { type: TODO }\n    last: { type: bool }\n" in draft


def test_draft_binding_nullable_return_is_todo(tmp_path):
    source = "fun find(key: String): String? = null\n"

    draft = draft_from(tmp_path, "Text.kt", source, "TextKt:find")

    assert "    key: { type: str }\n" in draft
    assert "    result: { type: TODO }" in draft


@pytest.mark.parametrize(
    ("declaration", "drafted_type"),
    [
        ("fun String.shout(x: Int): Int = x", "{ type: str }"),
        ("/** Shouts. */\nfun String.shout(x: Int): Int = x", "{ type: str }"),
        ("public fun String.shout(x: Int): Int = x", "{ type: str }"),
        ("fun java.time.LocalDate.shout(x: Int): Int = x", "{ type: date }"),
        ("fun String?.shout(x: Int): Int = x", "{ type: TODO }"),
        ("fun <T> List<T>.shout(x: Int): Int = x", "{ type: TODO }"),
        ("fun ((Int) -> Int).shout(x: Int): Int = x", "{ type: TODO }"),
    ],
    ids=["plain", "with-kdoc", "with-modifier", "qualified", "nullable", "generic", "function-type"],
)
def test_draft_binding_extension_function_receiver_is_the_first_input(tmp_path, declaration, drafted_type):
    source = f"{declaration}\n"

    draft = draft_from(tmp_path, "Text.kt", source, "TextKt:shout")

    assert f"min, max, values\n    $this$shout: {drafted_type}\n    x: {{ type: int }}\n  outputs:" in draft


def test_draft_binding_extension_function_without_parameters_has_only_the_receiver(tmp_path):
    source = "fun Int.twice(): Int = this * 2\n"

    draft = draft_from(tmp_path, "Text.kt", source, "TextKt:twice")

    assert "min, max, values\n    $this$twice: { type: int }\n  outputs:" in draft


def test_draft_binding_function_beside_an_extension_function_has_no_receiver(tmp_path):
    source = "fun String.shout(): Int = 1\nfun plain(x: Int): Int = x\n"

    draft = draft_from(tmp_path, "Text.kt", source, "TextKt:plain")

    assert "min, max, values\n    x: { type: int }\n  outputs:" in draft


def test_draft_binding_private_extension_function_is_not_found(tmp_path):
    source = "private fun String.hidden(): Int = 1\n"

    with pytest.raises(ValueError, match="no function hidden"):
        draft_from(tmp_path, "Text.kt", source, "TextKt:hidden")
