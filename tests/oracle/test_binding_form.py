"""Q-322: what the review page's "accept a clause" and "fill in a binding" may and may not do.

Nothing here becomes trusted by being saved. A clause accepted from a proposal and a binding saved from the form
are both `unchecked` until the person confirms the binding and a check passes. Saving writes no `confirmed`
value, no example and no decision. Suggesting functions reads names and docstrings only.

New public surface these tests pin (module `spec_ledger.review.bindings`):
  save_binding(root, spec, clause, binding: dict) -> None   # raises ValueError, writing nothing
  suggest_functions(root, clause_text) -> list[Candidate]   # "module:function" or "module:Class.method"
  POST /binding/save, fields: spec, clause, binding (JSON text); shows "/" afterwards
"""

import json

import pytest
from conftest import DEMO_EXAMPLE
from projects import SPEC_TEXT, Project, right
from test_confirmations import post, server  # noqa: F401  (the page fixture and form helper)

from spec_ledger.judging.checks import binding_hash
from spec_ledger.review.bindings import save_binding, suggest_functions
from spec_ledger.review.confirm import confirm_binding
from spec_ledger.review.proposals import accept_proposal, proposed
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec

FORM = {
    "call": "pricing:price",
    "inputs": {
        "tier": {"type": "enum", "values": ["standard", "gold"]},
        "subtotal": {"type": "decimal", "places": 2, "min": "0", "max": "10000"},
        "coupon_pct": {"type": "int", "min": "0", "max": "100"},
    },
    "outputs": {"total": {"type": "decimal", "places": 2}, "discount": {"type": "decimal", "places": 2}},
    "errors": ["InvalidCoupon"],
}
WIDER = {**FORM, "inputs": {**FORM["inputs"], "coupon_pct": {"type": "int", "min": "0", "max": "50"}}}
KEPT = "# Kept by hand.\n"
CLAUSE = "    text: Gold members get 10% off.\n"


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def unbound(project, examples=""):
    """The demo clause with no binding yet, as it is just after being accepted."""
    anchor = read_spec(SPEC_TEXT).clauses[0].hash
    tail = f"examples:\n{examples}" if examples else ""
    project.ledger.write_text(
        f"{KEPT}version: 1\nclauses:\n  - id: c1\n{CLAUSE}    anchor: {{ file: pricing.md, headings: [Pricing], hash: {anchor} }}\n{tail}",
        encoding="utf-8",
    )


def with_ledger_missing(project):
    """No ledger file at all, as before the first clause is accepted."""
    project.ledger.unlink()


def runner_calls(runner):
    return len(runner.requests)


# --- accepting a proposed clause -------------------------------------------------------------------


def test_accept_proposal_records_the_clause_with_the_anchor_the_reader_computed(project):
    with_ledger_missing(project)
    block = proposed(project.root, "pricing.md")[0]

    clause_id = accept_proposal(project.root, "pricing.md", block.hash)

    (clause,) = load_ledger(project.ledger).clauses
    assert clause.id == clause_id
    assert clause.anchor.hash == read_spec(SPEC_TEXT).clauses[0].hash
    assert clause.text == block.text


def test_accept_proposal_alone_leaves_the_clause_unchecked_and_runs_nothing(project):
    with_ledger_missing(project)
    accept_proposal(project.root, "pricing.md", proposed(project.root, "pricing.md")[0].hash)
    runner = right()

    status = project.status(runner)

    assert status.headline == "unchecked"
    assert runner_calls(runner) == 0


def test_accept_proposal_writes_no_binding_example_or_decision(project):
    with_ledger_missing(project)
    accept_proposal(project.root, "pricing.md", proposed(project.root, "pricing.md")[0].hash)

    ledger = load_ledger(project.ledger)

    assert (ledger.clauses[0].binding, ledger.examples, ledger.decisions, ledger.invariants) == (None, (), (), ())
    assert not project.failures.exists()


def test_accept_proposal_for_text_that_changed_since_it_was_shown_is_refused(project):
    with_ledger_missing(project)
    shown = proposed(project.root, "pricing.md")[0].hash
    project.spec.write_text("# Pricing\n\nGold members get 15% off.\n", encoding="utf-8")

    with pytest.raises(ValueError):
        accept_proposal(project.root, "pricing.md", shown)

    assert not project.ledger.exists()


