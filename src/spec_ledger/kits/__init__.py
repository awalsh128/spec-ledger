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
OPTIONAL_FIELDS = (
    "signatures",
    "grammar",
    "image",
    "types",
    "dependency_files",
    "compile",
    "compile_cache",
    "environment",
    "facade_suffix",
    "refuse_overloads",
    "async_functions",
    "glue",
    "module_separator",
)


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
    # Compiling, when the code needs it: `compile` runs once per check in a container with no network. It
    # reads the source roots at their project paths under its working directory, and writes its output (the
    # compiled classes and runtime jars) to /run/spec-ledger/out, which the check containers mount read-only.
    compile: str | None = None
    # A directory the compile writes to besides its output (a build tool's cache), copied from the image.
    compile_cache: str | None = None
    # Environment variables set in the image and in the compile container.
    environment: dict[str, str] = dataclass_field(default_factory=dict)
    # A module can name the file that holds it through a suffix on its class: a Kotlin file `Discount.kt` has
    # the class `DiscountKt`. Empty for a kit whose module is its file.
    facade_suffix: str = ""
    # Drafting refuses a name defined more than once in a file, where the language does not say which one a
    # call means. Off by default, which keeps the first definition.
    refuse_overloads: bool = False
    # Drafting reads async functions too, because the adapter awaits them. Off by default, which leaves them
    # out.
    async_functions: bool = False
    # A generator the core runs to write a file the compile step needs from the ledger's bindings, named by the
    # kit (`cpp`). Empty for a kit that needs none.
    glue: str = ""
    # What separates the parts of a module name in a binding: `.` for `com.example.Pricing`, `/` for a header
    # path such as `lib/price`.
    module_separator: str = "."


def kit_directory(name: str) -> Path:
    """The kit of that name that ships with the package."""
    return Path(__file__).with_name(name)


SHIPPED_KITS = ("python", "typescript", "java", "kotlin", "cpp")


def shipped_kits() -> list[Kit]:
    """Every kit that ships with the package, in the order of SHIPPED_KITS."""
    return [load_kit(kit_directory(name)) for name in SHIPPED_KITS]


def kit_for_module(project: Path, source_roots: Sequence[str], module: str) -> Kit:
    """The shipped kit whose extension the module's file has under a source root. Python when no file is
    found, so a missing module fails as it always has."""
    if module:
        for kit in shipped_kits():
            for source_root in source_roots:
                for tail in module_files(kit, module):
                    if (project / source_root / tail).is_file():
                        return kit
    return load_kit(python_kit_directory())


def module_files(kit: Kit, module: str) -> list[Path]:
    """The files, relative to a source root, that may hold `module` in this kit, in the order to look."""
    relative = Path(*module.split(kit.module_separator))
    stems = [relative]
    if kit.facade_suffix and relative.name.endswith(kit.facade_suffix) and relative.name != kit.facade_suffix:
        stems.append(relative.with_name(relative.name[: -len(kit.facade_suffix)]))
    files = [stem.with_suffix(extension) for stem in stems for extension in kit.extensions]
    return files + [relative / f"__init__{extension}" for extension in kit.extensions]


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
        compile=_text(path, document, "compile") if "compile" in document else None,
        compile_cache=_text(path, document, "compile_cache") if "compile_cache" in document else None,
        environment=_table(path, document, "environment") if "environment" in document else {},
        facade_suffix=_text(path, document, "facade_suffix") if "facade_suffix" in document else "",
        refuse_overloads=_flag(path, document, "refuse_overloads"),
        async_functions=_flag(path, document, "async_functions"),
        glue=_text(path, document, "glue") if "glue" in document else "",
        module_separator=_text(path, document, "module_separator") if "module_separator" in document else ".",
    )


def _text(path: Path, document: dict, field: str) -> str:
    value = document[field]
    if not isinstance(value, str):
        raise KitError(f"{path}: {field} must be a string")
    return value


def _flag(path: Path, document: dict, field: str) -> bool:
    if field not in document:
        return False
    value = document[field]
    if not isinstance(value, bool):
        raise KitError(f"{path}: {field} must be true or false")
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
