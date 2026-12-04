"""The failures file beside a ledger: what failed, and what it takes to clear it.

A failure is removed only here, by `after_run`. Anything unclear leaves it in place.
"""

import io
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime
from pathlib import Path

from ruamel.yaml import YAML, YAMLError

from spec_ledger.store import locked, replace_file

FORMAT_VERSION = "1"
EXAMPLES = "examples"
FLAKY_PASSES_TO_CLEAR = 20  # Q-75


class FailuresError(Exception):
    """The file cannot be read as a failures file. It is a record error, never "no failures"."""


@dataclass(frozen=True)
class Failure:
    clause: str
    kind: str
    result: str  # fail | flaky | error
    failed: tuple[str, ...]  # checks not yet passed or confirmed removed
    deleted: tuple[str, ...]  # names seen gone; only a confirmation clears them
    flaky: tuple[str, ...]  # names that have been flaky since the failure was recorded
    detail: str
    binding_hash: str  # the binding the failure was recorded with
    code_hash: str
    check_hash: str
    env_hash: str
    oracle_version: str
    recorded_at: str
    passes: dict[str, int] = field(default_factory=dict)  # passing runs in a row, for flaky names


@dataclass(frozen=True)
class ClauseRun:
    """What one `check` saw of a clause, in the terms the failures file needs."""

    clause: str
    started: datetime
    accepted: tuple[str, ...]  # ids of the examples the clause uses now
    verdicts: dict[str, str]  # example id to pass | fail | flaky | error, for those that ran
    result: str | None
    detail: str
    binding_hash: str
    code_hash: str
    check_hash: str
    env_hash: str
    oracle_version: str
    anchor_matched: bool


def after_run(entry: Failure | None, run: ClauseRun, now: datetime) -> Failure | None:
    """The clause's entry once this run is applied to it; None when nothing is left."""
    newly_failed = tuple(name for name, verdict in run.verdicts.items() if verdict != "pass")
    if entry is not None:
        entry = _clear(entry, run)
    if not newly_failed:
        return entry if entry and entry.failed else None

    failed = _joined(entry.failed if entry else (), newly_failed)
    flaky = _joined(entry.flaky if entry else (), [n for n in newly_failed if run.verdicts[n] == "flaky"])
    passes = {**(entry.passes if entry else {}), **{name: 0 for name in newly_failed if name in flaky}}
    return Failure(
        clause=run.clause,
        kind=EXAMPLES,
        result=run.result,
        failed=failed,
        deleted=entry.deleted if entry else (),
        flaky=flaky,
        detail=run.detail,
        # Moves only when the person confirms a binding change (Q-41).
        binding_hash=entry.binding_hash if entry else run.binding_hash,
        code_hash=run.code_hash,
        check_hash=run.check_hash,
        env_hash=run.env_hash,
        oracle_version=run.oracle_version,
        recorded_at=now.isoformat(),
        passes=passes,
    )


def _clear(entry: Failure, run: ClauseRun) -> Failure:
    # A run that began before the failure was recorded may have seen older code or records (Q-43).
    if datetime.fromisoformat(entry.recorded_at) >= run.started:
        return entry
    deleted = _joined(entry.deleted, [name for name in entry.failed if name not in run.accepted])
    entry = replace(entry, deleted=deleted)
    if not run.anchor_matched or run.binding_hash != entry.binding_hash:
        return entry

    cleared = set()
    passes = dict(entry.passes)
    for name in entry.failed:
        if name in deleted or run.verdicts.get(name) != "pass":
            continue
        if name in entry.flaky:
            passes[name] = passes.get(name, 0) + 1
            if passes[name] < FLAKY_PASSES_TO_CLEAR:
                continue
        cleared.add(name)

    return replace(
        entry,
        failed=tuple(name for name in entry.failed if name not in cleared),
        flaky=tuple(name for name in entry.flaky if name not in cleared),
        passes={name: count for name, count in passes.items() if name not in cleared},
    )


def _joined(first: tuple[str, ...], more) -> tuple[str, ...]:
    return tuple(dict.fromkeys((*first, *more)))


def load_failures(path: Path) -> tuple[Failure, ...]:
    """The entries in the file; none when there is no file."""
    if not path.exists() and not path.is_symlink():
        return ()
    try:
        document = YAML(typ="base", pure=True).load(path.read_text(encoding="utf-8"))
        if set(document) != {"version", "failures"} or document["version"] != FORMAT_VERSION:
            raise ValueError("expected version 1 and a list of failures")
        # Anything but a list, or two entries for a clause, could hide a failure.
        if not isinstance(document["failures"], list):
            raise ValueError("failures: expected a list")
        entries = tuple(_parse_entry(item) for item in document["failures"])
        if len({(entry.clause, entry.kind) for entry in entries}) != len(entries):
            raise ValueError("two entries for one clause; merge them by hand")
        return entries
    except (OSError, UnicodeDecodeError, YAMLError, ValueError, TypeError, AttributeError) as error:
        raise FailuresError(f"{path}: not a failures file: {error}") from error


def _parse_entry(item: dict) -> Failure:
    """Raises ValueError or TypeError for anything but exactly the fields of a Failure."""
    known = {each.name for each in fields(Failure)}
    required = known - {"passes"}
    if not required <= set(item) <= known:
        raise ValueError(f"an entry must have {', '.join(sorted(required))}")
    values = {"passes": {}, **item}
    for name in ("failed", "deleted", "flaky"):
        if not isinstance(values[name], list) or not all(isinstance(each, str) for each in values[name]):
            raise ValueError(f"{name}: expected a list of names")
        values[name] = tuple(values[name])
    values["passes"] = {name: int(count) for name, count in values["passes"].items()}
    for name in required - {"failed", "deleted", "flaky"}:
        if not isinstance(values[name], str):
            raise ValueError(f"{name}: expected text")
    if datetime.fromisoformat(values["recorded_at"]).tzinfo is None:
        raise ValueError("recorded_at: expected a time zone")
    if not values["failed"]:
        raise ValueError("failed: is empty")
    return Failure(**values)


def update_failures(path: Path, change: Callable[[tuple[Failure, ...]], tuple[Failure, ...]]) -> None:
    """Apply `change` to what the file holds now. A damaged file raises and is left as it is."""
    with locked(path.parent):
        before = load_failures(path)
        after = tuple(change(before))
        if after == before:
            return
        entries = [_plain(entry) for entry in after]
        output = io.StringIO()
        yaml = YAML(typ="safe", pure=True)
        yaml.default_flow_style = False
        yaml.sort_base_mapping_type_on_output = False
        yaml.allow_unicode = True
        yaml.dump({"version": int(FORMAT_VERSION), "failures": entries}, output)
        replace_file(path, output.getvalue())


def _plain(entry: Failure) -> dict:
    values = asdict(entry)
    return {name: list(value) if isinstance(value, tuple) else value for name, value in values.items()}
