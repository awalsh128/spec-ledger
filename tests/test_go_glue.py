"""The Go glue: the table the core writes for a check's bindings, and the refusals that keep a binding from
calling anything. The compiler is not run here: test_go_check.py does that in the pinned image."""

import pytest

from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.runners.glue import generate
from spec_ledger.runners.runner import CannotStart
from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import ValueType

PRICING = """\
package pricing

import "errors"

var ErrExpired = errors.New("expired")

var (
	ErrUsed = errors.New("used")
)

type LimitError struct{}

func Price(subtotal, coupon int) (int, error) { return subtotal - coupon, nil }

func Same[T any](x T) T { return x }
"""


def write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def project(tmp_path):
    write(tmp_path, "go.mod", "module example.com/shop\n\ngo 1.24\n")
    write(tmp_path, "pricing/pricing.go", PRICING)
    return tmp_path


def binding(call, *inputs, errors=()):
    return Binding(
        call=call,
        inputs={name: ValueType("int") for name in inputs},
        outputs={"out": ValueType("int")},
        errors=errors,
        confirmed=None,
    )


def source_for(project, *bindings, roots=(".",)):
    glue = generate(load_kit(kit_directory("go")), project, list(roots), bindings)
    assert glue is not None
    return glue.source


def test_generate_callable_binding_lists_parameters_in_the_functions_order(project):
    source = source_for(project, binding("pricing:Price", "coupon", "subtotal"))

    assert 'import p0 "example.com/shop/pricing"' in source
    assert 'function: p0.Price, parameters: []string{"subtotal", "coupon"}' in source


def test_generate_source_root_in_a_folder_puts_it_in_the_import_path(tmp_path):
    write(tmp_path, "go.mod", 'module "example.com/shop"\n')
    write(tmp_path, "src/pricing/pricing.go", PRICING)

    source = source_for(tmp_path, binding("pricing:Price", "subtotal", "coupon"), roots=["src"])

    assert 'import p0 "example.com/shop/src/pricing"' in source


def test_generate_listed_errors_links_package_variables_and_leaves_types_by_name(project):
    errors = ("ErrExpired", "ErrUsed", "LimitError")

    source = source_for(project, binding("pricing:Price", "subtotal", "coupon", errors=errors))

    assert '{"ErrExpired", p0.ErrExpired}, {"ErrUsed", p0.ErrUsed}, {"LimitError", nil}' in source


def test_generate_two_bindings_of_one_function_share_their_listed_errors(project):
    # A request does not carry its clause's errors, so either row must know both names.
    source = source_for(
        project,
        binding("pricing:Price", "subtotal", "coupon", errors=("ErrExpired",)),
        binding("pricing:Price", "subtotal", "coupon", errors=("ErrUsed",)),
    )

    assert source.count('{{"ErrExpired", p0.ErrExpired}, {"ErrUsed", p0.ErrUsed}}') == 2


@pytest.mark.parametrize(
    ("call", "inputs", "reason"),
    [
        pytest.param("pricing:Cart.Size", ["x"], "is a method", id="method"),
        pytest.param("pricing:price", ["x"], "is not exported", id="unexported"),
        pytest.param("pricing:Same", ["x"], "is generic", id="generic"),
        pytest.param("pricing:Absent", ["x"], "no function Absent", id="missing-function"),
        pytest.param("absent:Price", ["x"], "no package absent", id="missing-package"),
        pytest.param("../shop/pricing:Price", ["x"], "no package ../shop/pricing", id="outside-the-root"),
        pytest.param("pricing:Price", ["subtotal"], "(subtotal) are not the parameters", id="other-inputs"),
        pytest.param("tool:Run", ["x"], "package main", id="package-main"),
        pytest.param("deep/internal/x:Run", ["x"], "nested internal", id="nested-internal"),
        pytest.param("broken:Run", ["x"], "broken.go does not parse", id="does-not-parse"),
        pytest.param("split:Run", ["x"], "different parameter names", id="names-differ-by-system"),
    ],
)
def test_generate_binding_that_cannot_be_called_gives_its_reason_and_imports_nothing(
    project, call, inputs, reason
):
    write(project, "tool/main.go", "package main\n\nfunc Run(x int) int { return x }\n")
    write(project, "deep/internal/x/x.go", "package x\n\nfunc Run(x int) int { return x }\n")
    write(project, "broken/broken.go", "package broken\n\nfunc Run( {\n")
    write(project, "split/run_linux.go", "package split\n\nfunc Run(x int) int { return x }\n")
    write(project, "split/run_windows.go", "package split\n\nfunc Run(y int) int { return y }\n")

    source = source_for(project, binding(call, *inputs))

    assert reason in source
    assert "import" not in source.partition("var entries")[0]


def test_generate_refused_binding_leaves_the_others_callable(project):
    source = source_for(project, binding("pricing:Same", "x"), binding("pricing:Price", "subtotal", "coupon"))

    assert "refusal:" in source and "function: p0.Price" in source


@pytest.mark.parametrize(
    ("go_mod", "reason"),
    [
        pytest.param(None, "no go.mod", id="missing"),
        pytest.param("go 1.24\n", "no module line", id="no-module"),
    ],
)
def test_generate_project_that_is_not_a_module_cannot_start(project, go_mod, reason):
    (project / "go.mod").unlink()
    if go_mod is not None:
        write(project, "go.mod", go_mod)

    with pytest.raises(CannotStart, match=reason):
        source_for(project, binding("pricing:Price", "subtotal", "coupon"))
