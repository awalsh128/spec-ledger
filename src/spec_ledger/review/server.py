"""Serve the review page on the loopback address, to whoever holds this run's token."""

import json
import secrets
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import parse_qs, urlsplit

from spec_ledger.config import ConfigError, load_config
from spec_ledger.doctor import Check, MachineProbe, Probe, has_blocking_failure, run_doctor
from spec_ledger.events import PAGE, log_event
from spec_ledger.judging.checks import check_project, checked_count
from spec_ledger.judging.failures import FailuresError
from spec_ledger.review.answers import Answer, answer_question, remove_decision
from spec_ledger.review.bindings import binding_from_form, save_binding
from spec_ledger.review.confirm import (
    confirm_binding,
    confirm_removed_check,
    confirm_removed_clause,
    confirm_text,
)
from spec_ledger.review.examples import ExampleOutcome, SubmitOnce, add_example
from spec_ledger.review.pages import Page, form_lines
from spec_ledger.review.proposals import accept_proposal, discard_proposal, discard_proposals
from spec_ledger.runners.runner import CannotStart, Runner
from spec_ledger.setup import AGENT_LINE, check_choices, init_project
from spec_ledger.spec.ledger import LedgerError
from spec_ledger.start import DONE, FAILED, SKIPPED, Said, mark

LOOPBACK = "127.0.0.1"
FORM_LIMIT = 1_000_000
REASON_SHOWN = 300  # characters of a runner's reason put on the page
HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
    "frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
}


class ReviewServer(ThreadingHTTPServer):
    """The review page's server, with a token drawn for this run."""

    daemon_threads = True

    def __init__(
        self,
        root: Path,
        runner: Runner | None = None,
        port: int = 0,
        probe: Probe | None = None,
        checks: list[Check] | None = None,
    ):
        super().__init__((LOOPBACK, port), _Request)
        self.root = root
        self.token = secrets.token_urlsafe(32)
        self.runner = runner
        self.once = SubmitOnce()
        self.page = Page(root, self.token, runner, self.once, probe or MachineProbe(), checks)

    @property
    def url(self) -> str:
        return f"http://{LOOPBACK}:{self.server_address[1]}/?token={self.token}"


def make_server(
    root: Path,
    runner: Runner | None = None,
    port: int = 0,
    probe: Probe | None = None,
    checks: list[Check] | None = None,
) -> ReviewServer:
    """`probe` is the machine `doctor` asks when the person presses Check again (the real one by default);
    `checks` is a doctor result already run, shown until then."""
    return ReviewServer(root, runner, port, probe, checks)


class _Request(BaseHTTPRequestHandler):
    server: ReviewServer  # pyright: ignore[reportIncompatibleVariableOverride]

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if not self._from_this_page(query):
            self._send(HTTPStatus.FORBIDDEN, "refused")
            return
        self._log_skip(query)
        self._show(url.path, HTTPStatus.OK, fields=query)

    def _log_skip(self, query: dict) -> None:
        if "skip" not in query:
            return
        spec, clause = query.get("spec", [None])[0], query.get("clause", [None])[0]
        log_event(self.server.root, "skip", PAGE, spec=spec, clause=clause, question=query["skip"][0])

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or int(length) > FORM_LIMIT:
            self._send(HTTPStatus.BAD_REQUEST, "refused")
            return
        form = parse_qs(self.rfile.read(int(length)).decode(errors="replace"))
        if not self._from_this_page(form):
            self._send(HTTPStatus.FORBIDDEN, "refused")
            return
        path = urlsplit(self.path).path
        action = ACTIONS.get(path)
        if action is None:
            self._send(HTTPStatus.NOT_FOUND, "no such action")
            return
        claimed = None  # the form's one-use token, once this request has spent it
        try:
            spec = form["spec"][0] if action.for_spec else None
            # Only a configured spec, so a form cannot name another file.
            if spec is not None and spec not in load_config(self.server.root).specs:
                raise ValueError(f"not a configured spec: {spec}")
            nonce = form.get("nonce", [None])[0]
            if nonce is not None and not self.server.once.use(nonce):
                raise ValueError("this form was already submitted, or has expired; look at the page again")
            claimed = nonce
            written = action.write(self.server.page, spec, form)
        except (ValueError, KeyError, LedgerError, FailuresError, ConfigError, OSError, CannotStart) as error:
            if claimed is not None:
                self.server.once.give_back(
                    claimed
                )  # nothing was written: the person may fix the form and send it again
            # The form is shown again as the person filled it, so they can correct it.
            reason = f"the form is missing {error.args[0]}" if isinstance(error, KeyError) else error
            self._show(action.view, HTTPStatus.BAD_REQUEST, f"Nothing was written: {reason}", fields=form)
            return
        if action.event:
            _log_action(self.server.root, path, action.event, spec, form, written)
        self._show(action.view, HTTPStatus.OK, _said_after(written))

    def _from_this_page(self, fields: dict) -> bool:
        """The token, and a Host and Origin that are this server, so no other site can ask."""
        port = self.server.server_address[1]
        hosts = (f"{LOOPBACK}:{port}", f"localhost:{port}")
        origin = self.headers.get("Origin")
        token = fields.get("token", [""])[0]
        return (
            self.headers.get("Host") in hosts
            and (origin is None or origin in [f"http://{host}" for host in hosts])
            and secrets.compare_digest(token.encode(), self.server.token.encode())
        )

    def _show(self, path: str, status: HTTPStatus, message: str = "", fields: dict | None = None) -> None:
        try:
            body = self.server.page.render(path, message, fields)
        except (ConfigError, LedgerError, FailuresError, OSError, UnicodeDecodeError) as error:
            self._send(HTTPStatus.INTERNAL_SERVER_ERROR, f"cannot show the page: {type(error).__name__}")
            return
        self._send(status, body)

    def _send(self, status: HTTPStatus, body: str) -> None:
        content = body.encode()
        self.send_response(status)
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        pass  # a request line holds the token


