"""`init --detect`: propose the configuration from the folder's layout. It only looks at file names and
`pyproject.toml`; it reads no spec text and runs no project code."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from spec_ledger.config import NOT_SPECS, ConfigError, parse_config

# Known spec layouts, most specific first. Each is a pattern relative to the project and the tool it comes from.
SPEC_LAYOUTS = (
    (".kiro/specs/*/requirements.md", "Kiro"),
    ("specs/*/spec.md", "Spec Kit"),
    # OpenSpec nests capabilities by domain, as in openspec/specs/identity/user-auth/spec.md.
    ("openspec/specs/**/spec.md", "OpenSpec"),
    ("SPEC.md", "a root SPEC.md"),
)
DOCS_PATTERN = "docs/**/*.md"  # the fallback: any Markdown under docs/, which may not all be specs


@dataclass(frozen=True)
class Proposal:
    """What `init --detect` would write, and what it found it by. Either list may be empty: the person fills it in."""

    specs: tuple[str, ...]
    source_roots: tuple[str, ...]
    notes: tuple[str, ...]


def detect(root: Path) -> Proposal:
    """The spec patterns and source roots found under `root`. A pattern is kept only if the loader would accept it."""
    specs, notes = _detect_specs(root)
    roots, root_notes = _detect_source_roots(root)
    return Proposal(tuple(specs), tuple(roots), tuple(notes + root_notes))


def _detect_specs(root: Path) -> tuple[list[str], list[str]]:
    found, notes = [], []
    for pattern, tool in SPEC_LAYOUTS:
        problem = _problem(root, pattern)
        if problem is None:
            found.append(pattern)
            notes.append(f"specs: {pattern} ({tool})")
        elif _matched_files(problem):
            notes.append(f"specs: {pattern} ({tool}) skipped: {problem}")
    if found:
        return found, notes
    if _problem(root, DOCS_PATTERN) is None:
        return [DOCS_PATTERN], notes + [f"specs: {DOCS_PATTERN} (no spec layout found, so every Markdown file under docs/)"]
    return [], notes + ["specs: no spec files found; pass --spec"]


def _problem(root: Path, pattern: str) -> str | None:
    """Why the loader would refuse the pattern, or None when it would accept it."""
    try:
        parse_config(root, {"specs": [pattern], "source_roots": ["."]}, root / pattern)
    except ConfigError as error:
        return str(error)
    return None


def _matched_files(problem: str) -> bool:
    """Whether the loader refused a pattern that did match files, so the person should be told why."""
    return "nothing matches" not in problem and "no such file" not in problem


def _detect_source_roots(root: Path) -> tuple[list[str], list[str]]:
    declared = [path for path in _declared_roots(root) if is_folder_inside(root, path)]
    if declared:
        return _ordered(declared), [f"source roots: {', '.join(_ordered(declared))} (from pyproject.toml)"]
    if is_folder_inside(root, "src"):
        return ["src"], ["source roots: src (the folder exists)"]
    # A flat layout would need "." as the root, which copies the specs and tests too: left to the person.
    return [], ["source roots: none found; pass --source (for packages at the top of the project, --source .)"]


def _declared_roots(root: Path) -> list[str]:
    """The folders a build tool's section of `pyproject.toml` says hold the packages."""
    try:
        tool = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {})
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []
    if not isinstance(tool, dict):
        return []
    return [*_setuptools_roots(tool), *_hatch_roots(tool), *_poetry_roots(tool)]


def _setuptools_roots(tool: dict) -> list[str]:
    setuptools = _table(tool, "setuptools")
    where = _table(_table(setuptools, "packages"), "find").get("where", [])
    package_dir = _table(setuptools, "package-dir").get("", None)
    return [*_strings(where), *_strings([package_dir])]


def _hatch_roots(tool: dict) -> list[str]:
    wheel = _table(_table(_table(_table(tool, "hatch"), "build"), "targets"), "wheel")
    # Only "<folder>/<package>": a deeper path does not say which folder imports start from.
    return [Path(package).parts[0] for package in _strings(wheel.get("packages", [])) if len(Path(package).parts) == 2]


def _poetry_roots(tool: dict) -> list[str]:
    packages = _table(tool, "poetry").get("packages", [])
    return [entry["from"] for entry in packages if isinstance(entry, dict) and isinstance(entry.get("from"), str)]


def _table(parent: dict, key: str) -> dict:
    value = parent.get(key)
    return value if isinstance(value, dict) else {}


def _strings(values: object) -> list[str]:
    return [value for value in values if isinstance(value, str)] if isinstance(values, list) else []


def is_folder_inside(root: Path, relative: str) -> bool:
    """A real folder that stays under `root` once symlinks are followed, not an absolute path or one of the
    folders specs skip."""
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or set(path.parts) & set(NOT_SPECS):
        return False
    folder = (root / path).resolve()
    return folder.is_dir() and folder.is_relative_to(root.resolve())


def _ordered(paths: list[str]) -> list[str]:
    return list(dict.fromkeys(Path(path).as_posix() for path in paths))
