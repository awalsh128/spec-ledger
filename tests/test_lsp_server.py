"""How the language server maps an editor's document to a configured spec."""

import asyncio
from pathlib import PurePosixPath
from types import SimpleNamespace
from typing import Any

import pytest
from lsprotocol import types

from spec_ledger.lsp.server import initialized, spec_at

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


class _WatchingClient:
    """Stands in for the server and its editor: takes file watchers and keeps the patterns asked for."""

    def __init__(self):
        watched = SimpleNamespace(dynamic_registration=True)
        self.client_capabilities = SimpleNamespace(
            workspace=SimpleNamespace(did_change_watched_files=watched)
        )
        self.patterns = []

    def client_register_capability(self, params):
        for registration in params.registrations:
            self.patterns += [watcher.glob_pattern for watcher in registration.register_options.watchers]

    def schedule_refresh(self, delay):
        pass


@pytest.mark.parametrize(
    "changed",
    ["src/a.py", "src/a.ts", "src/A.java", "src/A.kt", "src/a.go", "src/a.hpp", "src/a.cc"]
    + ["requirements-dev.txt", "package.json", "app/build.gradle.kts", "go.mod", "lib/CMakeLists.txt"],
)
def test_initialized_asks_the_editor_to_watch_the_code_of_every_kit(changed):
    client: Any = _WatchingClient()

    asyncio.run(initialized(client, types.InitializedParams()))

    assert any(PurePosixPath("/project", changed).match(each) for each in client.patterns)
