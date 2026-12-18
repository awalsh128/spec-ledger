"""D-214 PR 2, proposed: function signatures are read with a tree-sitter query that lives in the kit.

Users see the same drafts for Python as before. Two things change and are pinned here: a module that does not
parse is refused with a ValueError naming it, and the query is read from the kit, so a kit's own query decides
what is drafted. Not yet approved: written for owner approval before code.

New public surface these tests pin (module `spec_ledger.signatures`):
  functions_in(source: bytes, kit: Kit) -> list[Signature]   # functions and methods, in source order
  Signature.name, Signature.parameters, Signature.returns, Signature.docstring
  Signature.refusal: why a binding cannot call it, or "" when one can
  Kit.signatures: the kit's query file name, or None (an optional `signatures` field in kit.toml)

A Python method is named `Class.method`. An instance method's parameters start with its constructor's.
"""

import shutil

import pytest

from spec_ledger.kits import KitError, load_kit, python_kit_directory
from spec_ledger.review.bindings import suggest_functions
from spec_ledger.setup import draft_binding
from spec_ledger.signatures import functions_in

SOURCE = '''\
def ship(weight: Decimal, *extras: int, fragile: bool, note=None, **options: str) -> datetime.date:
    """Ships a parcel by weight."""


@cached
def fee(total: float, zone: str) -> Decimal:
    return total


async def fetch(url: str) -> bytes:
    """Async, and drafted like any other function."""


def _private(x: int):
    """Private, so not suggested."""


class Box:
    def method(self, x: int) -> int: ...
'''

SHIP_DRAFT_INPUTS = (
    "  inputs:   # add the domain: min, max, values\n"
    "    weight: { type: decimal, places: TODO }\n"
    "    fragile: { type: bool }\n"
    "    note: { type: TODO }\n"
)


