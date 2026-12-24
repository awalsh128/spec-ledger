"""`init` and `bind`: draft what the person then reviews. Neither runs project code or a model."""

import io
import re
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.config import CONFIG_NAME, Config, load_config, parse_config
from spec_ledger.detect import is_folder_inside
from spec_ledger.kits import Kit, files_of_module, parse_call, shipped_kits
from spec_ledger.signatures import DoesNotParse, Signature, functions_in

DOTTED_NAME = re.compile(r"\w+(\.\w+)+")
AGENT_LINE = (
    "Read the ledger file (*.ledger.yaml) beside each spec. "
    "Do not edit a spec, its ledger or its failures file."
)


def init_project(root: Path, specs: list[str], source_roots: list[str]) -> Path:
    """Write the configuration file. Raises ValueError rather than replace one, and ConfigError, writing
    nothing, when the specs do not resolve.
    """
    path = root / CONFIG_NAME
    if path.exists():
        raise ValueError(f"{path} already exists")
    parse_config(root, {"specs": specs, "source_roots": source_roots}, path)
    with path.open("x", encoding="utf-8") as file:  # "x": never replace a file made since the check above
        file.write(config_text(specs, source_roots))
    return path


def check_choices(root: Path, specs: list[str], source_roots: list[str]) -> Config:
    """The checks `init --detect` makes before it writes, shared with the Set up page so both refuse the same
    choices. Raises ValueError for an existing file, an empty list or a source root that is not a folder
    inside the project, and ConfigError for spec patterns the loader refuses."""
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
    parsed = parse_call(call)
    module, name = parsed.module, parsed.name
    source_roots = load_config(root).source_roots
    candidates = (
        (files_of_module(kit, root / source_root, module), kit)
        for kit in shipped_kits()
        for source_root in source_roots
    )
    found = next(((files, kit) for files, kit in candidates if files), None)
    if found is None:
        raise ValueError(f"no module {module} under the source roots")
    files, kit = found
    if kit.module_is_folder:
        signatures = [signature for path in files for signature in _signatures(path, kit)]
        return _draft(module, call, name, signatures, kit)
    return _draft(files[0].name, call, name, _signatures(files[0], kit), kit)


def _signatures(path: Path, kit: Kit) -> list[Signature]:
    try:
        return functions_in(path.read_bytes(), kit)
    except DoesNotParse as error:
        raise ValueError(f"{path.name} does not parse") from error


def _draft(place: str, call: str, name: str, signatures: list[Signature], kit: Kit) -> str:
    """The draft's text. `place` is the file or folder the signatures come from, for the messages."""
    named = [each for each in signatures if each.name == name]
    if kit.refuse_overloads and len(named) > 1:
        # Which one a call means is not in the file, so the person picks the function by another name.
        raise ValueError(f"{name} is overloaded in {place}: {len(named)} functions have that name")
    function = named[0] if named else None
    if function is None:
        raise ValueError(f"no function {name} in {place}")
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
    written = "".join(annotation.split())
    if DOTTED_NAME.fullmatch(written):  # `[]big.Rat` is a list, so it does not count by its last part
        written = written.rsplit(".", 1)[-1]
    return kit.types.get(written, "{ type: TODO }")
