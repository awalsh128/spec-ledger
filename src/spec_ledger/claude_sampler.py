"""Claude Code, run in a container of its own (Q-15). It is never started on the host.

The container gets an empty working directory and the login volume the person filled by signing in
once (Q-123); neither the repository nor any record is mounted. The tool never sees the credential.

Untried: no real session has been run, so the options and the stream format are from the CLI's help
text and memory.
"""

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from spec_ledger.runner import CannotStart
from spec_ledger.sampler import Sample

CLI_VERSION = "2.1.337"
BASE_IMAGE = "node:22-slim"
LOGIN_VOLUME = "spec-ledger-claude-login"
LOGIN_DIR = "/home/node/.claude"
SESSION_SECONDS = 300
DOCKERFILE = f"""\
FROM {BASE_IMAGE}
RUN npm install -g @anthropic-ai/claude-code@{CLI_VERSION}
RUN mkdir -p {LOGIN_DIR} /work && chown node:node {LOGIN_DIR} /work
USER node
ENV CLAUDE_CONFIG_DIR={LOGIN_DIR}
WORKDIR /work
"""
IMAGE = f"spec-ledger-sampling:{hashlib.sha256(DOCKERFILE.encode()).hexdigest()[:12]}"
SESSION_FLAGS = (
    "--print", "--output-format", "stream-json", "--verbose", "--tools", "",
    "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
)  # fmt: skip


def sign_in_command(image: str = IMAGE) -> str:
    """For the person to run in their own terminal. The tool does not run it."""
    return f"docker run --rm -it --volume {LOGIN_VOLUME}:{LOGIN_DIR} {image} claude"


def build_image() -> str:
    """Needs the network, to fetch the base image and the pinned CLI."""
    with tempfile.TemporaryDirectory() as context:
        (Path(context) / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
        _docker(["docker", "build", "--quiet", "--tag", IMAGE, context])
    return IMAGE


class ClaudeSampler:
    identity = IMAGE

    def __init__(self):
        self._image: str | None = None

    def sample(self, prompt: str) -> Sample:
        if self._image is None:
            self._image = build_image()
        command = [
            "docker", "run", "--rm", "-i", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--volume", f"{LOGIN_VOLUME}:{LOGIN_DIR}",
            self._image, "claude", *SESSION_FLAGS,
        ]  # fmt: skip
        return read_stream(_docker(command, input=prompt.encode(), timeout=SESSION_SECONDS))


def _docker(command: list[str], **options) -> str:
    try:
        finished = subprocess.run(command, capture_output=True, **options)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CannotStart(f"the sampling container failed: {error}") from error
    if finished.returncode != 0:
        detail = (finished.stderr or finished.stdout).decode(errors="replace").strip().splitlines()
        reason = detail[-1] if detail else f"exit status {finished.returncode}"
        raise CannotStart(f"the sampling container failed: {reason}\nSign in once with: {sign_in_command()}")
    return finished.stdout.decode(errors="replace")


def read_stream(output: str) -> Sample:
    """The final text, with every tool the session says it had or used.

    A stream without both its opening and its result cannot show that no tool was used.
    """
    try:
        events = [json.loads(line) for line in output.splitlines() if line.strip()]
        init = next(e for e in events if e.get("type") == "system" and e.get("subtype") == "init")
        result = next(e for e in events if e.get("type") == "result")
        if result.get("is_error") or not isinstance(result.get("result"), str):
            raise CannotStart(f"the session reported an error: {result.get('subtype')}")
        calls = [f"available: {name}" for name in init["tools"]]
        for event in events:
            if event.get("type") != "assistant":
                continue
            for part in event["message"]["content"]:
                if part.get("type") != "text" and part.get("type") != "thinking":
                    calls.append(str(part.get("name") or part.get("type")))
    except (json.JSONDecodeError, StopIteration, KeyError, TypeError, AttributeError) as error:
        raise CannotStart(f"the session log cannot be read: {type(error).__name__}") from error
    return Sample(result["result"], tuple(calls), str(init.get("model", "")))
