"""The binding form: its fields become a binding, and the Clauses view offers and saves it."""

import pytest

from review.test_server import ledger_of
from spec_ledger.review.bindings import binding_from_form, draft_fields, save_binding, suggest_functions
from spec_ledger.spec.ledger import Binding

CLAUSE_TEXT = "Orders of 100 or more ship free."
FEE_CODE = 'def fee(total: int) -> int:\n    """The shipping fee for an order total."""\n    return 0\n'


@pytest.fixture
def unbound(project):
    """The demo ledger with its clause's binding taken away, and code that could be it."""
    path = project / "shipping.ledger.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index("    binding:")] + "invariants: []\n", encoding="utf-8")
    (project / "src").mkdir(exist_ok=True)
    (project / "src" / "shipping.py").write_text(FEE_CODE, encoding="utf-8")
    return project


def test_binding_from_form_reads_inputs_outputs_and_errors():
    form = {
        "call": ["shipping:fee"],
        "in.total.type": ["int"],
        "in.total.min": ["0"],
        "in.total.max": [" 1000 "],
        "in.kind.type": ["enum"],
        "in.kind.values": ["a, b"],
        "in.kind.places": [""],
        "out.0.name": ["fee"],
        "out.0.type": ["int"],
        "errors": ["Bad, Worse"],
    }

    assert binding_from_form(form) == {
        "call": "shipping:fee",
        "inputs": {
            "total": {"type": "int", "min": "0", "max": "1000"},
            "kind": {"type": "enum", "values": ["a", "b"]},
        },
        "outputs": {"fee": {"type": "int"}},
        "errors": ["Bad", "Worse"],
    }


def test_binding_from_form_without_a_call_is_a_missing_field():
    with pytest.raises(KeyError):
        binding_from_form({"in.total.type": ["int"]})


def test_draft_fields_marks_a_type_it_cannot_tell_as_todo(unbound):
    (unbound / "src" / "shipping.py").write_text("def fee(total, kind: Weird):\n    pass\n", encoding="utf-8")

    draft = draft_fields(unbound, "shipping:fee")

    assert draft["inputs"]["total"] == {"type": "TODO"}


def test_save_binding_with_a_todo_type_is_refused(unbound):
    draft = draft_fields(unbound, "shipping:fee")

    with pytest.raises(ValueError, match="type must be one of"):
        save_binding(unbound, "shipping.md", "c1", {**draft, "inputs": {"total": {"type": "TODO"}}})


def test_save_binding_with_a_range_the_type_cannot_hold_is_refused(unbound):
    binding = {
        "call": "shipping:fee",
        "inputs": {"total": {"type": "int", "min": "lots"}},
        "outputs": {"fee": {"type": "int"}},
    }

    with pytest.raises(ValueError, match="domain of total"):
        save_binding(unbound, "shipping.md", "c1", binding)


def test_suggest_functions_matches_on_the_name_and_the_docstring(unbound):
    found = suggest_functions(unbound, CLAUSE_TEXT)

    assert [(each.call, each.summary) for each in found] == [
        ("shipping:fee", "The shipping fee for an order total.")
    ]


def test_suggest_functions_reaches_a_package_function_by_its_dotted_module(unbound):
    (unbound / "src" / "billing").mkdir()
    (unbound / "src" / "billing" / "__init__.py").write_text("def ship_free():\n    pass\n", encoding="utf-8")

    assert "billing:ship_free" in [each.call for each in suggest_functions(unbound, CLAUSE_TEXT)]


def test_suggest_functions_stops_at_the_limit(unbound):
    names = "\n".join(f"def ship_{n}():\n    pass\n" for n in range(9))
    (unbound / "src" / "many.py").write_text(names, encoding="utf-8")

    assert len(suggest_functions(unbound, "ship")) == 5


def test_page_clauses_view_offers_an_editable_form_for_a_clause_with_no_binding(page, unbound):
    status, body = page("/clauses")

    assert status == 200
    assert 'action="/binding/save"' in body and 'name="in.total.max"' in body
    assert "Save binding (unconfirmed)" in body


def test_page_clauses_view_escapes_a_docstring_that_holds_markup(page, unbound):
    (unbound / "src" / "shipping.py").write_text(
        'def fee(total: int) -> int:\n    """<script>x</script> ship"""\n', encoding="utf-8"
    )

    _, body = page("/clauses")

    assert "<script>x" not in body and "&lt;script&gt;" in body