def _answer(page: Page, spec: str, form: dict) -> str:
    third = {
        name.removeprefix("third."): values[0] for name, values in form.items() if name.startswith("third.")
    }
    reading = form.get("reading", [None])[0]
    answer = Answer(form["outcome"][0], None if reading is None else int(reading), third or None)
    clause = form.get("for", form["clause"])[0]
    return answer_question(
        page.root, spec, form["clause"][0], int(form["number"][0]), answer, form["seen"][0], clause
    )


def _log_action(root: Path, path: str, event: str, spec: str | None, form: dict, written: object) -> None:
    """What the person did on the page, once it is written."""
    clause = form.get("for", form.get("clause", [None]))[0]
    if event == "answer":
        third = any(name.startswith("third.") for name in form)
        answer = "third" if third else form["outcome"][0]
        log_event(
            root, event, PAGE, spec=spec, clause=clause, answer=answer, question=form["seen"][0],
            decision=written,
        )  # fmt: skip
    elif event == "confirm":
        kind = path.removeprefix("/confirm/")
        for each in form.get("clause", []):
            log_event(root, event, PAGE, spec=spec, clause=each, kind=kind)
    else:
        edited = bool(form.get("text", [""])[0]) if event == "proposal_accepted" else None
        removed = form.get("decision", [None])[0]
        log_event(
            root,
            event,
            PAGE,
            spec=spec,
            clause=clause,
            decision=removed,
            edited=edited,
            step=form.get("step", [None])[0],
        )


def _add_example(page: Page, spec: str, form: dict) -> ExampleOutcome:
    """The page's `given.<input>` and `expect.<output>` fields; a whitespace-only `expect.raises` box
    means not expecting an error."""
    given = {
        name.removeprefix("given."): values[0] for name, values in form.items() if name.startswith("given.")
    }
    expect = {
        name.removeprefix("expect."): values[0] for name, values in form.items() if name.startswith("expect.")
    }
    if not expect.get("raises", "x").strip():
        del expect["raises"]
    return add_example(page.root, spec, form["clause"][0], given, expect, page.runner)


def _skip_step(page: Page, spec: None, form: dict) -> Said:
    """Remember that the person skipped a step. Writes only the progress file."""
    step = form["step"][0]
    mark(page.root, step, SKIPPED)
    return Said(f"Skipped {step}.")


def _first_check(page: Page, spec: None, form: dict) -> Said:
    """Run the checks as `check` does, writing the evidence and failures files it always writes."""
    checks = check_project(page.root, runner=page.runner)
    for each in checks:
        log_event(page.root, "check", PAGE, spec=each.spec, clause=each.clause, result=each.result)
    return Said(f"Checked {checked_count(checks)} clause(s). The Ledger view gives each one's status.")


