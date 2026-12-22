"""Fill in a binding on the review page. Saving writes the binding unconfirmed: nothing runs against it until
the person confirms it in `confirm.py`, and no path here writes a `confirmed` value, an example or a decision.
"""

import copy
import inspect
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.config import NOT_SPECS, load_config
from spec_ledger.kits import Kit, files_of_module, module_of, parse_call, shipped_kits
from spec_ledger.setup import draft_binding
from spec_ledger.signatures import DoesNotParse, functions_in
from spec_ledger.spec.ledger import Binding, LedgerError, ledger_path, load_ledger
from spec_ledger.spec.ledger_writer import edit_ledger
from spec_ledger.spec.reader import ensure_readable
from spec_ledger.spec.records import record_errors
from spec_ledger.spec.values import SCALAR_NAMES

# A call in any kit's language, `module:function`. Nothing that is not a name gets into the ledger.
# The module is `.` (a Go package in the source root itself) or names joined by `.` or `/`.
MODULE = r"\.|[\w-]+(?:[./][\w-]+)*"
# The function is a name, a C++ name in its namespaces (`shop::price`) or `Class.method`.
FUNCTION = r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*(?:\.[A-Za-z_]\w*)?"
CALL_PATTERN = re.compile(f"(?:{MODULE}):(?:{FUNCTION})")
TYPE_NAMES = (*SCALAR_NAMES, "list", "optional", "record")
BINDING_KEYS = ("call", "inputs", "outputs", "errors")
SUGGESTIONS = 5
MAX_SOURCE_BYTES = 1_000_000
WORD = re.compile(r"[a-z]{3,}")
# Words that join a clause together and say nothing about which function it is.
FILLER = frozenset(
    [
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "are",
        "all",
        "any",
        "each",
        "when",
        "than",
        "then",
        "its",
        "not",
        "get",
        "gets",
        "has",
        "have",
        "from",
        "into",
    ]
)


@dataclass(frozen=True)
class Candidate:
    """A function that may be the one a clause is about. `call` is `module:function` or
    `module:Class.method`."""

    call: str
    score: int
    summary: str


def suggest_functions(root: Path, clause_text: str) -> list[Candidate]:
    """Public functions and methods under the source roots whose name or docstring shares words with the
    clause, best first.
    Only reads source files as text: nothing is imported or run."""
    wanted = _words(clause_text)
    kits = {extension: kit for kit in shipped_kits() for extension in kit.extensions}
    found = []
    for source_root in load_config(root).source_roots:
        base = (root / source_root).resolve()
        for path in sorted(base.rglob("*")):
            if path.suffix in kits and path.is_file():
                found.extend(_candidates_in(base, path, wanted, kits[path.suffix]))
    found.sort(key=lambda candidate: (-candidate.score, candidate.call))
    return found[:SUGGESTIONS]


def _candidates_in(base: Path, path: Path, wanted: set[str], kit: Kit) -> list[Candidate]:
    relative = path.relative_to(base)
    module = module_of(kit, relative)
    if module is None or set(relative.parts) & {*NOT_SPECS, "__pycache__"}:
        return []
    try:
        if not path.resolve().is_relative_to(base) or path.stat().st_size > MAX_SOURCE_BYTES:
            # A link out of the source root, or a file too big to be worth reading on every page view.
            return []
        source = path.read_bytes()
        source.decode("utf-8")
        signatures = functions_in(source, kit)
    except (OSError, UnicodeDecodeError, DoesNotParse):
        return []
    candidates = []
    for function in signatures:
        if function.refusal or any(part.startswith("_") for part in function.name.split(".")):
            continue
        docstring = inspect.cleandoc(function.docstring)
        summary = docstring.splitlines()[:1]
        score = len(wanted & _words(f"{function.name.replace('_', ' ')} {docstring}"))
        if score:
            candidates.append(Candidate(f"{module}:{function.name}", score, summary[0] if summary else ""))
    return candidates


def _words(text: str) -> set[str]:
    """The clause's or function's words, trimmed to a stem so "orders" meets "order" and "shipping" meets
    "ship".
    """
    return {_stem(word) for word in WORD.findall(text.lower()) if word not in FILLER}


