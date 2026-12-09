"""D-183 (the IDE plan's hard stops), proposed for the oracle: the language server reads and never writes.

The agent-setup hard stops apply to the server too: it never accepts, confirms, answers, edits a spec or a
record, or runs a check. Its one action opens the review page, where those stay the person's clicks.

New public surface these tests pin:
  `spec-ledger lsp` (main(["lsp"])) speaks the Language Server Protocol over stdin and stdout, for the
      project at the `rootUri` of `initialize`.
  The command `spec-ledger.openReview`, run with `workspace/executeCommand` and the arguments
      [{"spec": <spec path>, "clause": <clause id>}], starts the review page on this machine and asks the
      client to open it with `window/showDocument`, `external: true`, at an http://127.0.0.1 address. The
      page stops when the server exits.
  While a spec is open, an unsaved edit to a clause's text is published as a Warning diagnostic on the
      clause's line whose message says the clause will need re-accepting.

The server runs as its own process; Docker is replaced by a `docker` on its PATH that logs each command
and answers only `version`. The project is not a git repository, so every file under it, the state
directory included, is compared byte for byte.
"""

import ast
import importlib.util
import json
import os
import queue
import socket
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from projects import Project, right, wrong

LAUNCH = "import sys; from spec_ledger.cli import main; sys.exit(main(sys.argv[1:]))"
WAIT_SECONDS = 60
EDITED_SPEC = "# Pricing\n\nGold members get 15% off.\n"
CLAUSE_LINE_FROM_ZERO = 2  # "Gold members get 10% off." is line 3
WARNING = 2  # LSP DiagnosticSeverity.Warning
HEAVY = {"build", "buildx", "pull", "run", "create", "start", "exec", "load", "import", "rm", "tag", "commit"}
WRITER_MODULES = {
    "spec_ledger.spec.ledger_writer",
    "spec_ledger.judging.checks",
    "spec_ledger.review.answers",
    "spec_ledger.review.bindings",
    "spec_ledger.review.confirm",
    "spec_ledger.review.examples",
    "spec_ledger.review.proposals",
    "spec_ledger.ambiguity.search",
    "spec_ledger.events",
    "spec_ledger.setup",
    "spec_ledger.start",
}
WRITER_NAMES = {
    "check_project",
    "edit_ledger",
    "init_project",
    "log_event",
    "store_evidence",
    "store_search",
    "update_failures",
}

FAKE_DOCKER = """\
#!{python}
import json, os, sys
with open(os.environ["FAKE_DOCKER_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:2] == ["version"]:
    print("27.0.0")
    sys.exit(0)
print("Error: No such image", file=sys.stderr)
sys.exit(1)
"""


