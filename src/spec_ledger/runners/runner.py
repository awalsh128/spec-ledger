"""The boundary between the judge and the process that runs repository code."""

from dataclasses import dataclass
from typing import Protocol


SEED_LIMIT = 2**32  # the largest hash seed Python accepts, plus one


class CannotStart(Exception):
    """No check ran, so there is nothing to judge. The module may still have been imported, as when the
    function is not found in it."""


@dataclass(frozen=True)
class Seeds:
    """The random and hash seeds of one process, kept so a result can be reproduced."""

    random: int
    hash: int


@dataclass(frozen=True)
class RunnerOutput:
    """What came back from one process."""

    lines: tuple[str, ...]  # one JSON reply for each request, if the process behaved
    failure: str | None  # why the process did not end well


class Runner(Protocol):
    """Runs requests against one copy of the repository's code."""

    run_root: str  # where the run copy of the source sits for the code that runs
    source_modules: tuple[str, ...]  # top-level module names found under the source roots
    code_hash: str  # of the copy of the source and dependency files that this runner runs
    build_hash: str  # of the compiled output the last run used; empty for a kit with no build step

    def environment_hash(self) -> str:
        """Identify the environment the code runs in. Raises CannotStart when there is none."""
        ...

    def run(self, requests: list[str], seeds: Seeds) -> RunnerOutput:
        """Run the request lines in one fresh process."""
        ...
