"""Q-357: `doctor` and the configuration on the Set up page.

The page writes the configuration only as `init --detect` would: the same checks, the same file, never over an
existing one, nothing on any problem, and only for whoever holds the page token. Rerunning `doctor` from the page
reads the machine and writes nothing outside `.spec-ledger/`. Showing a view (GET) never runs `doctor`.

New public surface these tests pin:
  make_server(root, runner=None, port=0, probe=None) -> the review server; `probe` is what `doctor` asks
  GET /setup on a project with no spec-ledger.yaml: the detected proposal and the files each pattern matches
  GET /setup?specs=<one per line>&source_roots=<one per line>: the same, previewing these choices
  POST /setup/config, fields: specs and source_roots (each one per line); needs the token; shows "/setup"
  POST /setup/doctor, no fields; needs the token; reruns `doctor` and shows "/setup"
"""

import hashlib
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest
from projects import SPEC_TEXT, right

from spec_ledger.cli import main
from spec_ledger.doctor import CommandResult
from spec_ledger.review.server import make_server

CONFIG_NAME = "spec-ledger.yaml"
SECRET_TEXT = "Zebra-quartz-7731 members get 10% off."
DOCKER_FIX = "sudo systemctl start docker"


class Machine:
    """What `doctor` sees, at the process boundary. Docker is up unless told otherwise; every call is recorded."""

    def __init__(self, docker_up=True):
        self.docker_up = docker_up
        self.calls = []

    def run(self, command):
        self.calls.append(command)
        if command[0] == "docker" and not self.docker_up:
            return CommandResult(1, "Cannot connect to the Docker daemon")
        return CommandResult(0, "")

    def can_reach(self, host, port):
        self.calls.append(("connect", host, port))
        return True


def bare_project(root, spec_text=SPEC_TEXT):
    """A Spec Kit layout with a src folder and no configuration, as `init --detect` finds it."""
    (root / "src").mkdir(parents=True)
    (root / "src" / "pricing.py").write_text("RATE = 10\n", encoding="utf-8")
    for name in ("a", "b"):
        (root / "specs" / name).mkdir(parents=True)
        (root / "specs" / name / "spec.md").write_text(spec_text, encoding="utf-8")
    return root


