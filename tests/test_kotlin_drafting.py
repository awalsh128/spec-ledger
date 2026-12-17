"""Drafting for Kotlin parameters: a type the kit does not map is drafted as TODO, never left out."""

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
