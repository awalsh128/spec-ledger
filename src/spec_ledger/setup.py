"""`init` and `bind`: draft what the person then reviews. Neither runs project code or a model."""

import ast
import io
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.config import CONFIG_NAME, Config, load_config, parse_config
from spec_ledger.detect import is_folder_inside

AGENT_LINE = (
    "Read the ledger file (*.ledger.yaml) beside each spec. "
    "Do not edit a spec, its ledger or its failures file."
)
YAML_TYPES = {
    "bool": "{ type: bool }",
    "int": "{ type: int }",
    "float": "{ type: float, places: TODO }",
    "str": "{ type: str }",
    "Decimal": "{ type: decimal, places: TODO }",
    "date": "{ type: date }",
    "datetime": "{ type: datetime }",
}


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
    relative = Path(*module.split("."))
    candidates = (
        root / source_root / tail
        for source_root in load_config(root).source_roots
        for tail in (relative.with_suffix(".py"), relative / "__init__.py")
    )
    path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if path is None:
        raise ValueError(f"no module {module} under the source roots")
    return _draft(path, call, name)


def _draft(path: Path, call: str, name: str) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    function = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)
    if function is None:
        raise ValueError(f"no function {name} in {path.name}")
    arguments = (*function.args.args, *function.args.kwonlyargs)
    inputs = "".join(f"    {a.arg}: {_type(a.annotation)}\n" for a in arguments)
    return (
        "binding:\n"
        f"  call: {call}\n"
        "  inputs:   # add the domain: min, max, values\n"
        f"{inputs}"
        "  outputs:\n"
        f"    result: {_type(function.returns)}   # name each output field\n"
        "  errors: []\n"
    )


def _type(annotation: ast.expr | None) -> str:
    written = "" if annotation is None else ast.unparse(annotation).rsplit(".", 1)[-1]
    return YAML_TYPES.get(written, "{ type: TODO }")
