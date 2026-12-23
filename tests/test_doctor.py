"""`doctor`: each failure names its fix, JSON and exit code follow blocking failures."""

import json

import pytest

from spec_ledger.cli import main
from spec_ledger.doctor import (
    REGISTRY_HOST,
    CommandResult,
    checks_as_json,
    format_checks,
    has_blocking_failure,
    run_doctor,
)
from spec_ledger.runners.docker_runner import BASE_IMAGE

OK = CommandResult(0, "")
FAILED = CommandResult(1, "Cannot connect to the Docker daemon")
SUPPORTED = (3, 12)


class FakeMachine:
    """Answers by the command's first words; anything not listed cannot be started."""

    def __init__(
        self,
        git: CommandResult | None = OK,
        docker: CommandResult | None = OK,
        image: CommandResult | None = OK,
        network: bool = True,
    ):
        self.answers = {"git": git, "docker version": docker, "docker image": image}
        self.network = network
        self.reached: list[str] = []

    def run(self, command):
        key = command[0] if command[0] == "git" else " ".join(command[:2])
        return self.answers[key]

    def can_reach(self, host, port):
        self.reached.append(host)
        return self.network


def by_name(checks):
    return {check.name: check for check in checks}


def test_run_doctor_healthy_machine_passes_everything(tmp_path):
    checks = run_doctor(tmp_path, FakeMachine(), SUPPORTED)

    assert [check.status for check in checks] == ["ok", "ok", "ok", "ok", "skipped"]
    assert not has_blocking_failure(checks)


def test_run_doctor_old_python_blocks_with_install_command(tmp_path):
    checks = by_name(run_doctor(tmp_path, FakeMachine(), (3, 11)))

    assert checks["python"].status == "failed" and checks["python"].blocking
    assert checks["python"].fix == "uv run --python 3.12 spec-ledger doctor"


def test_run_doctor_python_exactly_at_minimum_passes(tmp_path):
    assert by_name(run_doctor(tmp_path, FakeMachine(), (3, 12)))["python"].status == "ok"


def test_run_doctor_outside_git_repo_fails_without_blocking(tmp_path):
    checks = run_doctor(tmp_path, FakeMachine(git=FAILED), SUPPORTED)

    assert by_name(checks)["git"].fix == f"git -C {tmp_path} init"
    assert not has_blocking_failure(checks)


@pytest.mark.parametrize("docker", [FAILED, None], ids=["daemon-down", "not-installed"])
def test_run_doctor_unreachable_docker_blocks_and_skips_what_depends_on_it(tmp_path, docker):
    machine = FakeMachine(docker=docker)

    checks = by_name(run_doctor(tmp_path, machine, SUPPORTED))

    assert checks["docker"].status == "failed" and checks["docker"].blocking
    assert "docker version" in checks["docker"].fix
    assert ("install Docker" in checks["docker"].fix) == (docker is None)
    assert checks["image"].status == "skipped" and checks["network"].status == "skipped"
    assert machine.reached == []


def test_run_doctor_missing_image_with_network_offers_the_pull(tmp_path):
    machine = FakeMachine(image=FAILED)

    checks = run_doctor(tmp_path, machine, SUPPORTED)

    assert by_name(checks)["image"].fix == f"docker pull {BASE_IMAGE}"
    assert by_name(checks)["network"].status == "ok"
    assert has_blocking_failure(checks)  # the runner never pulls, so the image must be fetched first


def test_run_doctor_missing_image_without_direct_network_warns_but_the_image_blocks(tmp_path):
    checks = by_name(run_doctor(tmp_path, FakeMachine(image=FAILED, network=False), SUPPORTED))

    assert checks["network"].status == "failed" and not checks["network"].blocking
    assert checks["image"].blocking


def test_run_doctor_present_image_does_not_probe_the_network(tmp_path):
    machine = FakeMachine()

    run_doctor(tmp_path, machine, SUPPORTED)

    assert machine.reached == []


def test_format_checks_prints_a_fix_line_under_each_failure(tmp_path):
    checks = run_doctor(tmp_path, FakeMachine(image=FAILED, network=False), SUPPORTED)

    text = format_checks(checks)

    assert f"        fix: if `docker pull {BASE_IMAGE}` fails, check your connection or proxy" in text
    assert REGISTRY_HOST in text


