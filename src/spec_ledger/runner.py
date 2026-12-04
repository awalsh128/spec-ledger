"""The boundary between the judge and the process that runs repository code."""

from dataclasses import dataclass
from typing import Protocol


class CannotStart(Exception):
    """No code was run, so there is nothing to judge."""


@dataclass(frozen=True)
class Seeds:
    random: int
    hash: int


@dataclass(frozen=True)
class RunnerOutput:
    lines: tuple[str, ...]  # one JSON reply for each request, if the process behaved
    failure: str | None  # why the process did not end well


class Runner(Protocol):
    run_root: str  # where the run copy of the source sits for the code that runs
    source_modules: tuple[str, ...]  # top-level module names found under the source roots

    def run(self, requests: list[str], seeds: Seeds) -> RunnerOutput:
        """Run the request lines in one fresh process."""
        ...
