"""Reads a source file's top-level functions with a kit's tree-sitter query, for drafting bindings and
suggesting functions. Nothing here imports or runs the code it reads."""

import importlib
import re
from dataclasses import dataclass
from functools import lru_cache

from tree_sitter import Language, Parser, Query, QueryCursor

from spec_ledger.kits import Kit, KitError

# Quotes of a string literal, and the delimiters of a block comment (javadoc, KDoc), read as a docstring.
QUOTES = re.compile(r"""^[rRbBuU]*("{3}|'{3}|"|')|("{3}|'{3}|"|')$|^/\*\*?|\*/$""")


class DoesNotParse(ValueError):
    """The source has a syntax error, so its functions cannot be read reliably."""


@dataclass(frozen=True)
class Parameter:
    """One input of a function. `annotation` is the written type, or "" when there is none."""

    name: str
    annotation: str


@dataclass(frozen=True)
class Signature:
    """A top-level function: its parameters in source order (an extension function's receiver first), its
    return annotation ("" when none) and its docstring with the quotes removed ("" when none)."""

    name: str
    parameters: tuple[Parameter, ...]
    returns: str
    docstring: str


def functions_in(source: bytes, kit: Kit) -> list[Signature]:
    """The top-level functions of `source`, in source order, that are not async. Raises KitError when the kit
    has no query or grammar, and DoesNotParse when the source does not parse."""
    if kit.signatures is None or kit.grammar is None:
        raise KitError(f"{kit.directory / 'kit.toml'}: no signatures query or grammar; the kit cannot draft")
    query_text = (kit.directory / kit.signatures).read_text(encoding="utf-8")
    parser, query = _compiled(kit.grammar, query_text)
    tree = parser.parse(source)
    if tree.root_node.has_error:
        raise DoesNotParse("does not parse")

    functions, parameters = {}, {}
    for _, captures in QueryCursor(query).matches(tree.root_node):
        if "function.name" in captures:
            key = _span(captures["function"][0])
            if key not in functions:
                functions[key] = captures
            elif "function.docstring" in captures:
                # A pattern that does not take the docstring also matches a function that has one.
                functions[key]["function.docstring"] = captures["function.docstring"]
        elif "parameter" in captures:
            node = captures["parameter"][0]
            parameters.setdefault(_span(node.parent), []).append(captures)
    plain = [captures for captures in _in_source_order(list(functions.values())) if _is_plain(captures)]
    return [_signature(captures, parameters) for captures in plain]


@lru_cache(maxsize=8)
def _compiled(grammar: str, query_text: str) -> tuple[Parser, Query]:
    """The parser and the query for a grammar, built once per grammar and query text."""
    # The grammar is a package named in the kit, so the packaged binary must bundle it (packaging/).
    language = Language(_language(grammar))
    return Parser(language), Query(language, query_text)


def _language(grammar: str):
    """The grammar's language object. The kit names a module, and optionally the attribute that builds the
    language (`tree_sitter_typescript:language_typescript`); without one, the module's `language()`."""
    module_name, _, attribute = grammar.partition(":")
    module = importlib.import_module(module_name)
    return (getattr(module, attribute) if attribute else module.language)()


def _signature(captures: dict, parameters: dict) -> Signature:
    name = captures["function.name"][0].text.decode()
    if "function.scope" in captures:
        # A C++ function in a namespace is called by its qualified name.
        name = f"{captures['function.scope'][0].text.decode()}::{name}"
    parameter_list = captures["function.parameters"][0]
    inputs = []
    if "function.receiver" in captures:
        # A Kotlin extension function compiles to a method whose first parameter is the receiver, under this
        # name. The adapter passes inputs by name, so the draft has to use it.
        inputs.append(Parameter(f"$this${name}", captures["function.receiver"][0].text.decode()))
    listed = parameters.get(_span(parameter_list), [])
    for match in sorted(listed, key=lambda each: each["parameter"][0].start_byte):
        annotation = match["parameter.type"][0].text.decode() if "parameter.type" in match else ""
        inputs.append(Parameter(match["parameter.name"][0].text.decode(), annotation))
    returns = ""
    if "function.returns" in captures:
        returns = captures["function.returns"][0].text.decode()
    docstring = ""
    if "function.docstring" in captures:
        docstring = _unquoted(captures["function.docstring"][0].text.decode())
    return Signature(name, tuple(inputs), returns, docstring)


def _is_plain(captures: dict) -> bool:
    """Async functions are left out: they are not what a binding can call directly."""
    # The grammar puts the `async` keyword first in an async definition.
    definition = captures["function"][0]
    while definition.type in ("decorated_definition", "export_statement"):
        field = "definition" if definition.type == "decorated_definition" else "declaration"
        definition = definition.child_by_field_name(field)
    if any(
        child.type == "storage_class_specifier" and child.text == b"static" for child in definition.children
    ):
        return False  # internal linkage: no other file can call it
    return definition.children[0].type != "async"


def _in_source_order(functions: list[dict]) -> list[dict]:
    return sorted(functions, key=lambda each: each["function"][0].start_byte)


def _span(node) -> tuple[int, int]:
    return (node.start_byte, node.end_byte)


def _unquoted(text: str) -> str:
    """The text of a string literal without its prefix and quotes."""
    return re.sub(QUOTES, "", text.strip())
