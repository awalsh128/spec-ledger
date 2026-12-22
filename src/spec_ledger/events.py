"""The local event log the Phase 1 measures are read from (Q-195). It is never sent anywhere.

It holds no clause text or values, and writing it never fails what is being logged.
"""

import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from spec_ledger.store import state_dir

LOG_NAME = "events.jsonl"
# Who acted: a person on the review page, a command run from a terminal, or anything else.
PAGE, TERMINAL, OTHER = "page", "terminal", "other"


def command_origin() -> str:
    """TERMINAL when a person could be typing, else OTHER."""
    return TERMINAL if sys.stdin is not None and sys.stdin.isatty() else OTHER


def log_event(
    root: Path,
    event: str,
    by: str,
    clock: Callable[[], datetime] | None = None,
    **fields: object,
) -> None:
    """Append one line. A field that is None is left out."""
    now = clock() if clock else datetime.now(UTC)
    written = {"at": now.isoformat(), "event": event, "by": by}
    written |= {name: value for name, value in fields.items() if value is not None}
    line = f"{json.dumps(written)}\n".encode()
    try:
        handle = os.open(
            state_dir(root) / LOG_NAME,
            os.O_WRONLY | os.O_APPEND | os.O_CREAT,
            0o644,
        )
        try:
            os.write(handle, line)
        finally:
            os.close(handle)
    except OSError:
        pass
