"""The review page the server opens for the person: one `spec-ledger review` process per project."""

import atexit
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from spec_ledger.review.links import REVIEW_URL_PREFIX, clause_anchor


def cli_command() -> list[str]:
    """The command that runs this spec-ledger's CLI: the binary itself when frozen, else its Python."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "spec_ledger"]


class ReviewPage:
    """Starts the page on first use and keeps it until `stop`. The page writes only on the person's clicks."""

    def __init__(self, root: Path, cli: Sequence[str] | None = None):
        """`cli` is the command that runs spec-ledger, `cli_command()` unless given."""
        self.root = root
        self._cli = list(cli) if cli is not None else cli_command()
        self._process: subprocess.Popen | None = None
        self._url: str | None = None
        atexit.register(self.stop)

    def url_for(self, spec: str | None = None, clause: str | None = None) -> str:
        """The page's address, scrolled to the clause when one is given. Raises OSError when it cannot
        start.
        """
        url = self._started()
        return f"{url}#{clause_anchor(spec, clause)}" if spec and clause else url

    def stop(self) -> None:
        """Stops the page, if it runs; the next `url_for` starts it again."""
        if self._process is None:
            return
        self._process.terminate()
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._process, self._url = None, None

    def _started(self) -> str:
        if self._process is not None and self._process.poll() is None and self._url:
            return self._url
        command = [*self._cli, "review", str(self.root)]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        # The first line names the address, token included.
        first = process.stdout.readline() if process.stdout else ""
        if not first.startswith(REVIEW_URL_PREFIX):
            process.kill()
            process.wait()
            raise OSError(f"the review page did not start: {first.strip() or 'no output'}")
        url = first.removeprefix(REVIEW_URL_PREFIX).strip()
        self._process, self._url = process, url
        return url
