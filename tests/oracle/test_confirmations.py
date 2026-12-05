"""O7.1 to O7.5 and O4.14: what only the person's confirmation on the review page may change.

An unticked decision gets `stale: true` (Q-166), and confirming moved text rewrites the clause text (Q-167).
"""

import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE
from functions import FunctionRunner
from projects import SECOND_EXAMPLE, SPEC_TEXT, Project, right, wrong
from test_property_status import BINDING, EXAMPLE, INVARIANT, check, double, property_entry, wrong_above

from spec_ledger.cli import main
from spec_ledger.review.confirm import (
    confirm_binding,
    confirm_removed_check,
    confirm_removed_clause,
    confirm_text,
)
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.review.server import make_server

NEW_TEXT = "Gold members get 15% off."
DECISIONS = """\
decisions:
  - { id: d1, clause: c1, outcome: picked, witness: e1 }
"""
ANSWERED = DEMO_EXAMPLE.replace("source: human", "source: decision:d1")


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def failed_names(project):
    return [(entry["clause"], entry["failed"]) for entry in project.recorded()]


def deleted_failure(project):
    """e1 and e2 fail, then e1 is deleted and a check sees it gone."""
    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE)
    project.check(wrong())
    project.write(examples=SECOND_EXAMPLE)
    project.check(wrong())


def test_confirm_removed_check_removes_only_that_name(project):
    deleted_failure(project)

    confirm_removed_check(project.root, "pricing.md", "c1", "e1")

    assert failed_names(project) == [("c1", ["e2"])]  # O7.1


def test_confirm_removed_check_for_a_check_not_seen_deleted_is_refused(project):
    deleted_failure(project)

    with pytest.raises(ValueError, match="e2"):
        confirm_removed_check(project.root, "pricing.md", "c1", "e2")

    assert failed_names(project) == [("c1", ["e1", "e2"])]


@pytest.mark.parametrize(
    "remove",
    [
        pytest.param(lambda project: project.write(clause=False), id="removed"),
        pytest.param(lambda project: project.spec.write_text("# Other\n\nNothing.\n"), id="orphaned"),
    ],
)
def test_confirm_removed_clause_drops_its_failure(project, remove):
    project.check(wrong())
    remove(project)

    confirm_removed_clause(project.root, "pricing.md", "c1")

    assert project.recorded() == []  # O7.1


def test_confirm_removed_clause_that_is_still_there_is_refused(project):
    project.check(wrong())

    with pytest.raises(ValueError, match="c1"):
        confirm_removed_clause(project.root, "pricing.md", "c1")

    assert project.recorded()


def test_confirm_binding_moves_the_hash_and_the_failure_still_needs_a_pass(project):
    project.check(wrong())
    (before,) = project.recorded()
    project.write(binding=DEMO_BINDING.replace("max: 10000", "max: 20000"))

    confirm_binding(project.root, "pricing.md", "c1")

    (after,) = project.recorded()
    assert after["binding_hash"] != before["binding_hash"]  # O7.2
    assert project.status().headline == "failing"
    project.check(right())
    assert project.recorded() == []


def test_confirm_binding_drops_stored_cases_that_no_longer_fit(project):
    project.write(examples="", binding=BINDING, more=INVARIANT)
    check(project, wrong_above(10))
    narrowed = BINDING.replace("max: 1000000", "max: 10")
    assert narrowed != BINDING
    project.write(examples=EXAMPLE, binding=narrowed, more=INVARIANT)

    confirm_binding(project.root, "pricing.md", "c1")

    entry = property_entry(project)  # O4.14
    assert all(int(case["n"]) <= 10 for sequence in entry["replay"].get("i1", []) for case in sequence["cases"])
    check(project, double)
    assert property_entry(project) is None


@pytest.mark.parametrize("keep", [(), ("d1",)], ids=["unticked", "ticked"])
def test_confirm_text_dates_earlier_passes_and_keeps_only_ticked_decisions(project, keep):
    project.write(examples=ANSWERED, more=DECISIONS)
    project.check(right())
    project.spec.write_text(SPEC_TEXT.replace("10%", "15%"), encoding="utf-8")

    confirm_text(project.root, "pricing.md", ["c1"], keep=keep)

    (clause,) = load_ledger(project.ledger).clauses
    status = project.status()
    assert clause.text == NEW_TEXT  # Q-167
    assert "out of date" in status.line  # O7.3
    (decision,) = load_ledger(project.ledger).decisions
    assert ("stale" in decision.fields) is (not keep)
    (project.root / ".spec-ledger" / "evidence.yaml").unlink()
    assert (project.status().headline == "human_confirmed") is bool(keep)


def test_confirm_overlapping_a_check_keeps_both_changes(project):
    deleted_failure(project)
    second = DEMO_EXAMPLE.replace("id: e1", "id: e3")
    project.write(examples=SECOND_EXAMPLE + second)
    confirming = wrong(
        before_reply=lambda: confirm_removed_check(project.root, "pricing.md", "c1", "e1")
    )

    project.check(confirming)

    assert failed_names(project) == [("c1", ["e2", "e3"])]  # O7.4


@pytest.fixture
def server(project):
    found = make_server(project.root, runner=FunctionRunner(double))
    thread = threading.Thread(target=found.serve_forever, daemon=True)
    thread.start()
    yield found
    found.shutdown()
    found.server_close()


def post(server, path, fields, token=None, headers=()):
    host, port = server.server_address[:2]
    body = urllib.parse.urlencode({**fields, **({"token": token} if token else {})}).encode()
    request = urllib.request.Request(f"http://{host}:{port}{path}", data=body, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


FIELDS = {"spec": "pricing.md", "clause": "c1", "name": "e1"}


@pytest.mark.parametrize(
    "request_with",
    [
        pytest.param({}, id="no-token"),
        pytest.param({"token": "wrong"}, id="wrong-token"),
        pytest.param({"headers": {"Host": "example.com"}, "token": "right"}, id="another-host-name"),
        pytest.param({"headers": {"Origin": "http://example.com"}, "token": "right"}, id="another-origin"),
    ],
)
def test_page_request_that_is_not_from_the_page_is_refused(project, server, request_with):
    deleted_failure(project)
    if request_with.get("token") == "right":
        request_with = {**request_with, "token": server.token}

    status = post(server, "/confirm/removed-check", FIELDS, **request_with)

    assert status == 403  # O7.5
    assert failed_names(project) == [("c1", ["e1", "e2"])]


def test_page_request_with_the_token_confirms(project, server):
    deleted_failure(project)

    status = post(server, "/confirm/removed-check", FIELDS, token=server.token)

    assert (status, failed_names(project)) == (200, [("c1", ["e2"])])
    assert server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize("command", ["confirm", "answer"])
def test_command_line_has_no_command_that_confirms_or_answers(command):
    with pytest.raises(SystemExit) as stopped:
        main([command])

    assert stopped.value.code == 2  # O7.5
