"""Language kits. A kit is a directory holding a `kit.toml` that says how to build and run one language's
checks, and the adapter that runs inside the container. The core reads the kit; it names no language."""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path

REQUIRED_FIELDS = ("name", "extensions", "source_roots", "build", "run", "artefact")
# Needed only to draft bindings: the tree-sitter query file in the kit, and the grammar package that parses
# it.
OPTIONAL_FIELDS = ("signatures", "grammar", "image", "types", "dependency_files")


class KitError(Exception):
    """A kit that cannot be loaded. The message names the file and the field."""


@dataclass(frozen=True)
class Kit:
    """One loaded kit. `directory` is where its files sit; `run` is the command inside the container, which
    the core runs with the kit directory mounted at /run/spec-ledger/kit."""

    name: str
    extensions: tuple[str, ...]
    source_roots: tuple[str, ...]
    build: str
    run: str
    artefact: str
    directory: Path
    signatures: str | None = None
    grammar: str | None = None
    image: str | None = None  # the base image both containers start from, pinned by digest
    # Drafting: the language's type names mapped to the spec type text a binding gets for them.
    types: dict[str, str] = dataclass_field(default_factory=dict)
    # Files in the project whose change rebuilds the check image, which then runs `build`. A kit without them
    # keeps the Python dependency path in the Docker runner.
    dependency_files: tuple[str, ...] = ()


def kit_directory(name: str) -> Path:
    """The kit of that name that ships with the package."""
    return Path(__file__).with_name(name)


SHIPPED_KITS = ("python", "typescript")


def shipped_kits() -> list[Kit]:
    """Every kit that ships with the package, in the order of SHIPPED_KITS."""
    return [load_kit(kit_directory(name)) for name in SHIPPED_KITS]


def kit_for_module(project: Path, source_roots: Sequence[str], module: str) -> Kit:
    """The shipped kit whose extension the module's file has under a source root. Python when no file is
    found, so a missing module fails as it always has."""
    if module:
        relative = Path(*module.split("."))
        for kit in shipped_kits():
            for source_root in source_roots:
                for extension in kit.extensions:
                    for tail in (relative.with_suffix(extension), relative / f"__init__{extension}"):
                        if (project / source_root / tail).is_file():
                            return kit
    return load_kit(python_kit_directory())


def python_kit_directory() -> Path:
    """The Python kit that ships with the package."""
    return kit_directory("python")


def load_kit(directory: Path) -> Kit:
    """The kit in `directory`. Raises KitError, naming the file and field, when kit.toml is missing, is not
    TOML, has a field the kit format does not know, or lacks a required field."""
    path = directory / "kit.toml"
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise KitError(f"{path}: kit.toml is missing") from error
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise KitError(f"{path}: kit.toml cannot be read: {error}") from error

    unknown = sorted(document.keys() - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS))
    if unknown:
        raise KitError(f"{path}: unknown field {', '.join(unknown)}")
    missing = [field for field in REQUIRED_FIELDS if field not in document]
    if missing:
        raise KitError(f"{path}: missing field {', '.join(missing)}")

    return Kit(
        name=_text(path, document, "name"),
        extensions=_texts(path, document, "extensions"),
        source_roots=_texts(path, document, "source_roots"),
        build=_text(path, document, "build"),
        run=_text(path, document, "run"),
        artefact=_text(path, document, "artefact"),
        directory=directory,
        signatures=_text(path, document, "signatures") if "signatures" in document else None,
        grammar=_text(path, document, "grammar") if "grammar" in document else None,
        image=_text(path, document, "image") if "image" in document else None,
        types=_table(path, document, "types") if "types" in document else {},
        dependency_files=_texts(path, document, "dependency_files") if "dependency_files" in document else (),
    )


def _text(path: Path, document: dict, field: str) -> str:
    value = document[field]
    if not isinstance(value, str):
        raise KitError(f"{path}: {field} must be a string")
    return value


def _table(path: Path, document: dict, field: str) -> dict[str, str]:
    value = document[field]
    if not isinstance(value, dict) or not all(isinstance(item, str) for item in value.values()):
        raise KitError(f"{path}: {field} must be a table of strings")
    return dict(value)


def _texts(path: Path, document: dict, field: str) -> tuple[str, ...]:
    value = document[field]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise KitError(f"{path}: {field} must be a list of strings")
    return tuple(value)