def test_checks_as_json_reports_ok_and_each_check(tmp_path):
    checks = run_doctor(tmp_path, FakeMachine(docker=FAILED), SUPPORTED)

    document = checks_as_json(checks)

    assert document["ok"] is False
    assert {"name", "status", "blocking", "detail", "fix"} == set(document["checks"][0])


def test_main_doctor_json_prints_json_and_exits_by_blocking_failures(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("spec_ledger.cli.MachineProbe", lambda: FakeMachine(docker=FAILED))
    monkeypatch.setattr(
        "spec_ledger.cli.run_doctor", lambda project, probe: run_doctor(project, probe, SUPPORTED)
    )

    exit_code = main(["doctor", "--json", str(tmp_path)])

    assert exit_code == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_main_doctor_healthy_machine_exits_zero(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("spec_ledger.cli.MachineProbe", lambda: FakeMachine())
    monkeypatch.setattr(
        "spec_ledger.cli.run_doctor", lambda project, probe: run_doctor(project, probe, SUPPORTED)
    )

    assert main(["doctor", str(tmp_path)]) == 0


def write_cpp_project(root, *, build_file=None):
    (root / "src").mkdir()
    (root / "src" / "pricing.cpp").write_text("int price() { return 1; }\n", encoding="utf-8")
    if build_file:
        (root / "src" / build_file).write_text("project(pricing)\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text(
        "specs: [spec.md]\nsource_roots: [src]\nlimits:\n  case_seconds: 2\n  process_seconds: 600\n",
        encoding="utf-8",
    )
    (root / "spec.md").write_text("# Pricing\n", encoding="utf-8")


def test_run_doctor_cpp_project_with_a_build_file_reports_the_build_system(tmp_path):
    write_cpp_project(tmp_path, build_file="CMakeLists.txt")

    check = by_name(run_doctor(tmp_path, FakeMachine(), SUPPORTED))["build system"]

    assert check.status == "failed" and not check.blocking
    assert "src/CMakeLists.txt" in check.detail and "build system" in check.detail


def test_run_doctor_cpp_project_without_a_build_file_has_no_build_system_check(tmp_path):
    write_cpp_project(tmp_path)

    assert "build system" not in by_name(run_doctor(tmp_path, FakeMachine(), SUPPORTED))


def with_sampler(root, agent="claude"):
    (root / "a.md").write_text("x\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text(
        f"specs: [a.md]\nsource_roots: [src]\nsampler: {{ agent: {agent} }}\n", encoding="utf-8"
    )
    return root


class SamplingMachine(FakeMachine):
    """Also answers for the sampling image and the login volume."""

    def __init__(self, ready: CommandResult, docker: CommandResult = OK):
        super().__init__(docker=docker)
        self.ready = ready

    def run(self, command):
        return self.ready if any("spec-ledger-" in part for part in command) else super().run(command)


@pytest.mark.parametrize(
    ("machine", "status", "fix"),
    [
        pytest.param(SamplingMachine(OK), "ok", "", id="ready"),
        pytest.param(
            SamplingMachine(FAILED), "failed", "spec-ledger sign-in --agent claude", id="not-set-up"
        ),
        pytest.param(SamplingMachine(OK, docker=FAILED), "skipped", "", id="no-docker"),
    ],
)
def test_run_doctor_configured_search_agent_reports_its_image_and_login_volume(
    tmp_path, machine, status, fix
):
    checks = by_name(run_doctor(with_sampler(tmp_path), machine, SUPPORTED))

    for name in ("Claude Code image", "Claude Code login volume"):
        assert (checks[name].status, checks[name].fix, checks[name].blocking) == (status, fix, False)


def test_run_doctor_unknown_search_agent_fails_without_blocking(tmp_path):
    checks = run_doctor(with_sampler(tmp_path, agent="nobody"), FakeMachine(), SUPPORTED)

    found = by_name(checks)["search agent"]
    assert found.status == "failed" and "unknown agent nobody" in found.detail
    assert not has_blocking_failure(checks)


@pytest.mark.parametrize(("agent", "label"), [("copilot", "GitHub Copilot CLI"), ("codex", "Codex CLI")])
def test_run_doctor_untried_search_agent_says_so(tmp_path, agent, label):
    checks = run_doctor(with_sampler(tmp_path, agent=agent), SamplingMachine(OK), SUPPORTED)

    assert "not yet tried with a real account" in by_name(checks)[f"{label} image"].detail
    assert "not yet tried" not in format_checks(
        run_doctor(with_sampler(tmp_path, agent="claude"), SamplingMachine(OK), SUPPORTED)
    )
