"""`init` and `bind`: draft what the person then reviews. Neither runs project code or a model."""

import ast
from pathlib import Path

from spec_ledger.config import CONFIG_NAME, load_config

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
    """Write the configuration file. Raises ValueError rather than replace one."""
    path = root / CONFIG_NAME
    if path.exists():
        raise ValueError(f"{path} already exists")
    quoted = ", ".join(f"'{spec}'" for spec in specs)
    roots = ", ".join(f"'{each}'" for each in source_roots)
    path.write_text(f"specs: [{quoted}]\nsource_roots: [{roots}]\n", encoding="utf-8")
    load_config(root)
    return path


def draft_binding(root: Path, call: str) -> str:
    """A binding read from the function's signature, to paste under a clause and complete."""
    module, _, name = call.partition(":")
    relative = Path(*module.split("."))
    for source_root in load_config(root).source_roots:
        for path in (root / source_root / relative.with_suffix(".py"), root / source_root / relative / "__init__.py"):
            if path.is_file():
                return _draft(path, call, name)
    raise ValueError(f"no module {module} under the source roots")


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