class LanguageClient:
    """A minimal LSP client over the server's stdin and stdout. It answers the server's requests, keeps
    the messages no wait has matched yet, and records each `window/showDocument`."""

    def __init__(self, root, environment):
        self.process = subprocess.Popen(
            [sys.executable, "-c", LAUNCH, "lsp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=root,
            env=environment,
        )
        self.incoming = queue.Queue()
        self.backlog = []  # received and not yet matched by a wait
        self.shown = []
        self.errors = []
        self.next_id = 0
        threading.Thread(target=self._read_messages, daemon=True).start()
        threading.Thread(target=self._read_errors, daemon=True).start()

    def request(self, method, params):
        self.next_id += 1
        sent_id = self.next_id
        self._send({"jsonrpc": "2.0", "id": sent_id, "method": method, "params": params})
        reply = self.wait_for(lambda message: message.get("id") == sent_id and "method" not in message)
        assert "error" not in reply, f"{method} failed: {reply['error']}"
        return reply.get("result")

    def notify(self, method, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def wait_for(self, wanted):
        """The first message not yet matched by an earlier wait for which `wanted` is true."""
        for index, message in enumerate(self.backlog):
            if wanted(message):
                return self.backlog.pop(index)
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            try:
                message = self.incoming.get(timeout=0.1)
            except queue.Empty:
                continue
            if "method" in message and "id" in message:
                self._answer(message)
            if wanted(message):
                return message
            self.backlog.append(message)
        raise AssertionError(f"no such message within {WAIT_SECONDS}s; stderr: {''.join(self.errors)[-2000:]}")

    def diagnostics_for(self, uri, wanted):
        message = self.wait_for(
            lambda m: m.get("method") == "textDocument/publishDiagnostics"
            and m["params"]["uri"] == uri
            and wanted(m["params"]["diagnostics"])
        )
        return message["params"]["diagnostics"]

    def close(self):
        self.request("shutdown", None)
        self.notify("exit", None)
        return self.process.wait(timeout=WAIT_SECONDS)

    def _answer(self, message):
        result = None
        if message["method"] == "window/showDocument":
            self.shown.append(message["params"])
            result = {"success": True}
        self._send({"jsonrpc": "2.0", "id": message["id"], "result": result})

    def _send(self, message):
        body = json.dumps(message).encode()
        self.process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        self.process.stdin.flush()

    def _read_messages(self):
        stream = self.process.stdout
        while True:
            length = None
            while True:
                header = stream.readline()
                if not header:
                    return
                if header in (b"\r\n", b"\n"):
                    break
                name, _, value = header.decode().partition(":")
                if name.strip().lower() == "content-length":
                    length = int(value)
            self.incoming.put(json.loads(stream.read(length)))

    def _read_errors(self):
        for line in self.process.stderr:
            self.errors.append(line.decode(errors="replace"))


def snapshot(root):
    """Every file and directory under `root`, with each file's bytes."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


@pytest.fixture
def fake_docker(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER.format(python=sys.executable), encoding="utf-8")
    docker.chmod(docker.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "docker.log"
    log.touch()
    environment = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_DOCKER_LOG": str(log)}
    return environment, log


def docker_commands(log):
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def is_heavy(command):
    words = [word for word in command if not word.startswith("-")]
    return bool(words) and (words[0] in HEAVY or (words[0] in ("image", "container") and words[1:2] and words[1] in HEAVY))


def initialize(client, root):
    client.request(
        "initialize",
        {
            "processId": os.getpid(),
            "rootUri": root.as_uri(),
            "workspaceFolders": [{"uri": root.as_uri(), "name": root.name}],
            "capabilities": {
                "window": {"showDocument": {"support": True}},
                "workspace": {"didChangeWatchedFiles": {"dynamicRegistration": True}, "codeLens": {"refreshSupport": True}},
                "textDocument": {"publishDiagnostics": {}, "hover": {}, "codeLens": {}, "codeAction": {}},
            },
        },
    )
    client.notify("initialized", {})


def open_spec(client, project):
    uri = project.spec.as_uri()
    text = project.spec.read_text(encoding="utf-8")
    client.notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "markdown", "version": 1, "text": text}})
    return uri


def edit_spec(client, uri, text, version=2):
    client.notify(
        "textDocument/didChange",
        {"textDocument": {"uri": uri, "version": version}, "contentChanges": [{"text": text}]},
    )


def use_every_feature(client, project, uri):
    """What an editor does in a session: read statuses, type, ask, open the review page, save."""
    client.diagnostics_for(uri, lambda diagnostics: True)
    position = {"line": CLAUSE_LINE_FROM_ZERO, "character": 0}
    client.request("textDocument/hover", {"textDocument": {"uri": uri}, "position": position})
    client.request("textDocument/codeLens", {"textDocument": {"uri": uri}})
    client.request(
        "textDocument/codeAction",
        {
            "textDocument": {"uri": uri},
            "range": {"start": position, "end": position},
            "context": {"diagnostics": []},
        },
    )
    edit_spec(client, uri, EDITED_SPEC)
    client.diagnostics_for(uri, lambda diagnostics: any("re-accept" in d["message"] for d in diagnostics))
    client.request(
        "workspace/executeCommand",
        {"command": "spec-ledger.openReview", "arguments": [{"spec": "pricing.md", "clause": "c1"}]},
    )
    # Saved in the editor only: the file on disk is the person's and is left as it was.
    client.notify("textDocument/didSave", {"textDocument": {"uri": uri}})
    client.notify(
        "workspace/didChangeWatchedFiles",
        {"changes": [{"uri": project.ledger.as_uri(), "type": 2}, {"uri": project.spec.as_uri(), "type": 2}]},
    )
    client.request("textDocument/codeLens", {"textDocument": {"uri": uri}})


@pytest.mark.parametrize("runner", [right, wrong], ids=["passing-evidence", "recorded-failure"])
def test_language_server_session_leaves_every_project_file_unchanged(tmp_path, fake_docker, runner):
    environment, _ = fake_docker
    project = Project(tmp_path / "project")
    project.check(runner())
    before = snapshot(project.root)
    client = LanguageClient(project.root, environment)
    initialize(client, project.root)
    uri = open_spec(client, project)

    use_every_feature(client, project, uri)
    exit_code = client.close()

    assert exit_code == 0
    assert snapshot(project.root) == before


def test_language_server_session_runs_no_check_and_builds_no_image(tmp_path, fake_docker):
    environment, log = fake_docker
    project = Project(tmp_path / "project")
    (project.root / "requirements.txt").write_text("attrs==24.2.0\n", encoding="utf-8")
    project.check(right())
    client = LanguageClient(project.root, environment)
    initialize(client, project.root)
    uri = open_spec(client, project)

    use_every_feature(client, project, uri)
    client.close()

    assert [command for command in docker_commands(log) if is_heavy(command)] == []


def test_language_server_unsaved_clause_edit_warns_it_will_need_re_accepting(tmp_path, fake_docker):
    environment, _ = fake_docker
    project = Project(tmp_path / "project")
    project.check(right())
    client = LanguageClient(project.root, environment)
    initialize(client, project.root)
    uri = open_spec(client, project)
    client.diagnostics_for(uri, lambda diagnostics: True)

    edit_spec(client, uri, EDITED_SPEC)
    diagnostics = client.diagnostics_for(uri, lambda found: any("re-accept" in d["message"] for d in found))
    client.close()

    (warning,) = [d for d in diagnostics if "re-accept" in d["message"]]
    assert warning["severity"] == WARNING
    assert warning["range"]["start"]["line"] == CLAUSE_LINE_FROM_ZERO
    assert "c1" in warning["message"]


def test_language_server_open_review_shows_the_local_page_and_stops_it_on_exit(tmp_path, fake_docker):
    environment, _ = fake_docker
    project = Project(tmp_path / "project")
    client = LanguageClient(project.root, environment)
    initialize(client, project.root)

    client.request(
        "workspace/executeCommand",
        {"command": "spec-ledger.openReview", "arguments": [{"spec": "pricing.md", "clause": "c1"}]},
    )
    (shown,) = client.shown
    address = urlsplit(shown["uri"])
    listening = socket.create_connection((address.hostname, address.port), timeout=5)
    listening.close()
    client.close()

    assert shown["external"] is True
    assert (address.scheme, address.hostname) == ("http", "127.0.0.1")
    with pytest.raises(OSError):
        socket.create_connection((address.hostname, address.port), timeout=5)


def language_server_sources():
    found = importlib.util.find_spec("spec_ledger.lsp")
    assert found is not None and found.origin, "spec_ledger.lsp does not exist"
    origin = Path(found.origin)
    return sorted(origin.parent.rglob("*.py")) if origin.name == "__init__.py" else [origin]


def imported_names(path):
    """Each module the file imports, and each name it imports from one, resolved to absolute modules."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = "spec_ledger.lsp" if path.name != "lsp.py" else "spec_ledger"
    modules, names = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = importlib.util.resolve_name("." * node.level + (node.module or ""), package) if node.level else node.module
            modules.add(base)
            modules.update(f"{base}.{alias.name}" for alias in node.names)
            names.update(alias.name for alias in node.names)
    return modules, names


def test_language_server_imports_no_module_or_function_that_writes():
    sources = language_server_sources()

    found = [(path.name, imported_names(path)) for path in sources]

    for name, (modules, names) in found:
        assert modules & WRITER_MODULES == set(), name
        assert names & WRITER_NAMES == set(), name
