"""`init` and `bind`: draft what the person then reviews. Neither runs project code or a model."""

import io
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.config import CONFIG_NAME, Config, load_config, parse_config
from spec_ledger.detect import is_folder_inside
from spec_ledger.kits import Kit, module_files, shipped_kits
from spec_ledger.signatures import DoesNotParse, Signature, functions_in

AGENT_LINE = (
    "Read the ledger file (*.ledger.yaml) beside each spec. "
    "Do not edit a spec, its ledger or its failures file."
)


def init_project(root: Path, specs: list[str], source_roots: list[str]) -> Path:
    """Write the configuration file. Raises ValueError rather than replace one, and ConfigError, writing
    nothing, when the specs do not resolve."""
    path = root / CONFIG_NAME
    if path.exists():
        raise ValueError(f"{path} already exists")
    parse_config(root, {"specs": specs, "source_roots": source_roots}, path)
    with path.open("x", encoding="utf-8") as file:  # "x": never replace a file made since the check above
        file.write(config_text(specs, source_roots))
    return path


def check_choices(root: Path, specs: list[str], source_roots: list[str]) -> Config:
    """The checks `init --detect` makes before it writes, shared with the Set up page so both refuse the same
    choices. Raises ValueError for an existing file, an empty list or a source root that is not a folder inside
    the project, and ConfigError for spec patterns the loader refuses."""
    path = root / CONFIG_NAME
    if path.exists():
        raise ValueError(f"{path} already exists")
    if not specs or not source_roots:
        raise ValueError("give at least one spec pattern and one source root")
    for each in source_roots:
        if not is_folder_inside(root, each):
            raise ValueError(f"source root {each}: not a folder inside the project")
    return parse_config(root, {"specs": specs, "source_roots": source_roots}, path)


def config_text(specs: list[str], source_roots: list[str]) -> str:
    """The configuration file's text."""
    stream = io.StringIO()
    YAML(typ="safe", pure=True).dump({"specs": specs, "source_roots": source_roots}, stream)
    return stream.getvalue()


def draft_binding(root: Path, call: str) -> str:
    """A binding read from the function's signature, to paste under a clause and complete."""
    module, _, name = call.partition(":")
    candidates = (
        (root / source_root / tail, kit)
        for kit in shipped_kits()
        for source_root in load_config(root).source_roots
        for tail in module_files(kit, module)
    )
    found = next(((candidate, kit) for candidate, kit in candidates if candidate.is_file()), None)
    if found is None:
        raise ValueError(f"no module {module} under the source roots")
    path, kit = found
    try:
        signatures = functions_in(path.read_bytes(), kit)
    except DoesNotParse as error:
        raise ValueError(f"{path.name} does not parse") from error
    return _draft(path, call, name, signatures, kit)


def _draft(path: Path, call: str, name: str, signatures: list[Signature], kit: Kit) -> str:
    named = [each for each in signatures if each.name == name]
    if kit.refuse_overloads and len(named) > 1:
        # Which one a call means is not in the file, so the person picks the function by another name.
        raise ValueError(f"{name} is overloaded in {path.name}: {len(named)} functions have that name")
    function = named[0] if named else None
    if function is None:
        raise ValueError(f"no function {name} in {path.name}")
    if function.refusal:
        raise ValueError(function.refusal)
    inputs = "".join(f"    {each.name}: {_type(each.annotation, kit)}\n" for each in function.parameters)
    return (
        "binding:\n"
        f"  call: {call}\n"
        "  inputs:   # add the domain: min, max, values\n"
        f"{inputs}"
        "  outputs:\n"
        f"    result: {_type(function.returns, kit)}   # name each output field\n"
        "  errors: []\n"
    )


def _type(annotation: str, kit: Kit) -> str:
    """The spec type for an annotation, from the kit's `types` table. A dotted name counts by its last part:
    datetime.date is date. A name the table does not know is left for the person."""
    written = "".join(annotation.split()).rsplit(".", 1)[-1]
    return kit.types.get(written, "{ type: TODO }")
