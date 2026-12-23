"""`start`: steps read from the files, the guided path, and the progress file."""

import json

import pytest

from spec_ledger.cli import main
from spec_ledger.start import DONE, FAILED, PENDING, SKIPPED, STEPS, files_to_commit, mark, step_states
from support import BINDING, INVARIANT, FunctionRunner, Project, double
from test_doctor import FakeMachine

SPEC = "# Pricing\n\n- Gold members get 10% off.\n"


@pytest.fixture(autouse=True)
def healthy(monkeypatch):
    monkeypatch.setattr("spec_ledger.cli.MachineProbe", lambda: FakeMachine())
    monkeypatch.setattr(
        "spec_ledger.cli.run_doctor",
        lambda project, probe: __import__("spec_ledger.doctor", fromlist=["x"]).run_doctor(
            project, probe, (3, 12)
        ),
    )


@pytest.fixture
def project(tmp_path):
    (tmp_path / "specs" / "a").mkdir(parents=True)
    (tmp_path / "specs" / "a" / "spec.md").write_text(SPEC, encoding="utf-8")
    (tmp_path / "src").mkdir()
    return tmp_path


def by_name(steps):
    return {step.name: step.status for step in steps}


def test_step_states_bare_project_has_everything_pending(project):
    assert set(by_name(step_states(project, checked=False)).values()) == {PENDING}


def test_step_states_after_config_marks_config_done_and_clauses_pending(project):
    main(["init", str(project), "--detect", "--yes"])

    states = by_name(step_states(project, checked=False))

    assert states["config"] == DONE and states["clauses"] == PENDING


def test_step_states_checked_marks_check_done(project):
    main(["init", str(project), "--detect", "--yes"])

    assert by_name(step_states(project, checked=True))["check"] == DONE


def test_mark_skipped_is_remembered(project):
    main(["init", str(project), "--detect", "--yes"])
    mark(project, "search", SKIPPED)
    mark(project, "clauses", SKIPPED)

    states = by_name(step_states(project, checked=False))

    assert states["search"] == SKIPPED and states["clauses"] == SKIPPED and states["config"] == DONE


def test_step_states_a_saved_done_for_a_derived_step_does_not_outlive_its_files(project):
    main(["init", str(project), "--detect", "--yes"])
    import json as _json

    (project / ".spec-ledger" / "start.json").write_text(
        _json.dumps({"check": "done", "clauses": "done"}), encoding="utf-8"
    )

    states = by_name(step_states(project, checked=False))

    assert states["check"] == PENDING and states["clauses"] == PENDING


@pytest.mark.parametrize("step", ["doctor", "config", "finish"])
def test_mark_skipped_for_a_step_that_cannot_be_skipped_is_refused(project, step):
    with pytest.raises(ValueError):
        mark(project, step, SKIPPED)


def test_mark_unknown_step_is_refused(project):
    with pytest.raises(ValueError):
        mark(project, "nonsense", SKIPPED)


def test_step_states_unreadable_progress_file_is_ignored(project):
    main(["init", str(project), "--detect", "--yes"])
    (project / ".spec-ledger" / "start.json").write_text("not json", encoding="utf-8")

    assert by_name(step_states(project, checked=False))["config"] == DONE


def test_files_to_commit_lists_the_configuration_and_existing_records(project):
    main(["init", str(project), "--detect", "--yes"])
    (project / "specs" / "a" / "spec.ledger.yaml").write_text("version: 1\n", encoding="utf-8")

    assert files_to_commit(project) == ["spec-ledger.yaml", "specs/a/spec.ledger.yaml"]


def test_main_start_json_reports_each_step_in_order(project, capsys):
    exit_code = main(["start", str(project), "--yes", "--json"], runner=_NoRun())

    document = json.loads(capsys.readouterr().out)
    assert exit_code == 0 and document["ok"] is True
    assert [step["name"] for step in document["steps"]] == ["doctor", "config", "check"]
    assert set(STEPS) >= {step["name"] for step in document["steps"]}


def test_main_start_json_without_yes_and_without_configuration_refuses_to_write(project, capsys):
    exit_code = main(["start", str(project), "--json"], runner=_NoRun())

    assert exit_code == 1
    assert not (project / "spec-ledger.yaml").exists()
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_main_start_json_keeps_stdout_to_the_json_alone(project, capsys):
    main(["start", str(project), "--yes", "--json"], runner=_NoRun())

    json.loads(capsys.readouterr().out)  # raises when anything else was printed


