"""The review page and its server."""

import contextlib
import http.client
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from spec_ledger.ambiguity.questions import Question, store_search
from spec_ledger.judging.checks import binding_hash
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.review.links import clause_anchor
from spec_ledger.review.proposals import proposed
from spec_ledger.review.server import FORM_LIMIT, make_server
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec
from support import first_binding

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
    (tmp_path / "spec-ledger.yaml").write_text(
        "specs: [shipping.md]\nsource_roots: [src]\n", encoding="utf-8"
    )
    written = LEDGER.replace("HASH", read_spec(SPEC).clauses[0].hash)
    path = tmp_path / "shipping.ledger.yaml"
    path.write_text(written, encoding="utf-8")
    digest = binding_hash(first_binding(path))
    path.write_text(
        written.replace(
            "      outputs: { fee: { type: int } }\n",
            f"      outputs: {{ fee: {{ type: int }} }}\n      confirmed: {digest}\n",
        ),
        encoding="utf-8",
    )
    store_search(tmp_path, "shipping.md", "c1", load_ledger(path), [QUESTION])
    return tmp_path


def ledger_of(project):
    return load_ledger(project / "shipping.ledger.yaml")


@contextlib.contextmanager
def serving(project):
    server = make_server(project)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def page(project):
    with serving(project) as server:
        yield from calls_to(server)


def calls_to(server):
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(path, fields=None):
        data = (
            None
            if fields is None
            else urllib.parse.urlencode({**fields, "token": server.token}, doseq=True).encode()
        )
        url = base + path + ("" if data else f"?token={server.token}")
        try:
            with urllib.request.urlopen(url, data=data, timeout=60) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    yield call


@pytest.mark.parametrize("view", ["/", "/clauses", "/questions"])
def test_page_view_escapes_text_from_files_and_loads_nothing_from_outside(page, project, view):
    # Each view shows another text: the search summary, the spec's paragraph, a candidate's reading.
    question = Question({"total": "100"}, ({"fee": "<never>"}, {"fee": "5"}))
    store_search(project, "shipping.md", "c1", ledger_of(project), [question], summary="<never>")

    status, body = page(view)

    assert status == 200
    assert "&lt;never&gt;" in body
    assert "<never>" not in body
    assert "http://" not in body and "https://" not in body


def test_ledger_view_clause_section_has_the_anchor_editors_link_to(page):
    status, body = page("/")

    assert status == 200
    assert f'<section id="{clause_anchor("shipping.md", "c1")}">' in body


def test_page_response_forbids_outside_content(project):
    with serving(project) as server, urllib.request.urlopen(server.url, timeout=60) as response:
        policy = response.headers["Content-Security-Policy"]

    assert policy.startswith("default-src 'none'")


# 5: the form limit, at three points. Only the declared length is sent past it.
@pytest.mark.parametrize(
    ("over", "reason"),
    [(-1, "not a configured spec"), (0, "not a configured spec"), (1, "refused")],
    ids=["below", "at", "above"],
)
def test_page_form_longer_than_the_limit_is_refused_unread(project, over, reason):
    with serving(project) as server:
        start = urllib.parse.urlencode({"token": server.token, "spec": "x", "pad": ""})
        body = start + "a" * (FORM_LIMIT + over - len(start))
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=60)
        connection.putrequest("POST", "/discard")
        connection.putheader("Content-Length", str(len(body)))
        connection.endheaders(body.encode() if over <= 0 else None)

        response = connection.getresponse()

        assert response.status == 400
        assert reason in response.read().decode()
        connection.close()


def test_page_answer_is_written(page, project):
    status, body = page("/questions")
    assert "reading2" in body and "(2 candidates)" in body

    fields = {"spec": "shipping.md", "clause": "c1", "number": 0, "outcome": "picked", "reading": 1}
    status, _ = page("/answer", {**fields, "seen": QUESTION.digest()})

    assert (status, [e.expect for e in ledger_of(project).examples]) == (200, [{"fee": "5"}])


def test_page_form_naming_a_file_outside_the_specs_is_refused(page, project):
    status, body = page("/discard", {"spec": "../elsewhere.md", "hash": "x"})

    assert status == 400
    assert "not a configured spec" in body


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
        "    failed: [e1]\n    deleted: []\n    flaky: []\n"
        f"    recorded_at: '2026-01-01T00:00:00+00:00'\n{lines}"
    )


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


def test_page_offers_a_tick_for_a_dismissal_of_another_clause_on_the_function(page, project):
    file_dismissal_under_a_second_clause_of_the_function(project)

    _, body = page("/clauses")

    assert 'name="keep" value="d1"' in body


def test_page_unconfirmed_binding_is_shown_as_readable_lines(page, project):
    path = project / "shipping.ledger.yaml"
    path.write_text(LEDGER.replace("HASH", read_spec(SPEC).clauses[0].hash), encoding="utf-8")

    status, body = page("/clauses")

    assert status == 200
    assert "shipping:fee<br>inputs: total: int (min 0, max 1000)<br>outputs: fee: int<br>errors: none" in body
    assert "ValueType" not in body


def test_page_discard_all_removes_every_listed_proposal_at_once(page, project):
    (project / "shipping.md").write_text(SPEC + "\nExtra one.\n\nExtra two.\n", encoding="utf-8")
    status, body = page("/clauses")
    assert "Discard all 3 proposed" in body

    hashes = [block.hash for block in proposed(project, "shipping.md")]
    status, body = page("/discard-all", {"spec": "shipping.md", "hash": hashes})

    assert status == 200
    assert "proposed, line" not in body
    assert "Discard all" not in body


def test_page_proposed_block_shows_the_clarification_its_spec_asks_for(page, project):
    (project / "shipping.md").write_text(
        SPEC + "\nReturns ship [NEEDS CLARIFICATION: free or paid?].\n", encoding="utf-8"
    )

    _, body = page("/clauses")

    assert "<p>needs clarification: free or paid?</p>" in body


def test_page_setup_config_refused_write_shows_the_typed_choices_again(tmp_path):
    (tmp_path / "src").mkdir()
    typo = "specz/*.md"
    with serving(tmp_path) as server:
        call = next(calls_to(server))

        status, body = call("/setup/config", {"specs": typo, "source_roots": "src"})

    assert status == 400 and "Nothing was written" in body
    assert f">{typo}</textarea>" in body


def test_page_setup_unloadable_configuration_is_shown_with_its_error(tmp_path):
    (tmp_path / "spec-ledger.yaml").write_text("specs: [missing.md]\nsource_roots: [src]\n", encoding="utf-8")
    with serving(tmp_path) as server:
        call = next(calls_to(server))

        status, body = call("/setup")

    assert status == 200 and "no such file: missing.md" in body
