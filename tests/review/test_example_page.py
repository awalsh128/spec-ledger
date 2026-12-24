"""The example form on the Clauses view: what it shows, escapes and logs, and the messages for an input that
does not fit its binding. Its other rules are the oracle's (tests/oracle/test_example_form.py)."""

import re

import pytest

from shipping_project import declare_total, ledger_of
from spec_ledger.review.examples import SubmitOnce, add_example, example_form
from spec_ledger.spec.ledger import LedgerError, ledger_path
from support import right


def test_page_clauses_view_offers_boxes_for_each_input_and_output(page):
    status, body = page("/clauses")

    assert status == 200
    assert 'action="/example/add"' in body
    assert 'name="given.total"' in body and 'name="expect.fee"' in body


def test_page_clauses_view_shows_no_value_in_any_example_box(page):
    _, body = page("/clauses")

    boxes = re.findall(r'<input name="(?:given|expect)\.[^>]*>', body)
    assert boxes and all('value=""' in box for box in boxes)


def test_page_example_with_a_blank_expected_value_is_refused_and_nothing_is_written(page, project):
    before = (project / "shipping.ledger.yaml").read_text(encoding="utf-8")

    status, body = page(
        "/example/add",
        {"spec": "shipping.md", "clause": "c1", "given.total": "50", "expect.fee": "", "expect.raises": ""},
    )

    assert status == 400 and "type the expected value of fee" in body
    assert (project / "shipping.ledger.yaml").read_text(encoding="utf-8") == before


def test_page_example_with_an_unused_error_box_is_judged_on_its_outputs_alone(page):
    _, body = page(
        "/example/add",
        {"spec": "shipping.md", "clause": "c1", "given.total": "50", "expect.fee": "0", "expect.raises": " "},
    )

    assert "not both" not in body  # the empty raises box is not an expectation


def test_example_form_describes_each_field_by_its_declared_type(project):
    form = example_form(project, "shipping.md", "c1")

    assert form.inputs[0].described == "int (min 0, max 1000)"


def test_page_example_value_longer_than_the_limit_is_refused(page, project):
    status, body = page(
        "/example/add", {"spec": "shipping.md", "clause": "c1", "given.total": "5" * 1001, "expect.fee": "0"}
    )

    assert status == 400 and "longer than 1000" in body


BAD_LIMIT = "input total: the binding's limit cannot be read: not a whole number: 'lots'"
OWN_LIMITS = "{ type: optional, of: { type: int }, min: 0, max: 10 }"  # not on the int it holds
BAD_TYPE = "input total: unsupported type: set"


@pytest.mark.parametrize(
    ("declared", "typed", "said"),
    [
        pytest.param("{ type: int, max: 1000 }", "1001", "input total: above the maximum 1000", id="maximum"),
        pytest.param("{ type: int, min: 0 }", "-1", "input total: below the minimum 0", id="minimum"),
        pytest.param("{ type: decimal, places: 2 }", "1.255", "input total: more than 2 places", id="places"),
        pytest.param(OWN_LIMITS, "-1", "input total: below the minimum 0", id="optional-own-minimum"),
        pytest.param(OWN_LIMITS, "11", "input total: above the maximum 10", id="optional-own-maximum"),
        pytest.param(
            "{ type: optional, of: { type: int, max: 10 } }",
            "11",
            "input total: above the maximum 10",
            id="limit-in-optional",
        ),
        pytest.param("{ type: int }", "1.5", "input total: not a whole number: '1.5'", id="not-of-the-type"),
        pytest.param("{ type: set }", "1", BAD_TYPE, id="unsupported-type"),
        pytest.param("{ type: int, max: lots }", "1", BAD_LIMIT, id="bad-limit"),
        pytest.param(
            "{ type: int, max: lots }",
            "x",
            f"{BAD_LIMIT}; input total: not a whole number: 'x'",
            id="both-bad",
        ),
        pytest.param(
            "{ type: int, min: lots, max: 10 }",
            "11",
            f"{BAD_LIMIT}; input total: above the maximum 10",
            id="bad-limit-before-a-broken-one",
        ),
        pytest.param(
            "{ type: optional, of: { type: int, max: lots } }", "1", BAD_LIMIT, id="bad-limit-in-optional"
        ),
        pytest.param("{ type: optional, of: { type: set } }", "null", BAD_TYPE, id="bad-type-in-optional"),
        pytest.param(
            "{ type: list, items: { type: int, max: lots } }", "1", BAD_LIMIT, id="bad-limit-in-list"
        ),
        pytest.param(
            "{ type: record, fields: { n: { type: set } } }", "1", BAD_TYPE, id="bad-type-in-record"
        ),
    ],
)
def test_add_example_input_that_does_not_fit_is_refused_and_nothing_is_written(
    project, declared, typed, said
):
    declare_total(project, declared)

    with pytest.raises(ValueError, match=re.escape(said)):
        add_example(project, "shipping.md", "c1", {"total": typed}, {"fee": "0"}, right())

    assert ledger_of(project).examples == ()