def _rerun_doctor(page: Page, spec: None, form: dict) -> Said:
    """Run `doctor` again and show its result.

    Reads the machine; writes only the progress file and the log."""
    assert page.probe is not None  # the server always gives its page a probe
    checks = run_doctor(page.root, page.probe)
    page.checks = checks
    blocked = has_blocking_failure(checks)
    mark(page.root, "doctor", FAILED if blocked else DONE)
    log_event(page.root, "doctor", PAGE, result="failed" if blocked else "ok")
    failed = sum(check.status == "failed" for check in checks)
    return Said(
        f"Checked this machine again: {failed} check(s) failed."
        if failed
        else "Checked this machine again: all ok."
    )


def _write_config(page: Page, spec: None, form: dict) -> Said:
    """Write the configuration as `init --detect` does: the same checks, the same file,
    never over one that exists.
    `specs` and `source_roots` hold one entry per line."""
    root, specs, roots = page.root, form_lines(form, "specs"), form_lines(form, "source_roots")
    try:
        check_choices(root, specs, roots)
        path = init_project(root, specs, roots)
    except (ValueError, ConfigError, OSError):
        log_event(root, "init", PAGE, result="failed", detected=True)
        raise
    log_event(root, "init", PAGE, result="ok", detected=True)
    return Said(
        f"Wrote {path.name}. Review it and commit it. "
        f"Add this line to your agent instructions yourself: {AGENT_LINE}"
    )


def _said_after(written: object) -> str:
    if isinstance(written, Said):
        return written.text
    if isinstance(written, ExampleOutcome):
        reason = f" ({written.reason[:REASON_SHOWN]})" if written.reason else ""
        return (
            f"Example {written.example} written as typed; running it once: {written.result}{reason}. "
            "That is one example, not a status: the Ledger view and `report` give the status, "
            "with its evidence. "
            "Review the change and commit it."
        )
    return "Written. Review the change and commit it."


def _save_binding(page: Page, spec: str, form: dict) -> None:
    """The binding as JSON in one field, or as the page's separate form fields."""
    try:
        binding = json.loads(form["binding"][0]) if "binding" in form else binding_from_form(form)
    except RecursionError as error:
        raise ValueError("the binding is nested too deeply") from error
    save_binding(page.root, spec, form["clause"][0], binding)


class _Action(NamedTuple):
    """What one form on the page does."""

    write: Callable[[Page, Any, dict], object]  # given the page, the spec and the form's fields
    view: str  # shown afterwards
    event: str  # logged once it is written, or "" when `write` logs the outcome itself, failed ones included
    for_spec: bool = True  # False for one on the whole project, which gets None for the spec


ACTIONS = {
    "/answer": _Action(_answer, "/questions", "answer"),
    "/decision/remove": _Action(
        lambda page, spec, f: remove_decision(page.root, spec, f["decision"][0]),
        "/questions",
        "decision_removed",
    ),
    "/accept": _Action(
        lambda page, spec, f: accept_proposal(page.root, spec, f["hash"][0], f.get("text", [""])[0]),
        "/clauses",
        "proposal_accepted",
    ),
    "/binding/save": _Action(_save_binding, "/clauses", "binding_saved"),
    "/example/add": _Action(_add_example, "/clauses", "example_added"),
    "/setup/skip": _Action(_skip_step, "/setup", "setup_skipped", for_spec=False),
    "/setup/check": _Action(_first_check, "/setup", "setup_check", for_spec=False),
    "/setup/doctor": _Action(_rerun_doctor, "/setup", "", for_spec=False),
    "/setup/config": _Action(_write_config, "/setup", "", for_spec=False),
    "/discard": _Action(
        lambda page, spec, f: discard_proposal(page.root, spec, f["hash"][0]),
        "/clauses",
        "proposal_discarded",
    ),
    "/discard-all": _Action(
        lambda page, spec, f: discard_proposals(page.root, spec, f["hash"]), "/clauses", "proposal_discarded"
    ),
    "/confirm/text": _Action(
        lambda page, spec, f: confirm_text(
            page.root, spec, f["clause"], f.get("keep", ()), {c: f[f"seen.{c}"][0] for c in f["clause"]}
        ),
        "/clauses",
        "confirm",
    ),
    "/confirm/binding": _Action(
        lambda page, spec, f: confirm_binding(page.root, spec, f["clause"][0], f["seen"][0]), "/", "confirm"
    ),
    "/confirm/removed-check": _Action(
        lambda page, spec, f: confirm_removed_check(page.root, spec, f["clause"][0], f["name"][0]),
        "/",
        "confirm",
    ),
    "/confirm/removed-clause": _Action(
        lambda page, spec, f: confirm_removed_clause(page.root, spec, f["clause"][0]), "/", "confirm"
    ),
}
