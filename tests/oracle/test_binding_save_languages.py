"""The review page's Save takes a binding in every language a kit ships for, not only Python.

What keeps a forged request out does not change: the call's module must be source the project holds under a
configured source root (for Go, a folder of source files), and the call must have the form of a name. Saving
still writes the binding unconfirmed, so nothing runs against it until the person confirms it.

Public surface these tests pin (module `spec_ledger.review.bindings`):
  save_binding(root, spec, clause, binding: dict) -> None   # raises ValueError, writing nothing
  POST /binding/save, fields: spec, clause, binding (JSON text)
"""

import pytest
from projects import Project
from test_binding_form import FORM, page_form, unbound
from test_confirmations import post, server  # noqa: F401  (the page fixture and form helper)

from spec_ledger.review.bindings import save_binding
from spec_ledger.spec.ledger import load_ledger

GO_FILE = "src/internal/rates/rates.go"
CPP_FILE = "src/lib/price.h"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def with_source(project, *files, source_roots="[src]"):
    """The demo clause with no binding, and empty source files at these paths under the project."""
    unbound(project)
    (project.root / "spec-ledger.yaml").write_text(
        f"specs: [pricing.md]\nsource_roots: {source_roots}\n", encoding="utf-8"
    )
    for name in files:
        (project.root / name).parent.mkdir(parents=True, exist_ok=True)
        (project.root / name).touch()


def saved_binding(project):
    return load_ledger(project.ledger).clauses[0].binding


# --- every language's own way of naming a function ------------------------------------------------


@pytest.mark.parametrize(
    ("file", "source_roots", "call"),
    [
        pytest.param("src/billing.ts", "[src]", "billing:price", id="typescript"),
        pytest.param("src/com/example/Pricing.java", "[src]", "com.example.Pricing:price", id="java"),
        pytest.param("src/com/example/Discount.kt", "[src]", "com.example.DiscountKt:price", id="kotlin-file"),
        pytest.param(CPP_FILE, "[src]", "lib/price:price", id="cpp"),
        pytest.param(CPP_FILE, "[src]", "lib/price:shop::price", id="cpp-namespace"),
        pytest.param(CPP_FILE, "[src]", "lib/price:shop::tax::price", id="cpp-nested-namespace"),
        pytest.param(GO_FILE, "[src]", "internal/rates:Price", id="go"),
        pytest.param("price.go", "[.]", ".:Price", id="go-package-at-the-source-root"),
        pytest.param("src/my-lib/rates.go", "[src]", "my-lib:Price", id="go-folder-with-a-hyphen"),
        pytest.param("lib/billing.ts", "[src, lib]", "billing:price", id="second-source-root"),
    ],
)
def test_save_binding_for_a_function_in_any_kits_language_writes_it_unconfirmed(
    project, file, source_roots, call
):
    with_source(project, file, source_roots=source_roots)

    save_binding(project.root, "pricing.md", "c1", {**FORM, "call": call})

    binding = saved_binding(project)
    assert binding.call == call
    assert binding.confirmed is None


def test_page_save_with_the_token_writes_a_go_binding_unconfirmed(project, server):  # noqa: F811
    with_source(project, GO_FILE)
    fields = page_form({**FORM, "call": "internal/rates:Price"})

    status = post(server, "/binding/save", fields, token=server.token)

    assert status == 200
    assert saved_binding(project).call == "internal/rates:Price"
    assert saved_binding(project).confirmed is None


# --- a module the project does not hold -----------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "call"),
    [
        pytest.param(GO_FILE, "internal/missing:Price", id="no-such-folder"),
        pytest.param("src/internal/rates/notes.txt", "internal/rates:Price", id="folder-without-source"),
        pytest.param("src/notes.txt", "notes:price", id="file-no-kit-reads"),
        pytest.param("src/rates/rates_test.go", "rates:Price", id="go-folder-of-tests-only"),
        pytest.param("src/vendor/lib/lib.go", "vendor/lib:Price", id="go-vendored-package"),
        pytest.param("outside/rates.go", "outside:Price", id="go-folder-beside-the-source-root"),
        pytest.param("outside/rates.go", "../outside:Price", id="go-folder-above-the-source-root"),
        pytest.param("outside/price.h", "../outside/price:price", id="cpp-header-above-the-source-root"),
        pytest.param(GO_FILE, "internal/../internal/rates:Price", id="path-with-dots"),
        pytest.param(GO_FILE, "./internal/rates:Price", id="path-from-here"),
        pytest.param(GO_FILE, "internal//rates:Price", id="empty-folder-name"),
        pytest.param(GO_FILE, "internal/rates/:Price", id="trailing-slash"),
        pytest.param(GO_FILE, ":Price", id="no-module"),
    ],
)
def test_save_binding_for_a_module_the_source_roots_do_not_hold_is_refused(project, file, call):
    with_source(project, file)
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c1", {**FORM, "call": call})

    assert project.ledger.read_bytes() == before


def test_save_binding_for_a_module_named_by_its_full_path_is_refused(project):
    with_source(project, "outside/rates.go")
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c1", {**FORM, "call": f"{project.root}/outside:Price"})

    assert project.ledger.read_bytes() == before


@pytest.mark.parametrize(
    ("link", "target", "call"),
    [
        pytest.param("src/linked", "outside", "linked:Price", id="go-folder"),
        pytest.param("src/linked.ts", "outside/pricing.ts", "linked:price", id="typescript-file"),
    ],
)
def test_save_binding_for_a_module_linked_from_outside_the_source_root_is_refused(
    project, link, target, call
):
    with_source(project, "outside/rates.go", "outside/pricing.ts")
    (project.root / link).symlink_to(project.root / target)
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c1", {**FORM, "call": call})

    assert project.ledger.read_bytes() == before


# --- a call that is not a name --------------------------------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        pytest.param("internal/rates:", id="no-function"),
        pytest.param("internal/rates:Price()", id="call-brackets"),
        pytest.param("internal/rates:Price;Exit", id="second-statement"),
        pytest.param("internal/rates:Pri ce", id="space"),
        pytest.param('internal/rates:Price"', id="quote"),
        pytest.param("internal/rates:Price\n", id="line-break"),
        pytest.param("lib/price:shop::", id="namespace-without-a-function"),
        pytest.param("lib/price:::price", id="function-without-a-namespace"),
        pytest.param("lib/price:shop:price", id="single-colon-namespace"),
        pytest.param("lib/price:shop::tax:::price", id="three-colons"),
    ],
)
def test_save_binding_with_a_function_that_is_not_a_name_is_refused(project, call):
    with_source(project, GO_FILE, CPP_FILE)
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c1", {**FORM, "call": call})

    assert project.ledger.read_bytes() == before
