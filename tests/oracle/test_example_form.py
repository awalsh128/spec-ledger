"""Q-324: what the review page's example form may and may not do.

The person types the expected output BEFORE the code runs. The example is written with exactly what they typed,
then the code runs and the page shows pass or fail. The form never offers, fills in or corrects an expected value
from the code's output, and the result shown is not a status: only the judge's report says what the clause is.

New public surface these tests pin (module `spec_ledger.review.examples`):
  example_form(root, spec, clause) -> ExampleForm   # .inputs, .outputs: tuples of Field(name, described, value); .errors
  add_example(root, spec, clause, given, expect, runner=None) -> ExampleOutcome   # .example id, .result, .reason
      given and expect map names to text; expect is {"raises": "<Error>"} for an expected error.
      Raises ValueError, writing and running nothing. result is "pass", "fail", "error" or "not_run".
  POST /example/add, fields: spec, clause, given.<input>, expect.<output> (or expect.raises); shows "/clauses"
"""

import re
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE
from projects import CODE_1, SPEC_TEXT, HashedRunner, Project, right, wrong
from test_confirmations import post

from spec_ledger.review.examples import add_example, example_form
from spec_ledger.review.server import make_server
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec

GIVEN = {"tier": "gold", "subtotal": "200.00", "coupon_pct": "20"}
EXPECT = {"total": "144.00", "discount": "56.00"}
NEW_ID = "e2"  # e1 is taken by the ledger's own example


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


@pytest.fixture
def bare(project):
    """The demo clause with its confirmed binding and no example yet."""
    project.write(examples="")
    return project


def unconfirm(project):
    """The same binding, with the person's confirmation taken off."""
    project.ledger.write_text(re.sub(r"      confirmed: .*\n", "", ledger_text(project)), encoding="utf-8")


def ledger_text(project):
    return project.ledger.read_text(encoding="utf-8")


def examples_of(project):
    return load_ledger(project.ledger).examples


# --- the form ---------------------------------------------------------------------------------------


def test_example_form_fields_come_from_the_binding_and_start_empty(bare):
    form = example_form(bare.root, "pricing.md", "c1")

    assert [field.name for field in form.inputs] == ["tier", "subtotal", "coupon_pct"]
    assert [field.name for field in form.outputs] == ["total", "discount"]
    assert form.errors == ("InvalidCoupon",)
    assert all(field.value == "" for field in (*form.inputs, *form.outputs))


def test_example_form_never_fills_in_an_expected_value_from_what_the_code_returned(bare):
    bare.write(examples=DEMO_EXAMPLE)
    bare.check(right())  # the code returned total 144.00 and discount 56.00

    form = example_form(bare.root, "pricing.md", "c1")

    assert all(field.value == "" for field in form.outputs)


