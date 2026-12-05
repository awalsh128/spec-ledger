"""M7: writing answers, the ledger writer, proposals, the page, init and bind."""

import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from spec_ledger.answers import Answer, answer_question, question_digest, remove_decision
from spec_ledger.checks import binding_hash
from spec_ledger.cli import main
from spec_ledger.confirm import confirm_binding, confirm_text
from spec_ledger.ledger import LedgerError, load_ledger
from spec_ledger.ledger_writer import edit_ledger
from spec_ledger.proposals import accept_proposal, discard_proposal, proposed
from spec_ledger.questions import Question, search_for, store_search
from spec_ledger.reader import read_spec
from spec_ledger.records import binding_of, record_errors
from spec_ledger.server import make_server

SPEC = "Orders of 100 or more ship free.\n\nFees are <never> negative.\n"
# The rule reworded, and nothing else left unmatched beside it.
CHANGED = "Orders of 200 or more ship free.\n"
LEDGER = """\
# Shipping, kept by hand.
version: 1
clauses:
  - id: c1
    text: Orders of 100 or more ship free.   # the threshold
    anchor: { file: shipping.md, headings: [], hash: HASH }
    binding:
      call: shipping:fee
      inputs: { total: { type: int, min: 0, max: 1000 } }
      outputs: { fee: { type: int } }
invariants:
  - { id: i1, clause: c1, text: fee >= 0 }
"""
QUESTION = Question({"total": "100"}, ({"fee": "0"}, {"fee": "5"}), counts=(2, 1))


@pytest.fixture
def project(tmp_path):
    (tmp_path / "shipping.md").write_text(SPEC, encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [shipping.md]\nsource_roots: [src]\n", encoding="utf-8")
    written = LEDGER.replace("HASH", read_spec(SPEC).clauses[0].hash)
    path = tmp_path / "shipping.ledger.yaml"
    path.write_text(written, encoding="utf-8")
    digest = binding_hash(load_ledger(path).clauses[0].binding)
    path.write_text(
        written.replace("      outputs: { fee: { type: int } }\n", f"      outputs: {{ fee: {{ type: int }} }}\n      confirmed: {digest}\n"),
        encoding="utf-8",
    )
    store_search(tmp_path, "shipping.md", "c1", load_ledger(path), [QUESTION])
    return tmp_path


def ledger_of(project):
    return load_ledger(project / "shipping.ledger.yaml")


def questions_of(project):
    ledger = ledger_of(project)
    return search_for(project, "shipping.md", ledger, binding_of(ledger, ledger.clauses[0])).questions


def test_answer_question_pick_writes_an_example_and_a_decision_and_settles_it(project):
    answer_question(project, "shipping.md", "c1", 0, Answer("picked", reading=0))

    ledger = ledger_of(project)
    (example,) = ledger.examples
    (decision,) = ledger.decisions
    assert (example.given, example.expect, example.source) == ({"total": "100"}, {"fee": "0"}, "decision:d1")
    assert (decision.outcome, decision.fields["chosen"], decision.fields["rejected"]) == ("picked", "reading1", ["reading2"])
    assert record_errors(ledger) == []
    assert [question.settled for question in questions_of(project)] == [True]


def test_answer_question_keeps_comments_and_what_was_there(project):
    before = (project / "shipping.ledger.yaml").read_text()

    answer_question(project, "shipping.md", "c1", 0, Answer("picked", reading=0))

    after = (project / "shipping.ledger.yaml").read_text()
    assert after.startswith(before)


@pytest.mark.parametrize("outcome", ["either", "not_real"])
def test_answer_question_dismissal_writes_no_example_and_can_be_taken_back(project, outcome):
    answer_question(project, "shipping.md", "c1", 0, Answer(outcome))
    assert (ledger_of(project).examples, [q.settled for q in questions_of(project)]) == ((), [True])

    remove_decision(project, "shipping.md", "d1")

    assert [question.settled for question in questions_of(project)] == [False]


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        pytest.param(Answer("picked", third={"fee": "-1"}), "i1", id="breaks-an-invariant"),
        pytest.param(Answer("picked", third={"fee": "free"}), "fee", id="wrong-type"),
        pytest.param(Answer("picked"), "choose", id="nothing-chosen"),
    ],
)
def test_answer_question_conflicting_answer_writes_nothing(project, answer, reason):
    before = (project / "shipping.ledger.yaml").read_text()

    with pytest.raises(ValueError, match=reason):
        answer_question(project, "shipping.md", "c1", 0, answer)

    assert (project / "shipping.ledger.yaml").read_text() == before


def test_answer_question_after_the_records_changed_is_refused(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text() + "  - { id: i2, clause: c1, text: fee <= 10 }\n")

    with pytest.raises(ValueError, match="changed"):
        answer_question(project, "shipping.md", "c1", 0, Answer("either"))


def test_edit_ledger_file_changed_during_the_write_is_refused(project):
    path = project / "shipping.ledger.yaml"
    calls = []

    def change(document):
        if not calls:
            path.write_text("version: 1\n", encoding="utf-8")
        calls.append(document)

    with pytest.raises(LedgerError, match="changed"):
        edit_ledger(path, change)

    assert path.read_text() == "version: 1\n"