@pytest.mark.parametrize("typed", ["null", "~", "0", "10"])
def test_add_example_optional_with_its_own_limits_takes_a_null_and_stores_it_as_typed(project, typed):
    declare_total(project, OWN_LIMITS)

    add_example(project, "shipping.md", "c1", {"total": typed}, {"fee": "0"}, right())

    assert [example.given for example in ledger_of(project).examples] == [{"total": typed}]


def test_page_example_with_an_empty_box_for_an_optional_input_is_refused(page, project):
    declare_total(project, OWN_LIMITS)

    status, body = page(
        "/example/add", {"spec": "shipping.md", "clause": "c1", "given.total": "", "expect.fee": "0"}
    )

    assert status == 400 and "give exactly these inputs: total" in body
    assert ledger_of(project).examples == ()


def test_add_example_when_the_check_breaks_after_the_write_says_the_example_is_saved(project, monkeypatch):
    def breaks(root, runner=None):
        raise OSError("disk full")

    monkeypatch.setattr("spec_ledger.review.examples.check_project", breaks)

    outcome = add_example(project, "shipping.md", "c1", {"total": "50"}, {"fee": "0"})

    assert outcome.result == "not_run" and "saved" in outcome.reason and "disk full" in outcome.reason
    assert [example.id for example in ledger_of(project).examples] == [outcome.example]


def write_between_the_two_reads(monkeypatch, text):
    """Another writer saves `text` once the ledger is loaded, before `add_example` reads its text."""
    asked = []

    def path_of(root, spec):
        path = ledger_path(root, spec)
        asked.append(path)
        if len(asked) == 2:
            path.write_text(text, encoding="utf-8")
        return path

    monkeypatch.setattr("spec_ledger.review.examples.ledger_path", path_of)


def test_add_example_record_error_another_writer_just_made_does_not_refuse_it(project, monkeypatch):
    ledger = (project / "shipping.ledger.yaml").read_text(encoding="utf-8")
    write_between_the_two_reads(monkeypatch, f"{ledger}  - {{ id: i9, clause: c9, text: fee >= 0 }}\n")

    add_example(project, "shipping.md", "c1", {"total": "50"}, {"fee": "0"}, right())

    assert [example.given for example in ledger_of(project).examples] == [{"total": "50"}]


def test_add_example_ledger_another_writer_just_broke_is_a_ledger_error(project, monkeypatch):
    write_between_the_two_reads(monkeypatch, "version: 1\nclauses: 3\n")

    with pytest.raises(LedgerError):
        add_example(project, "shipping.md", "c1", {"total": "50"}, {"fee": "0"}, right())


def test_submit_once_accepts_a_token_one_time_only():
    once = SubmitOnce()
    token = once.issue()

    assert (once.use(token), once.use(token)) == (True, False)


def test_submit_once_refuses_a_token_it_did_not_issue():
    assert SubmitOnce().use("made-up") is False


def test_submit_once_forgets_the_oldest_unused_tokens_past_its_limit():
    once = SubmitOnce()
    first = once.issue()
    for _ in range(SubmitOnce.LIMIT):
        once.issue()

    assert once.use(first) is False


def test_page_example_form_carries_a_fresh_token_each_time_it_is_drawn(page):
    tokens = [_nonce(page("/clauses")[1]) for _ in range(2)]

    assert tokens[0] != tokens[1]


def test_page_example_submitted_twice_with_one_form_is_written_once(page, project):
    _, form = page("/clauses")
    nonce = _nonce(form)
    fields = {"spec": "shipping.md", "clause": "c1", "given.total": "50", "expect.fee": "0", "nonce": nonce}

    first, _ = page("/example/add", fields)
    second, body = page("/example/add", fields)

    assert (first, second) == (200, 400) and "already submitted" in body
    assert len(ledger_of(project).examples) == 1


def test_page_example_without_a_token_is_still_accepted_for_a_script(page, project):
    status, _ = page(
        "/example/add", {"spec": "shipping.md", "clause": "c1", "given.total": "50", "expect.fee": "0"}
    )

    assert status == 200


def test_page_refused_example_leaves_its_form_usable_for_the_corrected_values(page, project):
    _, form = page("/clauses")
    nonce = _nonce(form)
    base = {"spec": "shipping.md", "clause": "c1", "given.total": "50", "nonce": nonce}

    refused, _ = page("/example/add", {**base, "expect.fee": "lots"})
    accepted, _ = page("/example/add", {**base, "expect.fee": "0"})

    assert (refused, accepted) == (400, 200)
    assert len(ledger_of(project).examples) == 1


def _nonce(form: str) -> str:
    """The one-use token the example form carries."""
    found = re.search(r'name="nonce" value="([^"]+)"', form)
    assert found is not None
    return found.group(1)
