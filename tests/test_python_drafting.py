"""Drafting for Python methods: the ways a class can be written that the oracle's drafting tests leave
open.
"""

import pytest

from spec_ledger.setup import draft_binding


@pytest.fixture
def draft(tmp_path):
    """Drafts `shop:<name>` from the source given."""
    (tmp_path / "src").mkdir()
    (tmp_path / "spec-ledger.yaml").write_text("specs: [spec.md]\nsource_roots: [src]\n", encoding="utf-8")
    (tmp_path / "spec.md").write_text("# Text\n", encoding="utf-8")

    def make(source, name):
        (tmp_path / "src" / "shop.py").write_text(source, encoding="utf-8")
        return draft_binding(tmp_path, f"shop:{name}")

    return make


CART_BODY = "    def size(self, n: int) -> int: ...\n"


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            f"class Cart(Base):\n    def __init__(self, held: str): ...\n{CART_BODY}", id="base-class"
        ),
        pytest.param(
            f"@dataclass\nclass Cart(object):\n    held: str\n{CART_BODY}", id="dataclass-based-on-object"
        ),
        pytest.param(
            f"@final\nclass Cart:\n    def __init__(self, held: str): ...\n{CART_BODY}", id="decorated"
        ),
        pytest.param(
            f"class Cart:\n    @inject\n    def __init__(self, held: str): ...\n{CART_BODY}",
            id="decorated-constructor",
        ),
        pytest.param(
            f"class Cart:\n    def __init__(self, /, held: str): ...\n{CART_BODY}", id="only-self-by-position"
        ),
        pytest.param(
            f"@dataclasses.dataclass(frozen=True)\nclass Cart:\n    held: str\n{CART_BODY}", id="dataclass"
        ),
        pytest.param(
            "@dataclass\nclass Cart:\n    held: str\n    _: KW_ONLY\n"
            f"    seen: int = field(init=False)\n{CART_BODY}",
            id="dataclass-fields-that-are-not-inputs",
        ),
    ],
)
def test_draft_binding_method_takes_the_constructors_input_however_the_class_is_written(draft, source):
    drafted = draft(source, "Cart.size")

    assert "values\n    held: { type: str }\n    n: { type: int }\n  outputs:" in drafted


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        pytest.param(
            f"@attrs.define\nclass Cart:\n    held: str\n{CART_BODY}",
            "no constructor of its own",
            id="other-decorator",
        ),
        pytest.param(
            f"@dataclass(init=False)\nclass Cart:\n    held: str\n{CART_BODY}",
            "no constructor of its own",
            id="dataclass-without-init",
        ),
        pytest.param(
            f"class Cart:\n    def __new__(cls, held: str): ...\n{CART_BODY}",
            "no constructor of its own",
            id="new",
        ),
        pytest.param(
            f"class Cart:\n    def __init__(self, *held: str): ...\n{CART_BODY}", "*held", id="typed-args"
        ),
        pytest.param(
            f"class Cart:\n    def __init__(self, held, /): ...\n{CART_BODY}",
            "needs held by position",
            id="constructor-by-position",
        ),
        pytest.param(
            "class Cart:\n    def size(self, n, /): ...\n", "needs n by position", id="method-by-position"
        ),
        pytest.param(
            "class Cart:\n    @functools.cached_property\n    def size(self): ...\n",
            "property",
            id="cached-property",
        ),
    ],
)
def test_draft_binding_method_whose_inputs_are_not_known_is_refused_with_the_reason(draft, source, reason):
    with pytest.raises(ValueError) as raised:
        draft(source, "Cart.size")

    assert reason in str(raised.value)


@pytest.mark.parametrize(
    "name", ["Cart.__init__", "Inner.size", "Cart.Inner.size"], ids=["constructor", "nested", "nested-path"]
)
def test_draft_binding_constructor_or_nested_class_method_is_not_found(draft, name):
    source = "class Cart:\n    def __init__(self): ...\n    class Inner:\n        def size(self): ...\n"

    with pytest.raises(ValueError, match="no function"):
        draft(source, name)


def test_draft_binding_plain_function_beside_a_class_has_no_constructor_inputs(draft):
    source = "class Cart:\n    def __init__(self, held: str): ...\n\n\ndef size(n: int) -> int: ...\n"

    drafted = draft(source, "size")

    assert "values\n    n: { type: int }\n  outputs:" in drafted
