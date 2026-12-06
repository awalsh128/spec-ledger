"""Q-325: `spec-ledger start` and its Set up page never decide anything for the person.

The non-page path (`start --yes --json`) is for agents and CI. It may write the configuration and the disposable
`.spec-ledger/` state, and it may run the checks. It never accepts a clause, writes or confirms a binding, writes an
example or a decision, or changes a status. The page's Set up view writes only `.spec-ledger/start.json` when the
person skips a step, and needs the page token to do even that.

New public surface these tests pin:
  main(["start", PROJECT, "--yes", "--json"], runner=...) -> exit code; prints {"steps": [{"name", "status"}, ...]}
      step names include "doctor", "config" and "check"; status is done, skipped, pending or failed.
      A blocking `doctor` failure exits 1 and writes nothing.
  POST /setup/skip, fields: step (a step name); needs the token; shows "/setup"
  GET /setup, the Set up view
"""

import hashlib
import json
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest
from conftest import DEMO_EXAMPLE
from projects import SPEC_TEXT, Project, right

from spec_ledger.cli import main
from spec_ledger.doctor import CommandResult
from spec_ledger.review.server import make_server
from spec_ledger.spec.ledger import load_ledger

SECRET_TEXT = "Zebra-quartz-7731 members get 10% off."
LEDGER_FILES = ("pricing.ledger.yaml", "pricing.failures.yaml")


class HealthyMachine:
    """Every doctor check passes, so tests do not depend on this machine's Docker."""

    def run(self, command):
        return CommandResult(0, "")

    def can_reach(self, host, port):
        return True


@pytest.fixture(autouse=True)
def healthy_machine(monkeypatch):
    monkeypatch.setattr("spec_ledger.cli.MachineProbe", HealthyMachine)


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


def start(project, runner=None, *flags):
    return main(["start", str(project.root), "--yes", "--json", *flags], runner=runner or right())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def records(project):
    """Every file a person writes records in, as it is now."""
    return {name: digest(project.root / name) for name in LEDGER_FILES}


def steps(capsys):
    return {step["name"]: step["status"] for step in json.loads(capsys.readouterr().out)["steps"]}


# --- the non-page path ------------------------------------------------------------------------------


def test_start_yes_on_a_project_with_no_configuration_writes_it_and_nothing_a_person_confirms(tmp_path, capsys):
    root = tmp_path / "bare"
    (root / "src").mkdir(parents=True)
    (root / "specs" / "a").mkdir(parents=True)
    (root / "specs" / "a" / "spec.md").write_text(SPEC_TEXT, encoding="utf-8")
    (root / "src" / "x.py").write_text("", encoding="utf-8")

    exit_code = main(["start", str(root), "--yes", "--json"], runner=right())

    assert exit_code == 0
    assert (root / "spec-ledger.yaml").exists()
    assert not list(root.rglob("*.ledger.yaml")) and not list(root.rglob("*.failures.yaml"))
    assert steps(capsys)["config"] == "done"


def test_start_yes_leaves_a_proposed_clause_unaccepted(project):
    project.write(clause=False)
    before = records(project)

    start(project)

    assert records(project) == before
    assert load_ledger(project.ledger).clauses == ()


def test_start_yes_leaves_every_record_file_byte_identical_for_a_confirmed_project(project):
    before = records(project)

    start(project)

    assert digest(project.ledger) == before["pricing.ledger.yaml"]


def test_start_yes_does_not_change_a_clauses_status(project):
    project.check(right())
    status_before = project.status(right())

    start(project)

    assert project.status(right()) == status_before


def test_start_yes_does_not_confirm_an_unconfirmed_binding_and_runs_nothing(project):
    project.write(examples=DEMO_EXAMPLE)
    text = project.ledger.read_text(encoding="utf-8")
    project.ledger.write_text("".join(line for line in text.splitlines(True) if "confirmed:" not in line), encoding="utf-8")
    runner = right()

    start(project, runner)

    assert load_ledger(project.ledger).clauses[0].binding.confirmed is None
    assert runner.requests == []
    assert project.status(runner).headline == "unchecked"


def test_start_yes_writes_no_example_or_decision(project):
    project.write(examples="")

    start(project)

    ledger = load_ledger(project.ledger)
    assert (ledger.examples, ledger.decisions) == ((), ())


def test_start_with_a_blocking_doctor_failure_exits_1_and_writes_nothing(project, monkeypatch, capsys):
    class NoDocker(HealthyMachine):
        def run(self, command):
            return CommandResult(1, "daemon down") if command[0] == "docker" else CommandResult(0, "")

    monkeypatch.setattr("spec_ledger.cli.MachineProbe", NoDocker)
    before = records(project)
    (project.root / "spec-ledger.yaml").unlink()

    exit_code = start(project)

    assert exit_code == 1
    assert not (project.root / "spec-ledger.yaml").exists() and records(project) == before
    assert steps(capsys)["doctor"] == "failed"


@pytest.mark.parametrize("flag", ["--confirm", "--accept", "--bind"])
def test_start_has_no_option_that_confirms_accepts_or_binds(project, flag):
    with pytest.raises(SystemExit) as stopped:
        main(["start", str(project.root), "--yes", flag])

    assert stopped.value.code == 2


def test_start_logs_steps_without_spec_text_or_values(tmp_path):
    root = tmp_path / "p"
    project = Project(root)
    project.spec.write_text(f"# Pricing\n\n{SECRET_TEXT}\n", encoding="utf-8")

    start(project)

    log = (root / ".spec-ledger" / "events.jsonl").read_text(encoding="utf-8")
    assert "start" in log and "Zebra" not in log and "200.00" not in log


# --- the Set up page --------------------------------------------------------------------------------


@pytest.fixture
def server(project):
    found = make_server(project.root, runner=right())
    thread = threading.Thread(target=found.serve_forever, daemon=True)
    thread.start()
    yield found
    found.shutdown()
    found.server_close()


def request(server, path, form=None, token=True):
    host, port = server.server_address[:2]
    if form is None:
        data, url = None, f"http://{host}:{port}{path}?token={server.token}"
    else:
        body = {**form, **({"token": server.token} if token else {})}
        data, url = urllib.parse.urlencode(body).encode(), f"http://{host}:{port}{path}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def test_page_setup_view_lists_the_steps(server):
    status, body = request(server, "/setup")

    assert status == 200 and "Set up" in body and "check" in body


def test_page_skip_without_the_token_writes_nothing(project, server):
    before = records(project)

    status, _ = request(server, "/setup/skip", {"step": "check"}, token=False)

    assert status == 403
    assert records(project) == before and not (project.root / ".spec-ledger" / "start.json").exists()


def test_page_skip_writes_only_the_progress_file(project, server):
    before = records(project)

    status, _ = request(server, "/setup/skip", {"step": "check"})

    assert status == 200 and records(project) == before
    assert json.loads((project.root / ".spec-ledger" / "start.json").read_text(encoding="utf-8"))


def test_page_skip_of_a_step_that_does_not_exist_is_refused(project, server):
    status, _ = request(server, "/setup/skip", {"step": "format-the-disk"})

    assert status == 400 and not (project.root / ".spec-ledger" / "start.json").exists()


def test_page_setup_progress_is_read_from_the_files_not_only_the_saved_state(project, server):
    first = request(server, "/setup")[1]
    (project.root / ".spec-ledger").mkdir(exist_ok=True)
    (project.root / ".spec-ledger" / "start.json").unlink(missing_ok=True)

    assert request(server, "/setup")[1] == first