@pytest.fixture
def project(tmp_path):
    """A spec with one source module, shipping.py, under src/."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "shipping.py").write_text(SOURCE, encoding="utf-8")
    (tmp_path / "spec.md").write_text("Shipping costs.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [spec.md]\nsource_roots: [src]\n", encoding="utf-8")
    return tmp_path


def test_draft_binding_lists_positional_then_keyword_only_inputs_in_order(project):
    # SOURCE's ship has positional weight; fragile and note come after *extras, so they are keyword-only.

    # Act
    draft = draft_binding(project, "shipping:ship")

    # Assert
    assert SHIP_DRAFT_INPUTS in draft


def test_draft_binding_leaves_out_var_positional_and_var_keyword_parameters(project):
    # Arrange: *extras and **options are not inputs.

    # Act
    draft = draft_binding(project, "shipping:ship")

    # Assert
    assert "extras" not in draft
    assert "options" not in draft


def test_draft_binding_takes_the_last_dotted_part_of_a_return_annotation(project):
    # Arrange: -> datetime.date is written as date.

    # Act
    draft = draft_binding(project, "shipping:ship")

    # Assert
    assert "    result: { type: date }" in draft


def test_draft_binding_reads_a_decorated_function(project):
    # Arrange: fee is decorated with @cached.

    # Act
    draft = draft_binding(project, "shipping:fee")

    # Assert
    assert "    total: { type: float, places: TODO }\n    zone: { type: str }\n" in draft


def test_draft_binding_reads_an_async_function_like_a_plain_one(project):
    # Arrange: fetch is an async def.

    # Act
    draft = draft_binding(project, "shipping:fetch")

    # Assert
    assert "  call: shipping:fetch\n" in draft
    assert "    url: { type: str }\n" in draft


def test_draft_binding_refuses_a_method_named_without_its_class_as_not_found(project):
    # Arrange: method is inside the class Box, so its name is Box.method.

    # Act
    with pytest.raises(ValueError) as raised:
        draft_binding(project, "shipping:method")

    # Assert
    assert "no function" in str(raised.value)


def test_draft_binding_refuses_a_module_that_does_not_parse_and_names_it(project):
    # Arrange
    (project / "src" / "broken.py").write_text("def (:\n", encoding="utf-8")

    # Act
    with pytest.raises(ValueError) as raised:
        draft_binding(project, "broken:anything")

    # Assert
    assert "broken.py" in str(raised.value) and "does not parse" in str(raised.value)


def test_suggest_functions_skips_a_module_that_does_not_parse(project):
    # Arrange
    (project / "src" / "broken.py").write_text("def (:\n", encoding="utf-8")

    # Act
    found = suggest_functions(project, "Ships a parcel by weight.")

    # Assert
    assert found and all(not each.call.startswith("broken:") for each in found)


def test_functions_in_returns_functions_and_methods_in_source_order(project):
    # Arrange
    kit = load_kit(python_kit_directory())

    # Act
    found = functions_in(SOURCE.encode(), kit)

    # Assert
    assert [each.name for each in found] == ["ship", "fee", "fetch", "_private", "Box.method"]


def test_functions_in_reads_the_query_from_the_kit_so_a_query_matching_nothing_finds_nothing(tmp_path):
    # Arrange: a copy of the Python kit whose query matches only classes.
    kit_dir = tmp_path / "python"
    shutil.copytree(python_kit_directory(), kit_dir, ignore=shutil.ignore_patterns("adapter.py"))
    (kit_dir / "signatures.scm").write_text("(module (class_definition) @class)\n", encoding="utf-8")
    kit = load_kit(kit_dir)

    # Act
    found = functions_in(SOURCE.encode(), kit)

    # Assert
    assert found == []


def test_functions_in_for_a_kit_without_a_signature_query_is_an_error(tmp_path):
    # Arrange: a kit that declares no signatures field.
    kit_dir = tmp_path / "bare"
    kit_dir.mkdir()
    (kit_dir / "kit.toml").write_text(
        'name = "bare"\nextensions = [".py"]\nsource_roots = []\n'
        'build = "true"\nrun = "true"\nartefact = "/out"\n',
        encoding="utf-8",
    )
    kit = load_kit(kit_dir)

    # Act
    with pytest.raises(KitError) as raised:
        functions_in(SOURCE.encode(), kit)

    # Assert
    assert "signatures" in str(raised.value)


METHODS = '''\
from dataclasses import dataclass
from typing import ClassVar


class Discount:
    """Takes a percentage off."""

    def __init__(self, percent: int, client: Client = None):
        self.percent = percent

    def apply(self, subtotal: Decimal) -> Decimal:
        """The subtotal after the gold discount."""

    async def apply_later(self, subtotal: Decimal) -> Decimal: ...

    @classmethod
    def named(cls, name: str) -> int: ...

    @staticmethod
    def rounded(amount: float) -> int: ...

    @property
    def shown(self) -> str:
        """The gold discount as shown."""

    def clash(self, percent: int) -> int: ...

    def _hidden(self, subtotal: Decimal) -> Decimal:
        """The hidden gold discount."""


@dataclass
class Rate:
    scale: ClassVar[int] = 100
    percent: int
    zone: str = "all"

    def of(self, amount: int) -> int: ...


class Plain:
    def double(self, n: int) -> int: ...


class Loose:
    def __init__(self, *parts): ...

    def double(self, n: int) -> int: ...


class Open:
    def __init__(self, **options): ...

    def double(self, n: int) -> int: ...


class Derived(Discount):
    def twice(self, n: int) -> int: ...


class _Internal:
    def gold(self, n: int) -> int:
        """The internal gold discount."""
'''


@pytest.fixture
def methods(project):
    """The project with a second module, methods.py, that holds classes."""
    (project / "src" / "methods.py").write_text(METHODS, encoding="utf-8")
    return project


APPLY_INPUTS = (
    "    percent: { type: int }\n"
    "    client: { type: TODO }\n"
    "    subtotal: { type: decimal, places: TODO }\n"
)


@pytest.mark.parametrize(
    ("call", "inputs"),
    [
        pytest.param("Discount.apply", APPLY_INPUTS, id="constructor-inputs-first"),
        pytest.param("Discount.apply_later", APPLY_INPUTS, id="async-method"),
        pytest.param("Discount.named", "    name: { type: str }\n", id="classmethod"),
        pytest.param("Discount.rounded", "    amount: { type: float, places: TODO }\n", id="staticmethod"),
        pytest.param(
            "Rate.of",
            "    percent: { type: int }\n    zone: { type: str }\n    amount: { type: int }\n",
            id="dataclass-fields",
        ),
        pytest.param("Plain.double", "    n: { type: int }\n", id="no-constructor"),
    ],
)
def test_draft_binding_lists_exactly_the_inputs_a_method_needs(methods, call, inputs):
    # Act
    draft = draft_binding(methods, f"methods:{call}")

    # Assert
    assert f"  call: methods:{call}\n" in draft
    assert f"min, max, values\n{inputs}  outputs:\n" in draft


@pytest.mark.parametrize(
    ("call", "reason"),
    [
        pytest.param("Discount.shown", "property", id="property"),
        pytest.param("Discount.clash", "percent", id="name-in-constructor-and-method"),
        pytest.param("Loose.double", "*parts", id="constructor-args"),
        pytest.param("Open.double", "**options", id="constructor-kwargs"),
        pytest.param("Derived.twice", "Derived", id="constructor-not-in-the-class"),
    ],
)
def test_draft_binding_refuses_a_method_it_cannot_draft_and_says_why(methods, call, reason):
    # Act
    with pytest.raises(ValueError) as raised:
        draft_binding(methods, f"methods:{call}")

    # Assert
    assert reason in str(raised.value)
    assert "no function" not in str(raised.value)


def test_suggest_functions_offers_public_methods_by_class_and_leaves_out_the_rest(methods):
    # Arrange: apply, shown (a property), _hidden and _Internal.gold all mention the gold discount.

    # Act
    found = suggest_functions(methods, "Gold discount.")

    # Assert
    calls = [each.call for each in found]
    assert "methods:Discount.apply" in calls
    assert not {"methods:Discount.shown", "methods:Discount._hidden", "methods:_Internal.gold"} & set(calls)
