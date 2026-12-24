"""The configuration file: which specs to read and where the code they describe lives."""

import logging
import os
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dataclasses_json import DataClassJsonMixin
from ruamel.yaml import YAML, YAMLError

CONFIG_NAME = "spec-ledger.yaml"
# A broad pattern would otherwise pick up installed packages and the tool's own files.
NOT_SPECS = (".git", ".venv", "node_modules", ".spec-ledger")
log = logging.getLogger(__name__)


class ConfigError(Exception):
    """The configuration file is missing or invalid."""


@dataclass(frozen=True)
class Limits(DataClassJsonMixin):
    """What one run of project code may use."""

    case_seconds: int = 5
    process_seconds: int = 60
    memory_mb: int = 512


@dataclass(frozen=True)
class SamplerChoice:
    """Which agent CLI a search samples with. An empty model leaves the choice to the CLI."""

    agent: str
    model: str = ""


@dataclass(frozen=True)
class Config:
    """The configuration file, with spec patterns expanded."""

    specs: tuple[str, ...]
    source_roots: tuple[str, ...]
    limits: Limits
    cmake_target: str | None = None  # the library a CMake project's calls link against, when it has several
    sampler: SamplerChoice | None = None  # None without the section; the agent's name is not checked here


def load_config(root: Path) -> Config:
    """Raises ConfigError for a missing or invalid file."""
    path = root / CONFIG_NAME
    try:
        document = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, YAMLError) as error:
        raise ConfigError(f"{path}: cannot be read: {error}") from error
    return parse_config(root, document, path)


def parse_config(root: Path, document: object, path: Path) -> Config:
    """Check a loaded document and expand its spec patterns. `path` only names the file in errors.
    Raises ConfigError.
    """
    if not isinstance(document, dict):
        raise ConfigError(f"{path}: expected a mapping")
    unknown = document.keys() - {"specs", "source_roots", "limits", "cmake", "sampler"}
    if unknown:
        raise ConfigError(f"{path}: unknown key {', '.join(sorted(map(str, unknown)))}")

    limits = document.get("limits", {})
    known_limits = Limits.__dataclass_fields__
    if not isinstance(limits, dict) or any(
        name not in known_limits or type(value) is not int or value < 1 for name, value in limits.items()
    ):
        raise ConfigError(f"{path}: limits: expected whole numbers for {', '.join(known_limits)}")

    return Config(
        specs=_expand(root, _paths(document, "specs", path), path),
        source_roots=_paths(document, "source_roots", path),
        limits=Limits(**limits),
        cmake_target=_cmake_target(document, path),
        sampler=_sampler(document, path),
    )


def _cmake_target(document: dict, path: Path) -> str | None:
    """The target the `cmake` section names, or None without the section."""
    if "cmake" not in document:
        return None
    problem = f"{path}: cmake: expected one key, target, with the name of a library target"
    cmake = document["cmake"]
    if not isinstance(cmake, dict) or cmake.keys() != {"target"}:
        raise ConfigError(problem)
    target = cmake["target"]
    if not isinstance(target, str) or not target:
        raise ConfigError(problem)
    return target


def _sampler(document: dict, path: Path) -> SamplerChoice | None:
    """The agent the `sampler` section names, or None without the section. Any other key is refused, so that a
    project cannot name an image or a command."""
    if "sampler" not in document:
        return None
    sampler = document["sampler"]
    if (
        not isinstance(sampler, dict)
        or "agent" not in sampler
        or sampler.keys() - {"agent", "model"}
        or not all(isinstance(value, str) and value for value in sampler.values())
    ):
        raise ConfigError(f"{path}: sampler: expected agent, and optionally model, each a name")
    return SamplerChoice(sampler["agent"], sampler.get("model", ""))


def _expand(root: Path, entries: tuple[str, ...], config_path: Path) -> tuple[str, ...]:
    """Each entry is a file or a glob pattern. Matches are sorted, and a file is listed once."""
    specs: dict[str, None] = {}  # an ordered set
    for entry in entries:
        specs.update(dict.fromkeys(_expand_entry(root, entry, config_path)))

    by_ledger: dict[Path, str] = {}
    for spec in specs:
        other = by_ledger.setdefault(Path(spec).with_suffix(""), spec)
        if other != spec:
            raise ConfigError(f"{config_path}: specs: {other} and {spec} would share the same ledger")
    return tuple(specs)


def walk_project(root: Path, suffix: str = "") -> Iterator[Path]:
    """Every file under the folder whose name ends with `suffix`, never entering the folders specs skip. A
    folder that cannot be listed is skipped with a warning."""
    for folder, subfolders, names in os.walk(root, onerror=_warn_skipped):
        subfolders[:] = [name for name in subfolders if name not in NOT_SPECS]
        yield from (Path(folder, name) for name in names if name.endswith(suffix))


def _warn_skipped(error: OSError) -> None:
    _warn_once(os.path.realpath(error.filename), error.strerror)


@cache
def _warn_once(folder: str, reason: str) -> None:
    """Cached so that a command that walks the project several times names the folder once."""
    log.warning("Skipped a folder that cannot be read: %s: %s", folder, reason)


def spec_files(root: Path, entry: str) -> list[str]:
    """The spec files one `specs` entry matches, as the loader expands it. Raises ConfigError when it would
    refuse the entry."""
    return _expand_entry(root, entry, root / CONFIG_NAME)


def _expand_entry(root: Path, entry: str, config_path: Path) -> list[str]:
    # An existing file wins, so a name holding [ or * needs no escaping.
    if (root / entry).is_file():
        return [Path(entry).as_posix()]
    if not any(mark in entry for mark in "*?["):
        # Imported here: the module reads ledgers and specs, which need this one.
        from spec_ledger.spec.moves import moved_spec_hint

        hint = moved_spec_hint(root, entry)
        raise ConfigError(f"{config_path}: specs: no such file: {entry}" + (f"; {hint}" if hint else ""))
    if Path(entry).is_absolute():
        raise ConfigError(f"{config_path}: specs: a pattern must be relative: {entry}")
    try:
        found = [path.relative_to(root) for path in root.glob(entry) if path.is_file()]
    except ValueError as error:
        raise ConfigError(f"{config_path}: specs: invalid pattern {entry}: {error}") from error

    matches = sorted(
        path.as_posix()
        for path in found
        if not set(path.parts) & set(NOT_SPECS)
        and not path.name.endswith((CONFIG_NAME, ".ledger.yaml", ".failures.yaml"))
    )
    if not matches:
        raise ConfigError(f"{config_path}: specs: nothing matches {entry}")
    return matches


def _paths(document: dict, key: str, path: Path) -> tuple[str, ...]:
    value = document.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{path}: {key}: expected a list of paths")
    return tuple(value)
