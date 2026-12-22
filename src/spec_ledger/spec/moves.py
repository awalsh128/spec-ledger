"""Ledgers and failures files left behind when a spec is renamed or moved (D-206).

A spec's records are found by its path, so `git mv` of the spec alone strands them. This module finds
records that belong to no configured spec and names the spec they most likely moved with, so every reader
can say which file to move instead of showing the spec as having no records. It changes nothing.
"""

from dataclasses import dataclass
from pathlib import Path

from spec_ledger.config import CONFIG_NAME, NOT_SPECS
from spec_ledger.judging.failures import FailuresError, failures_path, load_failures
from spec_ledger.spec.ledger import LedgerError, ledger_path, load_ledger
from spec_ledger.spec.reader import read_spec

LEDGER_SUFFIX, FAILURES_SUFFIX = ".ledger.yaml", ".failures.yaml"
# A spec takes a stranded ledger when at least this share of the ledger's clause anchors are found in it.
MATCHING_SHARE = 0.5


@dataclass(frozen=True)
class StrayRecords:
    """A ledger or failures file that belongs to no configured spec. `spec` is the configured spec it most
    likely moved with, or None when none is found."""

    path: Path
    spec: str | None


def stray_record_errors(root: Path, specs: tuple[str, ...]) -> list[str]:
    """One error for each ledger or failures file under `root` that belongs to none of `specs`. An error
    about a file that moved with a spec starts with that spec's name and gives the `git mv` to run."""
    return [_stray_error(root, stray) for stray in find_stray_records(root, specs)]


def find_stray_records(root: Path, specs: tuple[str, ...]) -> list[StrayRecords]:
    """Ledgers first, then failures files, each sorted by path."""
    configured = {(root / spec).with_suffix("") for spec in specs}
    ledgers = [path for path in _records(root, LEDGER_SUFFIX) if _base(path, LEDGER_SUFFIX) not in configured]
    without_ledger = [spec for spec in specs if not ledger_path(root, spec).exists()]
    strays = [StrayRecords(path, _spec_matching_anchors(root, path, without_ledger)) for path in ledgers]

    moved_with = {_base(stray.path, LEDGER_SUFFIX): stray.spec for stray in strays}
    for path in _records(root, FAILURES_SUFFIX):
        base = _base(path, FAILURES_SUFFIX)
        if base in configured:
            continue
        spec = moved_with.get(base) or _spec_holding_clauses(root, path, specs)
        strays.append(StrayRecords(path, spec))
    return strays


def stray_failures_target(root: Path, spec: str, specs: tuple[str, ...]) -> Path | None:
    """Where the failures file of `spec`, a spec no longer configured, belongs now; None when it is not
    stranded by a move."""
    path = failures_path(root, spec)
    for stray in find_stray_records(root, specs):
        if stray.path == path and stray.spec is not None:
            return failures_path(root, stray.spec)
    return None


def moved_spec_hint(root: Path, missing: str) -> str:
    """For a configured spec file that is gone: the spec it was likely renamed to and the moves to make,
    or "" when its ledger is gone too or matches no Markdown file without a ledger."""
    old_ledger = ledger_path(root, missing)
    if not old_ledger.is_file():
        return ""
    markdown = [
        path.relative_to(root).as_posix() for path in root.rglob("*.md") if _is_project_file(root, path)
    ]
    without_ledger = [spec for spec in sorted(markdown) if not ledger_path(root, spec).exists()]
    spec = _spec_matching_anchors(root, old_ledger, without_ledger)
    if spec is None:
        return ""
    moves = [_git_mv(root, old_ledger, ledger_path(root, spec))]
    if failures_path(root, missing).is_file():
        moves.append(_git_mv(root, failures_path(root, missing), failures_path(root, spec)))
    return f"its ledger matches {spec}: change the entry to {spec} and run {' and '.join(moves)}"


def _stray_error(root: Path, stray: StrayRecords) -> str:
    name = stray.path.relative_to(root).as_posix()
    kind = "ledger" if name.endswith(LEDGER_SUFFIX) else "failures file"
    if stray.spec is None:
        return (
            f"{name}: belongs to no spec in the configuration: "
            "move it beside its spec, or delete it with the "
            "spec's other records if the spec is gone"
        )
    target = ledger_path(root, stray.spec) if kind == "ledger" else failures_path(root, stray.spec)
    move = _git_mv(root, stray.path, target)
    if target.exists():
        existing = target.relative_to(root).as_posix()
        return f"{stray.spec}: its {kind} is still {name}, and {existing} exists: merge them by hand"
    return f"{stray.spec}: its {kind} is still {name}: {move}"


def _spec_matching_anchors(root: Path, ledger: Path, candidates: list[str]) -> str | None:
    """The one candidate spec in which the most of the ledger's clause anchors are found, if enough are."""
    try:
        anchors = {clause.anchor.hash for clause in load_ledger(ledger).clauses}
    except LedgerError:
        return None
    if not anchors:
        return None
    found = {spec: len(anchors & _block_hashes(root, spec)) for spec in candidates}
    best = max(found.values(), default=0)
    winners = [spec for spec, count in found.items() if count == best]
    if best < MATCHING_SHARE * len(anchors) or len(winners) != 1:
        return None
    return winners[0]


def _spec_holding_clauses(root: Path, failures: Path, specs: tuple[str, ...]) -> str | None:
    """The one configured spec without a failures file whose ledger holds every clause the file names."""
    try:
        clauses = {entry.clause for entry in load_failures(failures)}
    except FailuresError:
        return None
    if not clauses:
        return None
    holders = [
        spec
        for spec in specs
        if not failures_path(root, spec).exists() and clauses <= _clause_ids(root, spec)
    ]
    return holders[0] if len(holders) == 1 else None


def _clause_ids(root: Path, spec: str) -> set[str]:
    path = ledger_path(root, spec)
    if not path.is_file():
        return set()
    try:
        return {clause.id for clause in load_ledger(path).clauses}
    except LedgerError:
        return set()


def _block_hashes(root: Path, spec: str) -> set[str]:
    try:
        markdown = (root / spec).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return set()
    return {block.hash for block in read_spec(markdown).clauses}


def _records(root: Path, suffix: str) -> list[Path]:
    return sorted(path for path in root.rglob(f"*{suffix}") if _is_project_file(root, path))


def _is_project_file(root: Path, path: Path) -> bool:
    """A file of this project: not in a skipped folder, nor in a nested project with its own configuration,
    such as a demo or a test fixture, whose records that project reads."""
    relative = path.relative_to(root)
    if not path.is_file() or set(relative.parts) & set(NOT_SPECS):
        return False
    return not any(
        (root / folder / CONFIG_NAME).is_file() for folder in relative.parents if folder != Path(".")
    )


def _base(path: Path, suffix: str) -> Path:
    """The record's path without its suffix, as `(root / spec).with_suffix("")` gives it for its spec."""
    return path.with_name(path.name.removesuffix(suffix))


def _git_mv(root: Path, source: Path, target: Path) -> str:
    return f"git mv {source.relative_to(root).as_posix()} {target.relative_to(root).as_posix()}"