def tree(root):
    """Every file outside `.spec-ledger/`, with its digest."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file() and ".spec-ledger" not in path.relative_to(root).parts
    }


@pytest.fixture
def machine():
    return Machine()


@pytest.fixture
def root(tmp_path):
    return bare_project(tmp_path / "project")


@pytest.fixture
def server(root, machine):
    found = make_server(root, runner=right(), probe=machine)
    thread = threading.Thread(target=found.serve_forever, daemon=True)
    thread.start()
    yield found
    found.shutdown()
    found.server_close()


def get(server, path, query=None):
    host, port = server.server_address[:2]
    fields = urllib.parse.urlencode({**(query or {}), "token": server.token})
    return _open(urllib.request.Request(f"http://{host}:{port}{path}?{fields}"))


def post(server, path, form=None, token=True):
    host, port = server.server_address[:2]
    body = {**(form or {}), **({"token": server.token} if token else {})}
    data = urllib.parse.urlencode(body).encode()
    return _open(urllib.request.Request(f"http://{host}:{port}{path}", data=data))


def _open(request):
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def write_config(server, specs, source_roots, token=True):
    return post(server, "/setup/config", {"specs": "\n".join(specs), "source_roots": "\n".join(source_roots)}, token)


# --- the configuration ------------------------------------------------------------------------------


def test_setup_without_a_configuration_shows_the_detected_proposal_and_its_matches(server):
    status, body = get(server, "/setup")

    assert status == 200
    assert "specs/*/spec.md" in body and "src" in body
    assert "specs/a/spec.md" in body and "specs/b/spec.md" in body


def test_every_view_answers_without_a_configuration(server):
    for path in ("/", "/clauses", "/questions"):
        status, _ = get(server, path)

        assert status == 200


def test_preview_shows_the_files_the_typed_patterns_match_and_writes_nothing(root, server):
    before = tree(root)

    status, body = get(server, "/setup", {"specs": "specs/a/spec.md", "source_roots": "src"})

    assert status == 200 and "specs/a/spec.md" in body and "specs/b/spec.md" not in body
    assert tree(root) == before


def test_preview_of_a_pattern_that_matches_nothing_says_so_and_writes_nothing(root, server):
    before = tree(root)

    status, body = get(server, "/setup", {"specs": "nowhere/*.md", "source_roots": "src"})

    assert status == 200 and "nothing matches" in body
    assert tree(root) == before


def test_write_without_the_token_writes_nothing(root, server):
    status, _ = write_config(server, ["specs/*/spec.md"], ["src"], token=False)

    assert status == 403 and not (root / CONFIG_NAME).exists()


def test_write_writes_the_same_file_init_writes_for_the_same_choices(tmp_path, root, server):
    specs, roots = ["specs/*/spec.md"], ["src"]
    by_init = bare_project(tmp_path / "by-init")
    assert main(["init", str(by_init), "--detect", "--yes", "--spec", specs[0], "--source", roots[0]]) == 0

    status, _ = write_config(server, specs, roots)

    assert status == 200
    assert (root / CONFIG_NAME).read_bytes() == (by_init / CONFIG_NAME).read_bytes()


def test_write_of_several_patterns_and_roots_matches_init(tmp_path, root, server):
    (root / "lib").mkdir()
    by_init = bare_project(tmp_path / "by-init")
    (by_init / "lib").mkdir()
    arguments = ["--spec", "specs/a/spec.md", "--spec", "specs/b/spec.md", "--source", "src", "--source", "lib"]
    assert main(["init", str(by_init), "--detect", "--yes", *arguments]) == 0

    status, _ = write_config(server, ["specs/a/spec.md", "specs/b/spec.md"], ["src", "lib"])

    assert status == 200
    assert (root / CONFIG_NAME).read_bytes() == (by_init / CONFIG_NAME).read_bytes()


@pytest.mark.parametrize(
    ("specs", "source_roots"),
    [
        pytest.param(["nowhere/*.md"], ["src"], id="pattern-matches-nothing"),
        pytest.param(["specs/a/missing.md"], ["src"], id="no-such-file"),
        pytest.param(["specs/*/spec.md", "nowhere/*.md"], ["src"], id="one-of-two-matches-nothing"),
        pytest.param(["specs/*/spec.md"], ["no-such-folder"], id="root-missing"),
        pytest.param(["specs/*/spec.md"], [".."], id="root-outside"),
        pytest.param(["specs/*/spec.md"], ["specs/a/spec.md"], id="root-is-a-file"),
        pytest.param([], ["src"], id="no-specs"),
        pytest.param(["specs/*/spec.md"], [], id="no-roots"),
        pytest.param(["/etc/*.md"], ["src"], id="absolute-pattern"),
    ],
)
def test_write_refuses_what_init_refuses_and_writes_nothing(tmp_path, root, server, specs, source_roots):
    by_init = bare_project(tmp_path / "by-init")
    arguments = [*(f"--spec={s}" for s in specs), *(f"--source={r}" for r in source_roots)]
    assert main(["init", str(by_init), "--detect", "--yes", *arguments]) != 0 or not specs or not source_roots
    before = tree(root)

    status, _ = write_config(server, specs, source_roots)

    assert status == 400
    assert tree(root) == before


def test_write_never_replaces_an_existing_configuration(root, server):
    (root / CONFIG_NAME).write_text("specs: [specs/a/spec.md]\nsource_roots: [src]\n", encoding="utf-8")
    before = tree(root)

    status, _ = write_config(server, ["specs/*/spec.md"], ["src"])

    assert status == 400
    assert tree(root) == before


def test_an_existing_configuration_is_shown_read_only(root, server):
    (root / CONFIG_NAME).write_text("specs: [specs/a/spec.md]\nsource_roots: [src]\n", encoding="utf-8")

    status, body = get(server, "/setup")

    assert status == 200 and "specs/a/spec.md" in body
    assert 'action="/setup/config"' not in body


def test_a_second_write_does_not_replace_the_first(root, server):
    assert write_config(server, ["specs/a/spec.md"], ["src"])[0] == 200
    first = (root / CONFIG_NAME).read_bytes()

    status, _ = write_config(server, ["specs/*/spec.md"], ["src"])

    assert status == 400 and (root / CONFIG_NAME).read_bytes() == first


def test_write_logs_an_event_without_spec_text(tmp_path, machine):
    root = bare_project(tmp_path / "secret", spec_text=f"# Pricing\n\n{SECRET_TEXT}\n")
    found = make_server(root, runner=right(), probe=machine)
    thread = threading.Thread(target=found.serve_forever, daemon=True)
    thread.start()
    try:
        assert write_config(found, ["specs/*/spec.md"], ["src"])[0] == 200
    finally:
        found.shutdown()
        found.server_close()

    log = (root / ".spec-ledger" / "events.jsonl").read_text(encoding="utf-8")
    assert '"page"' in log and "init" in log and "Zebra" not in log


# --- doctor -----------------------------------------------------------------------------------------


def test_showing_the_views_never_runs_doctor(server, machine):
    for path in ("/setup", "/", "/clauses", "/questions"):
        get(server, path)

    assert machine.calls == []


def test_check_again_without_the_token_runs_nothing(server, machine):
    status, _ = post(server, "/setup/doctor", token=False)

    assert status == 403 and machine.calls == []


def test_check_again_shows_each_check_its_status_and_its_fix(server, machine):
    machine.docker_up = False

    status, body = post(server, "/setup/doctor")

    assert status == 200 and machine.calls
    for name in ("python", "git", "docker", "image", "network"):
        assert name in body
    assert "failed" in body.lower() and DOCKER_FIX in body


def test_a_blocking_failure_is_shown_above_the_steps(server, machine):
    machine.docker_up = False

    _, body = post(server, "/setup/doctor")

    assert body.index(DOCKER_FIX) < body.index("bindings")


def test_check_again_shows_the_new_result_once_the_fix_is_made(server, machine):
    machine.docker_up = False
    post(server, "/setup/doctor")
    machine.docker_up = True

    _, body = post(server, "/setup/doctor")

    assert DOCKER_FIX not in body


def test_check_again_writes_nothing_outside_the_state_folder(root, server, machine):
    (root / CONFIG_NAME).write_text("specs: [specs/a/spec.md]\nsource_roots: [src]\n", encoding="utf-8")
    machine.docker_up = False
    before = tree(root)

    post(server, "/setup/doctor")

    assert tree(root) == before


def test_check_again_logs_an_event(root, server):
    post(server, "/setup/doctor")

    log = (root / ".spec-ledger" / "events.jsonl").read_text(encoding="utf-8")
    assert "doctor" in log and '"page"' in log