def test_example_form_for_a_clause_with_no_binding_is_refused(project):
    anchor = read_spec(SPEC_TEXT).clauses[0].hash
    project.ledger.write_text(
        "version: 1\nclauses:\n  - id: c1\n    text: Gold members get 10% off.\n"
        f"    anchor: {{ file: pricing.md, headings: [Pricing], hash: {anchor} }}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        example_form(project.root, "pricing.md", "c1")


# --- adding an example ------------------------------------------------------------------------------


def test_add_example_stores_what_the_person_typed_even_when_the_code_disagrees(bare):
    outcome = add_example(bare.root, "pricing.md", "c1", GIVEN, EXPECT, runner=wrong())

    (example,) = examples_of(bare)
    assert outcome.result == "fail"
    assert example.expect == {"total": "144.00", "discount": "56.00"}  # not the 140.00 and 60.00 the code gave
    assert example.source == "human" and example.id == outcome.example == "e1"


def test_add_example_is_in_the_ledger_before_the_code_runs(bare):
    seen = {}

    def while_running():
        seen["ledger"] = ledger_text(bare)

    add_example(bare.root, "pricing.md", "c1", GIVEN, EXPECT, runner=right(before_reply=while_running))

    assert "144.00" in seen["ledger"] and "56.00" in seen["ledger"]


def test_add_example_with_a_passing_answer_reports_pass_and_leaves_the_status_to_the_judge(bare):
    outcome = add_example(bare.root, "pricing.md", "c1", GIVEN, EXPECT, runner=right())

    status = bare.status(right())
    assert outcome.result == "pass"
    assert status.headline == "example_verified" and CODE_1[:12] in status.line


def test_add_example_the_code_fails_leaves_the_clause_failing_not_verified(bare):
    add_example(bare.root, "pricing.md", "c1", GIVEN, EXPECT, runner=wrong())

    assert bare.status(wrong()).headline == "failing"


def test_add_example_next_to_an_existing_one_takes_a_new_id_and_keeps_the_old(project):
    outcome = add_example(project.root, "pricing.md", "c1", GIVEN, EXPECT, runner=right())

    assert outcome.example == NEW_ID
    assert [example.id for example in examples_of(project)] == ["e1", NEW_ID]


def test_add_example_writes_no_decision_invariant_or_binding_change(bare):
    before = load_ledger(bare.ledger)

    add_example(bare.root, "pricing.md", "c1", GIVEN, EXPECT, runner=right())

    after = load_ledger(bare.ledger)
    assert (after.decisions, after.invariants) == (before.decisions, before.invariants)
    assert after.clauses == before.clauses


def test_add_example_for_an_expected_error_stores_it_as_typed(bare):
    runner = HashedRunner({"outcome": "error", "error": "InvalidCoupon"})

    outcome = add_example(bare.root, "pricing.md", "c1", {**GIVEN, "coupon_pct": "100"}, {"raises": "InvalidCoupon"}, runner=runner)

    assert outcome.result == "pass"
    assert examples_of(bare)[0].expect == {"raises": "InvalidCoupon"}


@pytest.mark.parametrize(
    ("given", "expect"),
    [
        pytest.param(GIVEN, {"total": "", "discount": "56.00"}, id="blank-expected-output"),
        pytest.param(GIVEN, {"total": "144.00"}, id="missing-expected-output"),
        pytest.param(GIVEN, {**EXPECT, "tax": "1.00"}, id="expected-output-the-binding-does-not-declare"),
        pytest.param(GIVEN, {"total": "lots", "discount": "56.00"}, id="expected-not-of-the-output-type"),
        pytest.param(GIVEN, {"raises": "NoSuchError"}, id="error-the-binding-does-not-list"),
        pytest.param(GIVEN, {**EXPECT, "raises": "InvalidCoupon"}, id="both-outputs-and-an-error"),
        pytest.param({**GIVEN, "coupon_pct": "101"}, EXPECT, id="input-above-its-range"),
        pytest.param({**GIVEN, "coupon_pct": "-1"}, EXPECT, id="input-below-its-range"),
        pytest.param({**GIVEN, "tier": "platinum"}, EXPECT, id="input-not-an-allowed-value"),
        pytest.param({"tier": "gold", "subtotal": "200.00"}, EXPECT, id="missing-input"),
        pytest.param({**GIVEN, "extra": "1"}, EXPECT, id="input-the-binding-does-not-declare"),
    ],
)
def test_add_example_that_does_not_fit_the_binding_is_refused_with_nothing_written_or_run(bare, given, expect):
    before = ledger_text(bare)
    runner = right()

    with pytest.raises(ValueError):
        add_example(bare.root, "pricing.md", "c1", given, expect, runner=runner)

    assert ledger_text(bare) == before
    assert runner.requests == []


@pytest.mark.parametrize("at", [100, 0], ids=["at-the-top", "at-the-bottom"])
def test_add_example_input_exactly_on_its_range_end_is_accepted(bare, at):
    outcome = add_example(bare.root, "pricing.md", "c1", {**GIVEN, "coupon_pct": str(at)}, EXPECT, runner=right())

    assert outcome.result in ("pass", "fail")  # it ran: the end of a range is inside it


def test_add_example_binding_not_confirmed_saves_it_and_runs_nothing(project):
    project.write(examples="")
    unconfirm(project)
    runner = right()

    outcome = add_example(project.root, "pricing.md", "c1", GIVEN, EXPECT, runner=runner)

    assert outcome.result == "not_run" and "confirm" in outcome.reason
    assert runner.requests == [] and len(examples_of(project)) == 1
    assert project.status(runner).headline == "unchecked"


def test_add_example_when_the_runner_cannot_start_keeps_the_example_and_says_why(bare):
    outcome = add_example(bare.root, "pricing.md", "c1", GIVEN, EXPECT, runner=right(environment=None))

    assert outcome.result == "not_run" and "Docker" in outcome.reason
    assert len(examples_of(bare)) == 1


def test_add_example_for_a_clause_that_is_not_there_is_refused(bare):
    before = ledger_text(bare)

    with pytest.raises(ValueError):
        add_example(bare.root, "pricing.md", "c9", GIVEN, EXPECT, runner=right())

    assert ledger_text(bare) == before


def test_add_example_ledger_keeps_the_rest_of_what_the_person_wrote(project):
    project.write(more="# kept\n")
    project.ledger.write_text("# my notes\n" + ledger_text(project), encoding="utf-8")

    add_example(project.root, "pricing.md", "c1", GIVEN, EXPECT, runner=right())

    text = ledger_text(project)
    assert text.startswith("# my notes\n") and "# kept" in text and DEMO_BINDING.splitlines()[0] in text


# --- the page ---------------------------------------------------------------------------------------


@pytest.fixture
def server(bare):
    found = make_server(bare.root, runner=right())
    thread = threading.Thread(target=found.serve_forever, daemon=True)
    thread.start()
    yield found
    found.shutdown()
    found.server_close()


def fields(**more):
    return {"spec": "pricing.md", "clause": "c1", **{f"given.{k}": v for k, v in GIVEN.items()},
            **{f"expect.{k}": v for k, v in EXPECT.items()}, **more}  # fmt: skip


def read_page(server, path, form=None):
    host, port = server.server_address[:2]
    if form is None:
        url = f"http://{host}:{port}{path}?token={server.token}"
        request = urllib.request.Request(url)
    else:
        body = urllib.parse.urlencode({**form, "token": server.token}).encode()
        request = urllib.request.Request(f"http://{host}:{port}{path}", data=body)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def test_page_add_example_without_the_token_writes_and_runs_nothing(bare, server):
    before = ledger_text(bare)

    status = post(server, "/example/add", fields())

    assert status == 403
    assert ledger_text(bare) == before


def test_page_add_example_with_the_token_writes_it_and_shows_pass_or_fail(bare, server):
    status, body = read_page(server, "/example/add", fields())

    assert status == 200
    assert examples_of(bare)[0].expect == EXPECT
    assert re.search(r"\bpass\b", body)


def test_page_add_example_for_a_spec_that_is_not_configured_is_refused(bare, server):
    before = ledger_text(bare)

    status, _ = read_page(server, "/example/add", fields(spec="other.md"))

    assert status == 400 and ledger_text(bare) == before


def test_page_form_has_empty_expected_fields_even_after_the_code_returned_values(bare, server):
    read_page(server, "/example/add", fields())  # the code returns total 144.00 and discount 56.00

    _, body = read_page(server, "/clauses")

    expected_inputs = re.findall(r"<input[^>]*name=\"expect\.[^>]*>", body)
    assert expected_inputs and all('value=""' in tag for tag in expected_inputs)


def test_page_result_is_not_a_status(bare, server):
    _, body = read_page(server, "/example/add", fields())

    assert "example_verified" not in body and "example-verified" not in body