def test_accept_and_discard_proposals(project):
    (block,) = proposed(project, "shipping.md")

    assert accept_proposal(project, "shipping.md", block.hash) == "c2"

    assert ledger_of(project).clauses[1].text == "Fees are <never> negative."
    assert proposed(project, "shipping.md") == []


def test_discard_proposal_is_remembered_until_the_state_is_deleted(project):
    (block,) = proposed(project, "shipping.md")

    discard_proposal(project, "shipping.md", block.hash)

    assert proposed(project, "shipping.md") == []


@pytest.fixture
def page(project):
    server = make_server(project)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, fields=None):
        data = None if fields is None else urllib.parse.urlencode({**fields, "token": server.token}).encode()
        url = base + path + ("" if data else f"?token={server.token}")
        try:
            with urllib.request.urlopen(url, data=data, timeout=60) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    yield call
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("view", ["/", "/clauses", "/questions"])
def test_page_views_escape_spec_text_and_load_nothing_from_outside(page, view):
    status, body = page(view)

    assert status == 200
    assert "<never>" not in body
    assert "http://" not in body and "https://" not in body


def test_page_answer_is_written(page, project):
    status, body = page("/questions")
    assert "reading2" in body and "(2 candidates)" in body

    fields = {"spec": "shipping.md", "clause": "c1", "number": 0, "outcome": "picked", "reading": 1}
    status, _ = page("/answer", {**fields, "seen": question_digest(QUESTION)})

    assert (status, [e.expect for e in ledger_of(project).examples]) == (200, [{"fee": "5"}])


def test_page_form_naming_a_file_outside_the_specs_is_refused(page, project):
    status, body = page("/discard", {"spec": "../elsewhere.md", "hash": "x"})

    assert status == 400
    assert "not a configured spec" in body


def test_main_init_writes_the_configuration_once(tmp_path, capsys):
    (tmp_path / "a.md").write_text("A.\n")
    arguments = ["init", str(tmp_path), "--spec", "a.md", "--source", "src"]

    assert (main(arguments), main(arguments)) == (0, 1)
    assert "agent instructions" in capsys.readouterr().out


def test_main_bind_drafts_from_the_signature_without_running_the_module(tmp_path, capsys):
    (tmp_path / "a.md").write_text("A.\n")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [a.md]\nsource_roots: [src]\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text("raise SystemExit(9)\n\ndef f(n: int, x) -> bool:\n    ...\n")

    assert main(["bind", "m:f", str(tmp_path)]) == 0

    drafted = capsys.readouterr().out
    for part in ("call: m:f", "n: { type: int }", "x: { type: TODO }", "result: { type: bool }"):
        assert part in drafted


# Cases found in review of M7.


def test_answer_question_that_is_not_the_one_shown_is_refused(project):
    store_search(project, "shipping.md", "c1", ledger_of(project), [Question({"total": "7"}, QUESTION.readings)])

    with pytest.raises(ValueError, match="shown"):
        answer_question(project, "shipping.md", "c1", 0, Answer("either"), seen=question_digest(QUESTION))

    assert ledger_of(project).decisions == ()


def test_confirm_binding_other_than_the_one_shown_is_refused(project):
    with pytest.raises(ValueError, match="shown"):
        confirm_binding(project, "shipping.md", "c1", seen="another")


def test_accept_proposal_never_reuses_an_id_a_record_still_names(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text() + "  - { id: i9, clause: c2, text: fee >= 0 }\n")
    (block,) = proposed(project, "shipping.md")

    assert accept_proposal(project, "shipping.md", block.hash) == "c3"


def test_answer_question_partial_expect_that_breaks_an_invariant_is_refused(project):
    path = project / "shipping.ledger.yaml"
    text = path.read_text().replace("outputs: { fee: { type: int } }", "outputs: { fee: { type: int }, tax: { type: int } }")
    path.write_text(text)
    readings = ({"fee": "0", "tax": "1"}, {"fee": "5", "tax": "1"})
    store_search(project, "shipping.md", "c1", ledger_of(project), [Question({"total": "100"}, readings)])

    with pytest.raises(ValueError, match="i1"):
        answer_question(project, "shipping.md", "c1", 0, Answer("picked", third={"fee": "-1"}))


def test_edit_ledger_change_made_since_the_caller_read_is_refused(project):
    path = project / "shipping.ledger.yaml"

    with pytest.raises(LedgerError, match="changed"):
        edit_ledger(path, lambda document: None, read="version: 1\n")


def test_edit_ledger_keeps_windows_line_endings(project):
    path = project / "shipping.ledger.yaml"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

    answer_question(project, "shipping.md", "c1", 0, Answer("either"))

    written = path.read_bytes()
    assert written.count(b"\r\n") == written.count(b"\n")