def _stem(word: str) -> str:
    for suffix in ("ing", "es", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word.removesuffix(suffix)
    return word


def draft_fields(root: Path, call: str) -> dict:
    """The binding `bind` would draft for the call, as the fields the form edits. Types it cannot tell are
    `TODO`, which saving refuses until the person replaces them."""
    return YAML(typ="safe", pure=True).load(draft_binding(root, call))["binding"]


def binding_from_form(form: dict[str, list[str]]) -> dict:
    """The binding the page's form fields describe: `call`, `in.<name>.<attribute>`, `out.<n>.<attribute>` and
    `errors` (comma separated). An empty field is left out."""
    inputs: dict[str, dict] = {}
    outputs: dict[str, dict] = {}
    output_names: dict[str, str] = {}
    for field, values in form.items():
        kind, _, rest = field.partition(".")
        value = values[0].strip()
        if kind == "in" and "." in rest:
            name, _, attribute = rest.rpartition(".")
            _set(inputs.setdefault(name, {}), attribute, value)
        elif kind == "out" and "." in rest:
            number, _, attribute = rest.rpartition(".")
            if attribute == "name":
                output_names[number] = value
            else:
                _set(outputs.setdefault(number, {}), attribute, value)
    named: dict[str, dict] = {}
    for number, each in outputs.items():
        name = output_names.get(number, "")
        if not name or name in named:
            raise ValueError(f"output {number}: give it a name that no other output has")
        named[name] = each
    errors = [name.strip() for name in form.get("errors", [""])[0].split(",") if name.strip()]
    return {"call": form["call"][0], "inputs": inputs, "outputs": named, "errors": errors}


def _set(types: dict, attribute: str, value: str) -> None:
    if not value:
        return
    types[attribute] = [part.strip() for part in value.split(",")] if attribute == "values" else value


def save_binding(root: Path, spec: str, clause: str, binding: dict) -> None:
    """Write `binding` under the clause, unconfirmed, replacing an unconfirmed one. Raises ValueError, writing
    nothing, for a spec that cannot be read, an unknown clause, one that already has a confirmed binding or
    names another clause's, a binding that is not well formed, or one carrying its own `confirmed`."""
    ensure_readable(root, spec)
    path = ledger_path(root, spec)
    read = path.read_text(encoding="utf-8") if path.exists() else ""
    found = load_ledger(path).clause_by_id(clause) if path.exists() else None
    if found is None:
        raise ValueError(f"no clause {clause}")
    if isinstance(found.binding, str):
        raise ValueError(f"{clause} uses the binding of clause {found.binding}; change it there")
    if isinstance(found.binding, Binding) and found.binding.confirmed is not None:
        raise ValueError(f"{clause} has a confirmed binding; edit the ledger file to change it")
    _check_shape(binding)
    _check_module_is_ours(root, binding["call"])

    def write(document: dict) -> None:
        record = next(each for each in document["clauses"] if each["id"] == clause)
        record["binding"] = copy.deepcopy(binding)

    _try_it_on_a_copy(path, read, clause, write)
    edit_ledger(path, write, read)


def _check_shape(binding: object) -> None:
    if not isinstance(binding, dict):
        raise ValueError("the binding must be a mapping")
    unknown = binding.keys() - set(BINDING_KEYS)
    if unknown:
        raise ValueError(f"not a binding field: {', '.join(sorted(map(str, unknown)))}")
    if not isinstance(binding.get("call"), str) or not CALL_PATTERN.fullmatch(binding["call"]):
        raise ValueError("call must be module:function, with the module and function written as names")
    for side in ("inputs", "outputs"):
        types = binding.get(side)
        if not isinstance(types, dict) or not types:
            raise ValueError(f"{side}: name at least one")
        for name, value_type in types.items():
            _check_type(f"{side}.{name}", value_type)


def _check_type(where: str, value_type: object) -> None:
    if not isinstance(value_type, dict) or value_type.get("type") not in TYPE_NAMES:
        raise ValueError(f"{where}: type must be one of {', '.join(TYPE_NAMES)}")
    if "TODO" in value_type.values():
        raise ValueError(f"{where}: replace TODO")
    needs = {"list": "items", "optional": "of", "record": "fields"}.get(value_type["type"])
    if needs and needs not in value_type:
        raise ValueError(f"{where}: a {value_type['type']} needs {needs}; edit the ledger file to give it")


def _check_module_is_ours(root: Path, call: str) -> None:
    """The call's module must be source under a source root in some kit's language, so a forged request cannot
    bind `os:system`. That the function is in it is not required here: a missing one is an error when the
    example runs."""
    module = parse_call(call).module
    for source_root in load_config(root).source_roots:
        base = (root / source_root).resolve()
        for kit in shipped_kits():
            # A file linked in from outside the source root is not the project's.
            if any(file.resolve().is_relative_to(base) for file in files_of_module(kit, base, module)):
                return
    raise ValueError(f"no module {module} under the source roots")


def _try_it_on_a_copy(path: Path, read: str, clause: str, write) -> None:
    """Load what the write would produce, so a binding the loader or the record checks refuse never reaches
    the ledger."""
    with tempfile.TemporaryDirectory() as folder:
        copy_path = Path(folder) / path.name
        copy_path.write_text(read, encoding="utf-8")
        try:
            edit_ledger(copy_path, write)
            problems = [
                error for error in record_errors(load_ledger(copy_path)) if error.startswith(f"{clause}:")
            ]
        except LedgerError as error:
            raise ValueError(str(error)) from error
    if problems:
        raise ValueError("; ".join(problems))
