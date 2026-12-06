"""`start`: the steps from a bare project to a first green check, and where the person is in them.

A step's status is read from the project's files, so deleting `.spec-ledger/start.json` loses nothing but the
skips and the doctor result. Nothing here accepts a clause, writes a binding or example, confirms or answers: those
stay on the review page, one click each.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from spec_ledger.config import CONFIG_NAME, ConfigError, load_config
from spec_ledger.judging.failures import failures_path
from spec_ledger.judging.judge import binding_hash
from spec_ledger.review.proposals import proposed
from spec_ledger.spec.ledger import LedgerError, ledger_path, load_ledger
from spec_ledger.spec.records import accepted_examples, binding_of
from spec_ledger.store import STATE_DIR, locked, replace_file, state_dir

PROGRESS_NAME = "start.json"
STEPS = ("doctor", "config", "clauses", "bindings", "examples", "check", "search", "finish")
DONE, SKIPPED, PENDING, FAILED = "done", "skipped", "pending", "failed"
SKIPPABLE = ("clauses", "bindings", "examples", "check", "search")
REMEMBERED = ("doctor", "search")  # outcomes no file shows
CI_SNIPPET = "uv run spec-ledger check --strict"


class Said(NamedTuple):
    """What a setup action tells the person, shown above the page."""

    text: str


@dataclass(frozen=True)
class Step:
    name: str
    status: str
    detail: str = ""


def step_states(root: Path, checked: bool) -> list[Step]:
    """Every step's status. `checked` is whether any clause has a result from a check (the report's, passed in
    so this module does not run one)."""
    saved = _progress(root)
    derived = _derived(root, checked)
    steps = []
    for name in STEPS:
        status, detail = derived.get(name, (None, ""))
        remembered = saved.get(name)
        # Only what the files cannot show is remembered: a skip, the doctor's result, the search's outcome. A
        # saved "done" for any other step would outlive the files it described.
        if remembered == SKIPPED and name in SKIPPABLE and status != DONE:
            status = SKIPPED
        elif remembered and name in REMEMBERED:
            status = remembered
        steps.append(Step(name, status or PENDING, detail))
    return steps


def mark(root: Path, step: str, status: str) -> None:
    """Remember a step's outcome in the progress file. Raises ValueError for a step that does not exist."""
    if step not in STEPS:
        raise ValueError(f"no such step: {step}")
    if status not in (DONE, SKIPPED, FAILED):
        raise ValueError(f"no such status: {status}")
    if status == SKIPPED and step not in SKIPPABLE:
        raise ValueError(f"{step} cannot be skipped")
    directory = state_dir(root)
    with locked(directory):
        saved = _progress(root)
        saved[step] = status
        replace_file(directory / PROGRESS_NAME, json.dumps(saved))


def files_to_commit(root: Path) -> list[str]:
    """The records and configuration that exist, relative to the project: what a person reviews and commits."""
    found = [CONFIG_NAME] if (root / CONFIG_NAME).exists() else []
    try:
        specs = load_config(root).specs
    except ConfigError:
        return found
    for spec in specs:
        for path in (ledger_path(root, spec), failures_path(root, spec)):
            if path.exists():
                found.append(path.relative_to(root).as_posix())
    return found


def _progress(root: Path) -> dict[str, str]:
    try:
        saved = json.loads((root / STATE_DIR / PROGRESS_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    return {name: status for name, status in saved.items() if name in STEPS and isinstance(status, str)}


def _derived(root: Path, checked: bool) -> dict[str, tuple[str, str]]:
    try:
        config = load_config(root)
    except ConfigError:
        return {}
    found: dict[str, tuple[str, str]] = {"config": (DONE, CONFIG_NAME)}
    waiting, clauses, unbound, bare = 0, 0, 0, 0
    for spec in config.specs:
        try:
            waiting += len(proposed(root, spec))
            path = ledger_path(root, spec)
            ledger = load_ledger(path) if path.exists() else None
        except (LedgerError, ValueError, OSError):
            return found  # the views show the error
        for clause in ledger.clauses if ledger else ():
            clauses += 1
            binding = binding_of(ledger, clause)
            unbound += binding is None or binding.confirmed != binding_hash(binding)
            bare += not accepted_examples(ledger, {clause.id})
    if clauses and not waiting:
        found["clauses"] = (DONE, f"{clauses} accepted")
    if clauses and not unbound:
        found["bindings"] = (DONE, "every clause has a confirmed binding")
    if clauses and not bare:
        found["examples"] = (DONE, "every clause has an example")
    if checked:
        found["check"] = (DONE, "a check has run")
    return found