def test_page_accept_without_the_token_writes_nothing(project, server):  # noqa: F811
    with_ledger_missing(project)
    digest = proposed(project.root, "pricing.md")[0].hash

    status = post(server, "/accept", {"spec": "pricing.md", "hash": digest})

    assert status == 403
    assert not project.ledger.exists()


# --- filling in a binding --------------------------------------------------------------------------


def test_save_binding_writes_it_unconfirmed(project):
    unbound(project)

    save_binding(project.root, "pricing.md", "c1", FORM)

    binding = load_ledger(project.ledger).clauses[0].binding
    assert binding.call == "pricing:price"
    assert binding.inputs["coupon_pct"].max == "100"
    assert binding.confirmed is None


def test_save_binding_for_a_method_writes_it_unconfirmed(project):
    unbound(project)

    save_binding(project.root, "pricing.md", "c1", {**FORM, "call": "pricing:Discount.price"})

    binding = load_ledger(project.ledger).clauses[0].binding
    assert binding.call == "pricing:Discount.price"
    assert binding.confirmed is None


def test_save_binding_with_an_example_still_runs_nothing_until_confirmed(project):
    unbound(project, DEMO_EXAMPLE)
    save_binding(project.root, "pricing.md", "c1", FORM)
    runner = right()

    status = project.status(runner)

    assert status.headline == "unchecked"
    assert runner_calls(runner) == 0


def test_save_binding_confirmed_on_the_page_is_what_lets_the_example_run(project):
    unbound(project, DEMO_EXAMPLE)
    save_binding(project.root, "pricing.md", "c1", FORM)
    saved = load_ledger(project.ledger).clauses[0].binding

    confirm_binding(project.root, "pricing.md", "c1", binding_hash(saved))
    project.check(right())

    assert project.status(right()).headline == "example_verified"


def test_save_binding_edited_after_it_was_shown_cannot_be_confirmed_by_the_old_hash(project):
    unbound(project)
    save_binding(project.root, "pricing.md", "c1", FORM)
    shown = binding_hash(load_ledger(project.ledger).clauses[0].binding)
    save_binding(project.root, "pricing.md", "c1", WIDER)

    with pytest.raises(ValueError):
        confirm_binding(project.root, "pricing.md", "c1", shown)

    assert load_ledger(project.ledger).clauses[0].binding.confirmed is None


def test_save_binding_replaces_an_unconfirmed_one_so_ranges_stay_editable(project):
    unbound(project)
    save_binding(project.root, "pricing.md", "c1", FORM)

    save_binding(project.root, "pricing.md", "c1", WIDER)

    assert load_ledger(project.ledger).clauses[0].binding.inputs["coupon_pct"].max == "50"


def test_save_binding_never_replaces_a_confirmed_one(project):
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c1", WIDER)

    assert project.ledger.read_bytes() == before


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param({**FORM, "call": "nocolon"}, id="call-without-a-function"),
        pytest.param({**FORM, "call": "pricing:Outer.Inner.price"}, id="call-in-a-nested-class"),
        pytest.param({**FORM, "call": "pricing:Discount."}, id="call-without-a-method"),
        pytest.param({**FORM, "inputs": {"x": {"type": "banana"}}}, id="unknown-type"),
        pytest.param({**FORM, "confirmed": "a" * 64}, id="carries-its-own-confirmation"),
        pytest.param({**FORM, "inputs": {}}, id="no-inputs"),
    ],
)
def test_save_binding_that_would_not_load_is_refused_and_writes_nothing(project, bad):
    unbound(project)
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c1", bad)

    assert project.ledger.read_bytes() == before


def test_save_binding_on_a_clause_that_names_another_clauses_binding_is_refused(project):
    anchor = read_spec(SPEC_TEXT).clauses[0].hash
    project.write(more=f"")
    text = project.ledger.read_text(encoding="utf-8")
    second = f"  - id: c2\n    text: Second.\n    anchor: {{ file: pricing.md, headings: [Pricing], hash: {anchor} }}\n    binding: c1\n"
    project.ledger.write_text(text.replace("examples:", second + "examples:", 1), encoding="utf-8")
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c2", WIDER)

    assert project.ledger.read_bytes() == before