def test_page_save_from_the_form_fields_writes_an_unconfirmed_binding_and_offers_to_confirm(page, unbound):
    fields = {
        "spec": "shipping.md", "clause": "c1", "call": "shipping:fee",
        "in.total.type": "int", "in.total.min": "0", "in.total.max": "500",
        "out.0.name": "fee", "out.0.type": "int", "errors": "",
    }  # fmt: skip

    status, body = page("/binding/save", fields)

    binding = ledger_of(unbound).clauses[0].binding
    assert isinstance(binding, Binding)
    assert (status, binding.inputs["total"].max, binding.confirmed) == (200, "500", None)
    assert "Confirm binding" in body


def test_page_save_that_is_refused_says_nothing_was_written(page, unbound):
    status, body = page("/binding/save", {"spec": "shipping.md", "clause": "c1", "call": "nope"})

    assert status == 400 and "Nothing was written" in body
    assert ledger_of(unbound).clauses[0].binding is None


def test_page_save_is_logged_without_the_binding(page, unbound):
    page(
        "/binding/save",
        {
            "spec": "shipping.md",
            "clause": "c1",
            "call": "shipping:fee",
            "in.total.type": "int",
            "out.0.name": "secretname",
            "out.0.type": "int",
        },
    )

    log = (unbound / ".spec-ledger" / "events.jsonl").read_text(encoding="utf-8")
    assert "binding_saved" in log and "secretname" not in log and "shipping:fee" not in log


def test_save_binding_for_a_module_outside_the_source_roots_is_refused(unbound):
    binding = {"call": "os:system", "inputs": {"c": {"type": "str"}}, "outputs": {"r": {"type": "int"}}}

    with pytest.raises(ValueError, match="no module os"):
        save_binding(unbound, "shipping.md", "c1", binding)


@pytest.mark.parametrize(
    "inputs",
    [{"x": {"type": "decimal", "places": "TODO"}}, {"x": {"type": "list"}}, {"x": {"type": "record"}}],
    ids=["todo-places", "list-without-items", "record-without-fields"],
)
def test_save_binding_with_a_placeholder_or_empty_type_is_refused(unbound, inputs):
    binding = {"call": "shipping:fee", "inputs": inputs, "outputs": {"fee": {"type": "int"}}}

    with pytest.raises(ValueError):
        save_binding(unbound, "shipping.md", "c1", binding)


@pytest.mark.parametrize("names", [("fee", "fee"), ("fee", "")], ids=["duplicate", "blank"])
def test_binding_from_form_refuses_duplicate_or_blank_output_names(names):
    form = {
        "call": ["shipping:fee"],
        "out.0.name": [names[0]],
        "out.0.type": ["int"],
        "out.1.name": [names[1]],
        "out.1.type": ["int"],
    }

    with pytest.raises(ValueError, match="output"):
        binding_from_form(form)


def test_page_save_of_json_nested_too_deeply_is_refused_with_a_reply(page, unbound):
    status, body = page("/binding/save", {"spec": "shipping.md", "clause": "c1", "binding": "[" * 100_000})

    assert status == 400 and "Nothing was written" in body


def test_suggest_functions_skips_a_source_file_that_is_a_link_out_of_the_root(unbound, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "elsewhere.py"
    outside.write_text("def ship_order():\n    pass\n", encoding="utf-8")
    (unbound / "src" / "linked.py").symlink_to(outside)

    assert all(not each.call.startswith("linked:") for each in suggest_functions(unbound, "ship order"))


GO_FEE_CODE = (
    "package rates\n\n// Fee is the shipping fee for an order total.\nfunc Fee(total int) int { return 0 }\n"
)


def test_page_save_from_the_form_fields_of_a_suggested_go_function_writes_it_unconfirmed(page, unbound):
    (unbound / "src" / "shipping.py").unlink()
    (unbound / "src" / "rates").mkdir()
    (unbound / "src" / "rates" / "fee.go").write_text(GO_FEE_CODE, encoding="utf-8")
    _, offered = page("/clauses")
    fields = {
        "spec": "shipping.md", "clause": "c1", "call": "rates:Fee",
        "in.total.type": "int", "in.total.min": "0", "in.total.max": "500",
        "out.0.name": "fee", "out.0.type": "int", "errors": "",
    }  # fmt: skip

    status, _ = page("/binding/save", fields)

    binding = ledger_of(unbound).clauses[0].binding
    assert isinstance(binding, Binding)
    assert "rates:Fee" in offered
    assert (status, binding.call, binding.confirmed) == (200, "rates:Fee", None)
