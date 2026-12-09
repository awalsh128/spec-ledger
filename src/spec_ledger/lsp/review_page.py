"""The review page the server opens for the person: one `spec-ledger review` process per project."""

import atexit
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

LAUNCH = "import sys; from spec_ledger.cli import main; sys.exit(main(sys.argv[1:]))"
URL_PREFIX = "Review page: "


class ReviewPage:
    """Starts the page on first use and keeps it until `stop`. The page writes only on the person's clicks."""

    def __init__(self, root: Path):
        self.root = root
        self._process: subprocess.Popen | None = None
        self._url: str | None = None
        atexit.register(self.stop)

    def url_for(self, spec: str | None = None, clause: str | None = None) -> str:
        """The page's address, with the clause to show when given. Raises OSError when it cannot start."""
        url = self._started()
        focus = {name: value for name, value in (("spec", spec), ("clause", clause)) if value}
        return f"{url}&{urlencode(focus)}" if focus else url

    def stop(self) -> None:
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
        command = [sys.executable, "-c", LAUNCH, "review", str(self.root)]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        # The first line names the address, token included.
        first = process.stdout.readline() if process.stdout else ""
        if not first.startswith(URL_PREFIX):
            process.kill()
            process.wait()
            raise OSError(f"the review page did not start: {first.strip() or 'no output'}")
        self._process, self._url = process, first.removeprefix(URL_PREFIX).strip()
        return self._url
