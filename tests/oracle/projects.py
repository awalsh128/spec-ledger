"""Shared setup for the M3 oracle tests: a project on disk and a fake runner that has hashes.

The fake stands where the container stands, as in conftest. It also states the hash of the code it
runs and of its environment, which the real runner takes from its run copy and its image.
"""

import contextlib
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request

from conftest import DEMO_BINDING, DEMO_EXAMPLE, RIGHT_REPLY, FakeRunner, decimal, record, value_reply
from ruamel.yaml import YAML

from spec_ledger.judging.checks import binding_hash, check_project
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec
from spec_ledger.judging.report import report_project
from spec_ledger.review.server import make_server
from spec_ledger.runners.runner import CannotStart

SPEC_TEXT = "# Pricing\n\nGold members get 10% off.\n"
SECOND_EXAMPLE = DEMO_EXAMPLE.replace("id: e1", "id: e2").replace("coupon_pct: 20", "coupon_pct: 21")
WRONG_REPLY = value_reply(record(total=decimal("140.00"), discount=decimal("60.00")))
CODE_1, CODE_2 = "1" * 64, "2" * 64


class HashedRunner(FakeRunner):
    def __init__(self, *replies, code=CODE_1, environment="image-1", before_reply=None):
        super().__init__(*replies)
        self.code_hash = code
        self.environment = environment  # None stands for Docker being unavailable
        self.before_reply = before_reply  # called once, while the first run is under way

    def environment_hash(self):
        if self.environment is None:
            raise CannotStart("Docker is not available")
        return self.environment

    def run(self, requests, seeds):
        self.environment_hash()
        if self.before_reply:
            hook, self.before_reply = self.before_reply, None
            hook()
        return super().run(requests, seeds)


def right(**options):
    return HashedRunner(RIGHT_REPLY, **options)


def wrong(**options):
    return HashedRunner(WRONG_REPLY, **options)


def flaky(**options):
    return HashedRunner(RIGHT_REPLY, WRONG_REPLY, **options)


class Project:
    """A directory holding one spec, its ledger and one source file."""

    def __init__(self, root):
        self.root = root
        self.spec = root / "pricing.md"
        self.ledger = root / "pricing.ledger.yaml"
        self.failures = root / "pricing.failures.yaml"
        (root / "src").mkdir(parents=True)
        (root / "src" / "pricing.py").write_text("RATE = 10\n", encoding="utf-8")
        (root / "spec-ledger.yaml").write_text("specs: [pricing.md]\nsource_roots: [src]\n", encoding="utf-8")
        (root / ".gitignore").write_text(".spec-ledger/\n", encoding="utf-8")
        self.spec.write_text(SPEC_TEXT, encoding="utf-8")
        self.write()

    def write(self, examples=DEMO_EXAMPLE, binding=DEMO_BINDING, more="", clause=True):
        """Write the ledger with the clause anchored to the spec and its binding confirmed."""
        if not clause:
            self.ledger.write_text("version: 1\n", encoding="utf-8")
            return
        anchor = read_spec(SPEC_TEXT).clauses[0].hash
        head = (
            "version: 1\nclauses:\n  - id: c1\n    text: Gold members get 10% off.\n"
            f"    anchor: {{ file: pricing.md, headings: [Pricing], hash: {anchor} }}\n    binding:\n"
        )
        tail = (f"examples:\n{examples}" if examples else "") + more
        self.ledger.write_text(head + binding + tail, encoding="utf-8")
        digest = binding_hash(load_ledger(self.ledger).clauses[0].binding)
        self.ledger.write_text(head + binding + f"      confirmed: {digest}\n" + tail, encoding="utf-8")

    def check(self, runner):
        return check_project(self.root, runner=runner)

    def report(self, runner=None, fresh=False):
        return report_project(self.root, runner=runner or right(), fresh=fresh)

    def status(self, runner=None, fresh=False):
        (status,) = self.report(runner, fresh).clauses
        return status

    def recorded(self):
        """The failures file's entries, read as plain text values."""
        if not self.failures.exists():
            return []
        return YAML(typ="base", pure=True).load(self.failures.read_text(encoding="utf-8")).get("failures", [])

    def commit(self):
        git = ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com"]
        git += ["-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "records"]):
            subprocess.run([*git, *command], check=True, capture_output=True)


@contextlib.contextmanager
def serving(root, **options):
    """The review server for `root`, answering on a thread of its own until the block ends."""
    found = make_server(root, **options)
    threading.Thread(target=found.serve_forever, daemon=True).start()
    try:
        yield found
    finally:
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


def write_confirmed_ledger(path, text):
    """Write a ledger, with each clause's `confirmed` digest beneath the outputs of its binding."""
    path.write_text(text, encoding="utf-8")
    confirmed = {clause.id: binding_hash(clause.binding) for clause in load_ledger(path).clauses}
    out, current = [], None
    for line in text.splitlines():
        if line.startswith("  - id: "):
            current = line.removeprefix("  - id: ")
        out.append(line)
        if line.startswith("      outputs: ") and current is not None:
            out.append(f"      confirmed: {confirmed[current]}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