def test_remove_decision_that_would_drop_a_comment_is_refused_or_keeps_it(project):
    answer_question(project, "shipping.md", "c1", 0, Answer("either"))
    path = project / "shipping.ledger.yaml"
    second = "  # why d2 was dismissed\n  - { id: d2, clause: c1, outcome: either }\n"
    path.write_text(path.read_text() + second)

    try:
        remove_decision(project, "shipping.md", "d1")
    except LedgerError as error:
        assert "comment" in str(error)

    assert "# why d2 was dismissed" in path.read_text()


def test_page_removed_clause_is_confirmed_in_its_own_spec(page, project):
    (project / "other.md").write_text("Other.\n")
    (project / "spec-ledger.yaml").write_text("specs: [other.md, shipping.md]\nsource_roots: [src]\n")
    (project / "shipping.failures.yaml").write_text(failure_text("c7"), encoding="utf-8")

    _, body = page("/")

    assert 'name="spec" value="shipping.md"><input type="hidden" name="clause" value="c7"' in body


def failure_text(clause):
    fields = ("detail", "binding_hash", "code_hash", "check_hash", "env_hash", "oracle_version")
    lines = "".join(f"    {name}: x\n" for name in fields)
    return (
        f"version: 1\nfailures:\n  - clause: {clause}\n    kind: examples\n    result: fail\n"
        f"    failed: [e1]\n    deleted: []\n    flaky: []\n    recorded_at: '2026-01-01T00:00:00+00:00'\n{lines}"
    )


def test_main_init_quotes_a_name_holding_a_quote(tmp_path):
    (tmp_path / "bob's.md").write_text("A.\n")

    assert main(["init", str(tmp_path), "--spec", "bob's.md", "--source", "src"]) == 0


@pytest.mark.parametrize("keep", [(), ("d1",)], ids=["unticked", "ticked"])
def test_confirm_text_dismissal_silences_only_if_ticked_again(project, keep):
    answer_question(project, "shipping.md", "c1", 0, Answer("either"))
    (project / "shipping.md").write_text(CHANGED, encoding="utf-8")

    confirm_text(project, "shipping.md", ["c1"], keep=keep)

    assert [question.settled for question in questions_of(project)] == [bool(keep)]


def test_page_offers_a_tick_for_each_dismissal_of_changed_text(page, project):
    answer_question(project, "shipping.md", "c1", 0, Answer("not_real"))
    (project / "shipping.md").write_text(CHANGED, encoding="utf-8")

    _, body = page("/clauses")

    assert 'name="keep" value="d1"' in body


def file_dismissal_under_a_second_clause_of_the_function(project):
    """c2 shares c1's function, its text does not change, and the dismissal d1 is filed under it."""
    reading = read_spec(SPEC)
    second = (
        f"  - id: c2\n    text: Fees are <never> negative.\n"
        f"    anchor: {{ file: shipping.md, headings: [], hash: {reading.clauses[1].hash} }}\n"
        "    binding: c1\n"
    )
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("invariants:\n", second + "invariants:\n"))
    store_search(project, "shipping.md", "c1", load_ledger(path), [QUESTION])
    answer_question(project, "shipping.md", "c2", 0, Answer("either"))
    (project / "shipping.md").write_text("Orders of 200 or more ship free.\n\nFees are <never> negative.\n")


@pytest.mark.parametrize("keep", [(), ("d1",)], ids=["unticked", "ticked"])
def test_confirm_text_covers_dismissals_of_other_clauses_on_the_function(project, keep):
    file_dismissal_under_a_second_clause_of_the_function(project)

    confirm_text(project, "shipping.md", ["c1"], keep=keep)

    assert [question.settled for question in questions_of(project)] == [bool(keep)]


def test_page_offers_a_tick_for_a_dismissal_of_another_clause_on_the_function(page, project):
    file_dismissal_under_a_second_clause_of_the_function(project)

    _, body = page("/clauses")

    assert 'name="keep" value="d1"' in body


@pytest.mark.parametrize(
    "call, stale", [("shipping:fee", True), ("shipping:other", False)], ids=["same function", "other function"]
)
def test_confirm_text_follows_the_function_a_written_out_binding_calls(project, call, stale):
    """c2 writes its own binding, unconfirmed, so it does not equal c1's."""
    file_dismissal_under_a_second_clause_of_the_function(project)
    path = project / "shipping.ledger.yaml"
    own = f"    binding: {{ call: '{call}', inputs: {{ total: {{ type: int }} }}, outputs: {{ fee: {{ type: int }} }} }}\n"
    path.write_text(path.read_text(encoding="utf-8").replace("    binding: c1\n", own), encoding="utf-8")

    confirm_text(project, "shipping.md", ["c1"])

    assert ("stale" in ledger_of(project).decisions[0].fields) is stale


def test_confirm_text_does_not_revive_a_stale_decision_of_an_unchanged_clause(project):
    file_dismissal_under_a_second_clause_of_the_function(project)
    path = project / "shipping.ledger.yaml"
    written = path.read_text(encoding="utf-8").replace("outcome: either", "outcome: either\n    stale: 'true'")
    assert "stale" in written
    path.write_text(written, encoding="utf-8")

    confirm_text(project, "shipping.md", ["c1"], keep=["d1"])

    assert "stale" in ledger_of(project).decisions[0].fields
