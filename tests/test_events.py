"""The local event log (Q-195): what is written, by whom, and that it never gets in the way."""

import json
import urllib.error
import urllib.parse
import urllib.request
import threading
from datetime import UTC, datetime

import pytest
from support import DEMO_EXAMPLE, Project, right

from spec_ledger.cli import main
from spec_ledger.events import log_event
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.ambiguity.questions import Question, store_search
from spec_ledger.runners.runner import CannotStart
from spec_ledger.review.server import make_server

WITNESS = {"tier": "gold", "subtotal": "200.00", "coupon_pct": "21"}
READINGS = ({"total": "142.00", "discount": "58.00"}, {"total": "143.00", "discount": "57.00"})
NOON = datetime(2026, 12, 5, 12, tzinfo=UTC)


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def logged(root):
    path = root / ".spec-ledger" / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_log_event_appends_one_object_per_line_without_empty_fields(tmp_path):
    log_event(tmp_path, "skip", "page", clock=lambda: NOON, spec="a.md", clause=None)
    log_event(tmp_path, "check", "other", clock=lambda: NOON)

    assert logged(tmp_path) == [
        {"at": "2026-12-05T12:00:00+00:00", "event": "skip", "by": "page", "spec": "a.md"},
        {"at": "2026-12-05T12:00:00+00:00", "event": "check", "by": "other"},
    ]


def test_log_event_that_cannot_be_written_does_not_raise(tmp_path):
    (tmp_path / ".spec-ledger").write_text("in the way", encoding="utf-8")

    log_event(tmp_path, "check", "other")

    assert (tmp_path / ".spec-ledger").read_text(encoding="utf-8") == "in the way"


@pytest.mark.parametrize(("terminal", "by"), [(True, "terminal"), (False, "other")])
def test_main_check_logs_each_result_and_who_ran_it(project, monkeypatch, terminal, by):
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal, raising=False)

    main(["check", str(project.root)], runner=right())

    (event,) = logged(project.root)
    assert (event["event"], event["by"], event["spec"], event["clause"], event["result"]) == (
        "check", by, "pricing.md", "c1", "pass",
    )  # fmt: skip


@pytest.mark.parametrize(("spec_exists", "result"), [(True, "ok"), (False, "failed")])
def test_main_init_logs_the_started_install_and_how_it_went(tmp_path, spec_exists, result):
    (tmp_path / "src").mkdir()
    if spec_exists:
        (tmp_path / "a.md").write_text("A rule.\n", encoding="utf-8")

    main(["init", str(tmp_path), "--spec", "a.md", "--source", "src"])

    assert [(event["event"], event["result"]) for event in logged(tmp_path)] == [("init", result)]


class SameCandidate:
    identity = "fake"

    def sample(self, prompt):
        raise RuntimeError("not reached")


def test_main_search_that_is_declined_logs_nothing(project, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "n")

    main(["search", str(project.root)], sampler=SameCandidate())

    assert not (project.root / ".spec-ledger" / "events.jsonl").exists()


@pytest.fixture
def page(project):
    """Fetch and post as the review page does."""
    project.write(examples=DEMO_EXAMPLE)
    store_search(project.root, "pricing.md", "c1", load_ledger(project.ledger), [Question(WITNESS, READINGS)])
    server = make_server(project.root, runner=right())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = server.url.split("/?")[0]

    class Browser:
        def get(self, path, **query):
            query = urllib.parse.urlencode({**query, "token": server.token})
            with urllib.request.urlopen(f"{base}{path}?{query}", timeout=10) as response:
                return response.read().decode()

        def post(self, path, **fields):
            body = urllib.parse.urlencode({**fields, "token": server.token}).encode()
            try:
                with urllib.request.urlopen(f"{base}{path}", data=body, timeout=10) as response:
                    return response.read().decode()
            except urllib.error.HTTPError as error:
                return error.read().decode()

    yield Browser()
    server.shutdown()
    server.server_close()


def shown_digest(html):
    return html.split('name="seen" value="')[1].split('"')[0]


def test_page_logs_the_question_shown_and_its_answer_without_spec_text_or_values(project, page):
    digest = shown_digest(page.get("/questions"))

    page.post("/answer", spec="pricing.md", clause="c1", number=0, seen=digest, outcome="either")

    shown, answered = logged(project.root)[:2]
    assert (shown["event"], shown["by"], shown["question"]) == ("question_shown", "page", digest)
    assert (answered["event"], answered["answer"], answered["question"]) == ("answer", "either", digest)
    text = (project.root / ".spec-ledger" / "events.jsonl").read_text(encoding="utf-8")
    assert "Gold members" not in text and "200.00" not in text


def test_page_logs_a_skip(project, page):
    html = page.get("/questions")
    link = html.split('">Skip</a>')[0].rsplit('href="', 1)[1].replace("&amp;", "&")
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(link).query))
    query.pop("token")

    page.get("/questions", **query)

    (skip,) = [event for event in logged(project.root) if event["event"] == "skip"]
    assert (skip["spec"], skip["clause"], skip["question"]) == ("pricing.md", "c1", shown_digest(html))


def test_page_refused_answer_logs_no_answer(project, page):
    page.post("/answer", spec="pricing.md", clause="c1", number=0, seen="another", outcome="either")

    assert "answer" not in [event["event"] for event in logged(project.root)]


def test_page_logs_which_decision_an_answer_wrote_and_which_was_removed(project, page):
    digest = shown_digest(page.get("/questions"))

    page.post("/answer", spec="pricing.md", clause="c1", number=0, seen=digest, outcome="either")
    page.post("/decision/remove", spec="pricing.md", decision="d1")

    events = [(e["event"], e.get("decision")) for e in logged(project.root)]
    assert ("answer", "d1") in events and ("decision_removed", "d1") in events


class Unavailable:
    identity = "fake"

    def sample(self, prompt):
        raise CannotStart("no sign-in")


def test_main_check_that_cannot_start_is_logged(tmp_path):
    main(["check", str(tmp_path)])

    assert [(e["event"], e["result"]) for e in logged(tmp_path)] == [("check", "not_started")]
