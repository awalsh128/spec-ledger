"""Drafting for C++ string parameters: every spelling of std::string is drafted as str, with no TODO left."""

import pytest

from spec_ledger.setup import draft_binding

LEDGER = "specs: [spec.md]\nsource_roots: [src]\nlimits:\n  case_seconds: 2\n  process_seconds: 600\n"


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "spec-ledger.yaml").write_text(LEDGER, encoding="utf-8")
    (tmp_path / "spec.md").write_text("# Text\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    "parameter",
    [
        "std::string s",
        "const std::string s",
        "const std::string& s",
        "const std::string &s",
        "std::string& s",
    ],
    ids=["by-value", "const-by-value", "const-reference", "const-reference-spaced", "mutable-reference"],
)
def test_a_string_parameter_in_any_spelling_is_drafted_as_str(project, parameter):
    (project / "src" / "text.h").write_text(f"#include <string>\nint size({parameter});\n", encoding="utf-8")

    draft = draft_binding(project, "text:size")

    assert "s: { type: str }" in draft
    assert "TODO" not in draft
