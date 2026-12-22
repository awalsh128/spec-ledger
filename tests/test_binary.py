"""The frozen spec-ledger binary built by packaging/spec-ledger.spec.

The tests run the binary named by SPEC_LEDGER_BINARY and skip without it; CI builds the binary on each
platform and fails a skip. They check what freezing can break: the version from package metadata, the
container script that ships as a data file, and a language server session that opens the review page,
which the server starts as a second process of the same binary.
"""

import json
import os
import queue
import shutil
import subprocess
import threading
import time
import tomllib
import urllib.request
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

import pytest

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "editor_project"
CONTAINER_SCRIPT = REPO / "src" / "spec_ledger" / "runners" / "container_runner.py"
WAIT_SECONDS = 60
STATUSES = "specLedger/statuses"


@pytest.fixture
def binary():
    found = os.environ.get("SPEC_LEDGER_BINARY")
    if not found:
        pytest.skip("set SPEC_LEDGER_BINARY to a built spec-ledger binary")
    return Path(found)


class LanguageClient:
    """Talks LSP to the binary over stdio, answering the server's requests as an editor would."""

    def __init__(self, binary, root):
        self.process = subprocess.Popen(
            [str(binary), "lsp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=root,
        )
        self.incoming = queue.Queue()
        self.backlog = []  # received and not yet matched by a wait
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()

    def request(self, method, params):
        self.next_id += 1
        sent = self.next_id
        self._send({"jsonrpc": "2.0", "id": sent, "method": method, "params": params})
        reply = self.wait_for(lambda message: message.get("id") == sent and "method" not in message)
        assert "error" not in reply, reply["error"]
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
        raise AssertionError(f"no such message within {WAIT_SECONDS}s")

    def close(self):
        self.request("shutdown", None)
        self.notify("exit", None)
        return self.process.wait(timeout=WAIT_SECONDS)

    def _answer(self, message):
        result = {"success": True} if message["method"] == "window/showDocument" else None
        self._send({"jsonrpc": "2.0", "id": message["id"], "result": result})

    def _send(self, message):
        body = json.dumps(message).encode()
        assert self.process.stdin is not None
        self.process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        self.process.stdin.flush()

    def _read(self):
        stream = self.process.stdout
        assert stream is not None
        while True:
            length = None
            while (header := stream.readline()) not in (b"\r\n", b""):
                name, _, value = header.decode().partition(":")
                if name.lower() == "content-length":
                    length = int(value)
            if length is None:
                return
            self.incoming.put(json.loads(stream.read(length)))


def test_binary_version_is_the_project_version(binary):
    expected = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]

    finished = subprocess.run(
        [str(binary), "--version"], capture_output=True, text=True, timeout=WAIT_SECONDS
    )

    assert finished.returncode == 0, finished.stderr
    assert finished.stdout.strip() == expected


def test_binary_bundle_ships_the_container_script_unchanged(binary):
    shipped = binary.parent / "_internal" / "spec_ledger" / "runners" / "container_runner.py"

    content = shipped.read_bytes()

    assert content == CONTAINER_SCRIPT.read_bytes()


def test_binary_language_server_reports_statuses_and_opens_the_review_page(binary, tmp_path):
    root = tmp_path / "project"
    shutil.copytree(FIXTURE, root)
    spec = root / "pricing.md"
    client = LanguageClient(binary, root)
    client.request("initialize", {
        "processId": os.getpid(),
        "rootUri": root.as_uri(),
        "workspaceFolders": [{"uri": root.as_uri(), "name": root.name}],
        "capabilities": {"window": {"showDocument": {"support": True}}},
    })  # fmt: skip
    client.notify("initialized", {})
    client.notify("textDocument/didOpen", {"textDocument": {
        "uri": spec.as_uri(), "languageId": "markdown", "version": 1,
        "text": spec.read_text(encoding="utf-8"),
    }})  # fmt: skip

    # The first statuses may come before the report is read; wait for the clause's.
    statuses = client.wait_for(
        lambda message: message.get("method") == STATUSES and message["params"]["statuses"]
    )
    focus = {"spec": "pricing.md", "clause": "c1"}
    client.request("workspace/executeCommand", {"command": "spec-ledger.openReview", "arguments": [focus]})
    shown = client.wait_for(lambda message: message.get("method") == "window/showDocument")
    address, _ = urldefrag(shown["params"]["uri"])
    page = urlsplit(address)
    with urllib.request.urlopen(address, timeout=WAIT_SECONDS) as response:
        page_status = response.status
    exit_code = client.close()

    assert [(item["clause"], item["headline"]) for item in statuses["params"]["statuses"]] == [
        ("c1", "unchecked")
    ]
    assert (page.scheme, page.hostname) == ("http", "127.0.0.1")
    assert page_status == 200
    assert exit_code == 0