def test_save_binding_for_a_clause_that_is_not_in_the_ledger_is_refused(project):
    unbound(project)
    before = project.ledger.read_bytes()

    with pytest.raises(ValueError):
        save_binding(project.root, "pricing.md", "c9", FORM)

    assert project.ledger.read_bytes() == before


def test_save_binding_changes_nothing_else_in_the_ledger(project):
    unbound(project, DEMO_EXAMPLE)
    before = project.ledger.read_text(encoding="utf-8")

    save_binding(project.root, "pricing.md", "c1", FORM)

    after = project.ledger.read_text(encoding="utf-8")
    assert after.startswith(KEPT) and DEMO_EXAMPLE in after
    assert load_ledger(project.ledger).examples == load_ledger_text(before).examples
    assert not project.failures.exists()


def load_ledger_text(text):
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "x.ledger.yaml"
        path.write_text(text, encoding="utf-8")
        return load_ledger(path)


def page_form(binding):
    return {"spec": "pricing.md", "clause": "c1", "binding": json.dumps(binding)}


def test_page_save_without_the_token_writes_nothing(project, server):  # noqa: F811
    unbound(project)
    before = project.ledger.read_bytes()

    status = post(server, "/binding/save", page_form(FORM))

    assert status == 403
    assert project.ledger.read_bytes() == before


def test_page_save_with_the_token_writes_the_binding_unconfirmed(project, server):  # noqa: F811
    unbound(project)

    status = post(server, "/binding/save", page_form(FORM), token=server.token)

    assert status == 200
    assert load_ledger(project.ledger).clauses[0].binding.confirmed is None


def test_page_save_cannot_smuggle_in_a_confirmation(project, server):  # noqa: F811
    unbound(project)
    fields = {**page_form(FORM), "confirmed": "a" * 64}

    post(server, "/binding/save", fields, token=server.token)

    assert load_ledger(project.ledger).clauses[0].binding.confirmed is None


def test_page_save_for_a_spec_that_is_not_configured_is_refused(project, server):  # noqa: F811
    unbound(project)
    before = project.ledger.read_bytes()

    status = post(server, "/binding/save", {**page_form(FORM), "spec": "other.md"}, token=server.token)

    assert status == 400
    assert project.ledger.read_bytes() == before


# --- suggesting functions --------------------------------------------------------------------------

SOURCE = '''\
import pathlib

pathlib.Path(__file__).with_name("RAN").write_text("imported")


def gold_discount(subtotal):
    """The discount gold members get on a subtotal."""


def unrelated(x):
    """Something else."""


def _gold_helper():
    """Private."""
'''


def test_suggest_functions_ranks_by_clause_words_in_names_and_docstrings(project):
    (project.root / "src" / "pricing.py").write_text(SOURCE, encoding="utf-8")

    found = suggest_functions(project.root, "Gold members get a discount.")

    assert [candidate.call for candidate in found][:1] == ["pricing:gold_discount"]
    assert "pricing:_gold_helper" not in [candidate.call for candidate in found]


def test_suggest_functions_does_not_import_or_run_the_code(project):
    (project.root / "src" / "pricing.py").write_text(SOURCE, encoding="utf-8")

    suggest_functions(project.root, "Gold members get a discount.")

    assert not (project.root / "src" / "RAN").exists()


def test_suggest_functions_writes_nothing(project):
    (project.root / "src" / "pricing.py").write_text(SOURCE, encoding="utf-8")
    snapshot = {path: path.read_bytes() for path in project.root.rglob("*") if path.is_file()}

    suggest_functions(project.root, "Gold members get a discount.")

    assert {path: path.read_bytes() for path in project.root.rglob("*") if path.is_file()} == snapshot


def test_suggest_functions_skips_a_module_that_does_not_parse(project):
    (project.root / "src" / "broken.py").write_text("def (:\n", encoding="utf-8")
    (project.root / "src" / "pricing.py").write_text(SOURCE, encoding="utf-8")

    found = suggest_functions(project.root, "Gold members get a discount.")

    assert found and all(not candidate.call.startswith("broken:") for candidate in found)
