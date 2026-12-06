"""The example form on the Clauses view: what it shows, escapes and logs. The rules for what an example may say
are the oracle's (tests/oracle/test_example_form.py)."""

import re

from test_server import ledger_of, page, project  # noqa: F401  (the demo project and its page)

from spec_ledger.review.examples import add_example, example_form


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

    status, body = page("/example/add", {"spec": "shipping.md", "clause": "c1", "given.total": "50", "expect.fee": "", "expect.raises": ""})

    assert status == 400 and "type the expected value of fee" in body
    assert (project / "shipping.ledger.yaml").read_text(encoding="utf-8") == before


def test_page_example_with_an_unused_error_box_is_judged_on_its_outputs_alone(page):
    _, body = page("/example/add", {"spec": "shipping.md", "clause": "c1", "given.total": "50", "expect.fee": "0", "expect.raises": " "})

    assert "not both" not in body  # the empty raises box is not an expectation


def test_example_form_describes_each_field_by_its_declared_type(project):
    form = example_form(project, "shipping.md", "c1")

    assert form.inputs[0].described == "int (min 0, max 1000)"


def test_page_example_value_longer_than_the_limit_is_refused(page, project):
    status, body = page("/example/add", {"spec": "shipping.md", "clause": "c1", "given.total": "5" * 1001, "expect.fee": "0"})

    assert status == 400 and "longer than 1000" in body


def test_add_example_when_the_check_breaks_after_the_write_says_the_example_is_saved(project, monkeypatch):
    def breaks(root, runner=None):
        raise OSError("disk full")

    monkeypatch.setattr("spec_ledger.review.examples.check_project", breaks)

    outcome = add_example(project, "shipping.md", "c1", {"total": "50"}, {"fee": "0"})

    assert outcome.result == "not_run" and "saved" in outcome.reason and "disk full" in outcome.reason
    assert [example.id for example in ledger_of(project).examples] == [outcome.example]
