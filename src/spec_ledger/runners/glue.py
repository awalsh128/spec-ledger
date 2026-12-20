"""The glue a kit's compile step links with the project: a file the core writes for each check from the
ledger's bindings, so the compiler checks every call against the function's real definition.

A kit names its generator in kit.toml (`glue = "cpp"`). A binding the generator cannot write a call for is not
an error of the whole check: it gets an entry that cannot start, and the entry says why.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from spec_ledger.kits import Kit
from spec_ledger.runners.cpp_glue import cpp_source
from spec_ledger.runners.go_glue import go_source
from spec_ledger.runners.runner import CannotStart
from spec_ledger.spec.ledger import Binding


@dataclass(frozen=True)
class Glue:
    """The generated source for the compile step, and the source roots for its include path."""

    source: str
    roots: str
    file_name: str = "glue.cpp"


def _cpp_glue(kit: Kit, project: Path, source_roots: list[str], bindings: tuple[Binding, ...]) -> Glue:
    roots = "".join(f"{root}\n" for root in source_roots)
    return Glue(cpp_source(kit, project, source_roots, bindings), roots=roots)


def _go_glue(kit: Kit, project: Path, source_roots: list[str], bindings: tuple[Binding, ...]) -> Glue:
    return Glue(go_source(kit, project, source_roots, bindings), roots="", file_name="glue.go")


# Each generator a kit can name in kit.toml, by that name.
GENERATORS: dict[str, Callable[[Kit, Path, list[str], tuple[Binding, ...]], Glue]] = {
    "cpp": _cpp_glue,
    "go": _go_glue,
}


def generate(kit: Kit, project: Path, source_roots: list[str], bindings: tuple[Binding, ...]) -> Glue | None:
    """The glue for the kit's bindings, or None when the kit needs none. Raises CannotStart when the project
    cannot be compiled by the kit at all."""
    if not kit.glue:
        return None
    generator = GENERATORS.get(kit.glue)
    if generator is None:
        raise CannotStart(f"the kit names a glue generator this core does not have: {kit.glue}")
    return generator(kit, project, source_roots, bindings)
