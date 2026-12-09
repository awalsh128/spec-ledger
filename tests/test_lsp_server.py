"""How the language server maps an editor's document to a configured spec."""

import pytest

from spec_ledger.lsp.server import spec_at

CONFIG = "specs: [pricing.md, specs/a b.md]\nsource_roots: [src]\n"


@pytest.fixture
def root(tmp_path):
    (tmp_path / "spec-ledger.yaml").write_text(CONFIG, encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "specs").mkdir()
    for spec in ("pricing.md", "specs/a b.md", "notes.md"):
        (tmp_path / spec).write_text("# Spec\n", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("relative", "expected"),
    [("pricing.md", "pricing.md"), ("specs/a%20b.md", "specs/a b.md"), ("notes.md", None)],
    ids=["configured", "percent-encoded", "not-configured"],
)
def test_spec_at_file_in_the_project_is_named_as_the_configuration_names_it(root, relative, expected):
    uri = f"{root.as_uri()}/{relative}"

    spec = spec_at(root, uri)

    assert spec == expected


def test_spec_at_file_outside_the_project_is_none(root, tmp_path_factory):
    outside = tmp_path_factory.mktemp("elsewhere") / "pricing.md"

    spec = spec_at(root, outside.as_uri())

    assert spec is None


def test_spec_at_unsaved_document_is_none(root):
    spec = spec_at(root, "untitled:Untitled-1")

    assert spec is None


def test_spec_at_no_workspace_is_none(root):
    spec = spec_at(None, (root / "pricing.md").as_uri())

    assert spec is None


def test_spec_at_project_without_a_readable_configuration_is_none(tmp_path):
    spec = spec_at(tmp_path, (tmp_path / "pricing.md").as_uri())

    assert spec is None