def test_main_start_failed_first_check_is_a_failed_step(project, capsys, monkeypatch):
    from spec_ledger.runners.runner import CannotStart

    def cannot(project, runner):
        raise CannotStart("Docker is not available")

    monkeypatch.setattr("spec_ledger.cli.check_project", cannot)

    exit_code = main(["start", str(project), "--yes", "--json"], runner=_NoRun())

    steps = {step["name"]: step["status"] for step in json.loads(capsys.readouterr().out)["steps"]}
    assert exit_code == 1 and steps["check"] == FAILED


class _NoRun:
    """A runner that is never asked: these projects have no examples."""

    run_root = "/run/source"
    source_modules = ()
    code_hash = ""
    build_hash = ""

    def environment_hash(self):
        return "image"

    def run(self, requests, seeds):
        raise AssertionError("nothing should run")


def test_main_start_json_failing_doctor_says_why(project, capsys, monkeypatch):
    monkeypatch.setattr("spec_ledger.cli.MachineProbe", lambda: FakeMachine(docker=None))

    main(["start", str(project), "--yes", "--json"], runner=_NoRun())

    document = json.loads(capsys.readouterr().out)
    assert any(check["name"] == "docker" and check["fix"] for check in document["doctor_checks"])


def test_main_start_json_reports_what_the_check_found(project, capsys):
    main(["start", str(project), "--yes", "--json"], runner=_NoRun())

    assert "results" in json.loads(capsys.readouterr().out)


@pytest.fixture
def bound(tmp_path):
    """A project whose one clause has an example, of n = 1, and an invariant."""
    project = Project(tmp_path / "bound")
    example = "  - { id: e1, clause: c1, given: { n: 1 }, expect: { out: 2 }, source: human }\n"
    project.write(examples=example, binding=BINDING, more=INVARIANT)
    return project


def test_main_start_yes_failing_invariant_exits_1_as_check_does(bound, capsys):
    passes_only_the_example = FunctionRunner(lambda n: n * 2 if n == 1 else n)

    exit_code = main(["start", str(bound.root), "--yes", "--json"], runner=passes_only_the_example)

    document = json.loads(capsys.readouterr().out)
    assert exit_code == 1 and document["ok"] is False
    assert document["results"] == {"pass": 1, "fail": 1}


def test_main_start_yes_record_error_exits_1_and_says_why(bound, capsys):
    (bound.root / "stray.ledger.yaml").write_text(bound.ledger.read_text(encoding="utf-8"), encoding="utf-8")

    exit_code = main(["start", str(bound.root), "--yes", "--json"], runner=FunctionRunner(double))

    output = capsys.readouterr()
    assert exit_code == 1 and json.loads(output.out)["ok"] is False
    assert "stray.ledger.yaml" in output.err


def test_main_start_yes_counts_no_clause_for_a_spec_without_a_ledger(project, capsys):
    main(["start", str(project), "--yes"], runner=_NoRun())

    assert "Checked 0 clause(s)." in capsys.readouterr().out


class _PageServer:
    """Stands in for the review server: records how it was made and stops at once, as Ctrl-C would."""

    made: list = []

    def __init__(self, project, runner=None, port=0, checks=None):
        _PageServer.made.append({"project": project, "checks": checks})
        self.url = "http://127.0.0.1:1/?token=t"

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return False

    def serve_forever(self):
        raise KeyboardInterrupt


def test_main_start_guided_without_configuration_leaves_writing_it_to_the_page(project, capsys, monkeypatch):
    _PageServer.made = []
    monkeypatch.setattr("spec_ledger.cli.make_server", _PageServer)
    monkeypatch.setattr("builtins.input", lambda question: pytest.fail(f"asked in the terminal: {question}"))

    exit_code = main(["start", str(project)], runner=_NoRun())

    assert exit_code == 0
    assert not (project / "spec-ledger.yaml").exists()
    assert "Set up page" in capsys.readouterr().out
    assert [check.name for check in _PageServer.made[0]["checks"]][:3] == ["python", "git", "docker"]
