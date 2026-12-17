"""Drafting for Kotlin parameters: a type the kit does not map is drafted as TODO, never left out, and an
extension function's receiver is drafted first, under the name the compiled method gives it."""

import pytest

from spec_ledger.setup import draft_binding


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "spec-ledger.yaml").write_text("specs: [spec.md]\nsource_roots: [src]\n", encoding="utf-8")
    (tmp_path / "spec.md").write_text("# Text\n", encoding="utf-8")
    return tmp_path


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
def test_draft_binding_unmapped_parameter_type_is_todo_in_its_place(project, written_type):
    source = f"fun <T> size(first: Int, value: {written_type}, last: Boolean): Int = 0\n"
    (project / "src" / "Text.kt").write_text(source, encoding="utf-8")

    draft = draft_binding(project, "TextKt:size")

    assert "    first: { type: int }\n    value: { type: TODO }\n    last: { type: bool }\n" in draft


def test_draft_binding_nullable_return_is_todo(project):
    (project / "src" / "Text.kt").write_text("fun find(key: String): String? = null\n", encoding="utf-8")

    draft = draft_binding(project, "TextKt:find")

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
def test_draft_binding_extension_function_receiver_is_the_first_input(project, declaration, drafted_type):
    (project / "src" / "Text.kt").write_text(f"{declaration}\n", encoding="utf-8")

    draft = draft_binding(project, "TextKt:shout")

    assert f"min, max, values\n    $this$shout: {drafted_type}\n    x: {{ type: int }}\n  outputs:" in draft


def test_draft_binding_extension_function_without_parameters_has_only_the_receiver(project):
    (project / "src" / "Text.kt").write_text("fun Int.twice(): Int = this * 2\n", encoding="utf-8")

    draft = draft_binding(project, "TextKt:twice")

    assert "min, max, values\n    $this$twice: { type: int }\n  outputs:" in draft


def test_draft_binding_function_beside_an_extension_function_has_no_receiver(project):
    source = "fun String.shout(): Int = 1\nfun plain(x: Int): Int = x\n"
    (project / "src" / "Text.kt").write_text(source, encoding="utf-8")

    draft = draft_binding(project, "TextKt:plain")

    assert "min, max, values\n    x: { type: int }\n  outputs:" in draft


def test_draft_binding_private_extension_function_is_not_found(project):
    (project / "src" / "Text.kt").write_text("private fun String.hidden(): Int = 1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="no function hidden"):
        draft_binding(project, "TextKt:hidden")
