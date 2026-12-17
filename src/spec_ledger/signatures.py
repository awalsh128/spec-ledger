"""Reads a source file's functions and methods with a kit's tree-sitter query, for drafting bindings and
suggesting functions. Nothing here imports or runs the code it reads."""

import importlib
import re
from dataclasses import dataclass, field
from functools import lru_cache

from tree_sitter import Language, Parser, Query, QueryCursor

from spec_ledger.kits import Kit, KitError

# Quotes of a string literal, and the delimiters of a comment (javadoc, KDoc, //), read as a docstring.
QUOTES = re.compile(r"""^[rRbBuU]*("{3}|'{3}|"|')|("{3}|'{3}|"|')$|^/\*\*?|\*/$|^// ?""")


class DoesNotParse(ValueError):
    """The source has a syntax error, so its functions cannot be read reliably."""


@dataclass(frozen=True)
class Parameter:
    """One input of a function. `annotation` is the written type, or "" when there is none."""

    name: str
    annotation: str


@dataclass(frozen=True)
class Signature:
    """A function, or a method named `Class.method`: its inputs in source order (an extension function's
    receiver first, an instance method's constructor inputs first), its return annotation ("" when none), its
    docstring with the quotes removed ("" when none) and why a binding cannot call it ("" when one can)."""

    name: str
    parameters: tuple[Parameter, ...]
    returns: str
    docstring: str
    refusal: str = ""


@dataclass
class _ParameterList:
    """What one parenthesised list of parameters holds."""

    named: list[dict] = field(default_factory=list)  # the captures of each parameter that can be an input
    rest: list[str] = field(default_factory=list)  # `*args` and `**kwargs` as written
    by_position_until: int = 0  # the byte where the positional-only parameters end, 0 when there are none


@dataclass
class _Class:
    """What a class's source says about building an object of it."""

    name: str
    constructor: tuple[int, int] | None = None  # the span of its own constructor's parameters
    fields: list[Parameter] = field(default_factory=list)  # annotated fields, which a dataclass takes
    is_dataclass: bool = False
    made_elsewhere: bool = False  # a base class or a decorator may supply the constructor


@dataclass(frozen=True)
class _Inputs:
    """What a call needs, and why a binding cannot make it ("" when it can)."""

    parameters: list[Parameter]
    refusal: str = ""


@dataclass
class _Found:
    """What the query matched in one file, keyed by the span of the node each fact is about."""

    functions: dict[tuple[int, int], dict] = field(default_factory=dict)
    parameters: dict[tuple[int, int], _ParameterList] = field(default_factory=dict)
    classes: dict[tuple[int, int], _Class] = field(default_factory=dict)
    top_classes: set[tuple[int, int]] = field(default_factory=set)
    marks: dict[tuple[int, int], set[str]] = field(default_factory=dict)  # a method's `method.*` captures


def functions_in(source: bytes, kit: Kit) -> list[Signature]:
    """The top-level functions of `source` and, where the kit's query finds them, the methods of its top-level
    classes, in source order. Async ones are left out unless the kit runs them. Raises KitError when the kit
    has no query or grammar, and DoesNotParse when the source does not parse."""
    if kit.signatures is None or kit.grammar is None:
        raise KitError(f"{kit.directory / 'kit.toml'}: no signatures query or grammar; the kit cannot draft")
    query_text = (kit.directory / kit.signatures).read_text(encoding="utf-8")
    parser, query = _compiled(kit.grammar, query_text)
    tree = parser.parse(source)
    if tree.root_node.has_error:
        raise DoesNotParse("does not parse")

    found = _Found()
    for _, captures in QueryCursor(query).matches(tree.root_node):
        _note(found, captures)
    return [
        _signature(captures, found)
        for captures in _in_source_order(list(found.functions.values()), "function")
        if _is_callable(captures, kit) and _is_top_level(captures, found)
    ]


def _note(found: _Found, captures: dict) -> None:
    """Add one match to what was found."""
    if "function.name" in captures:
        key = _span(captures["function"][0])
        found.functions[key] = _merged(found.functions.get(key, {}), captures)
    elif "class" in captures:
        _note_class(found, captures)
    elif "class.top" in captures:
        found.top_classes.add(_span(captures["class.top"][0]))
    elif "parameter" in captures:
        _parameter_list(found, captures["parameter"][0]).named.append(captures)
    elif "parameter.rest" in captures:
        rest = captures["parameter.rest"][0]
        _parameter_list(found, rest).rest.append(rest.text.decode())
    elif "parameter.by_position" in captures:
        separator = captures["parameter.by_position"][0]
        _parameter_list(found, separator).by_position_until = separator.start_byte
    else:
        for mark in captures.keys() & {"method.static", "method.class", "method.property"}:
            found.marks.setdefault(_span(captures[mark][0]), set()).add(mark)


def _parameter_list(found: _Found, node) -> _ParameterList:
    """The entry for the parameter list a node is in."""
    parent = node.parent
    if parent.type == "typed_parameter":  # `*args: int` puts the star one level further in
        parent = parent.parent
    return found.parameters.setdefault(_span(parent), _ParameterList())


def _note_class(found: _Found, captures: dict) -> None:
    node = captures["class"][0]
    name = node.child_by_field_name("name").text.decode()
    known = found.classes.setdefault(_span(node), _Class(name))
    if "class.constructor" in captures:
        known.constructor = _span(captures["class.constructor"][0])
    if "field.name" in captures:
        annotation = captures["field.type"][0].text.decode()
        known.fields.append(Parameter(captures["field.name"][0].text.decode(), annotation))
    known.is_dataclass |= "class.dataclass" in captures
    known.made_elsewhere |= "class.made_elsewhere" in captures


def _merged(known: dict, captures: dict) -> dict:
    """One function's captures from two matches: a pattern may read only its docstring or its result. Of two
    docstrings the longer is kept, because a run of comments also matches from its later lines."""
    merged = {**captures, **known}
    docstrings = [each["function.docstring"] for each in (known, captures) if "function.docstring" in each]
    if docstrings:
        merged["function.docstring"] = max(docstrings, key=len)
    return merged


def variables_in(source: bytes, kit: Kit) -> set[str]:
    """The package-level variables the kit's query captures as `@variable`. A binding can list one as an error."""
    parser, query = _compiled(kit.grammar, (kit.directory / kit.signatures).read_text(encoding="utf-8"))
    matches = QueryCursor(query).matches(parser.parse(source).root_node)
    return {node.text.decode() for _, captures in matches for node in captures.get("variable", [])}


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


def _signature(captures: dict, found: _Found) -> Signature:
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
    listed = found.parameters.get(_span(parameter_list), _ParameterList())
    inputs.extend(_parameters(listed))
    refusal = ""
    if "class" in captures:
        owner = found.classes.get(_class_span(captures)) or _Class(captures["class.name"][0].text.decode())
        marks = found.marks.get(_span(captures["function"][0]), set())
        needed = _method_inputs(name, listed, owner, marks, found)
        inputs, refusal = needed.parameters, needed.refusal
        name = f"{owner.name}.{name}"
    returns = ""
    if "function.returns" in captures:
        returns = captures["function.returns"][0].text.decode()
    docstring = ""
    if "function.docstring" in captures:
        docstring = _docstring(captures["function.docstring"])
    return Signature(name, tuple(inputs), returns, docstring, refusal)


def _parameters(listed: _ParameterList) -> list[Parameter]:
    """The parameters that can be inputs, in source order."""
    return [
        Parameter(
            match["parameter.name"][0].text.decode(),
            match["parameter.type"][0].text.decode() if "parameter.type" in match else "",
        )
        for match in _in_source_order(listed.named, "parameter")
    ]


def _method_inputs(
    name: str, listed: _ParameterList, owner: _Class, marks: set[str], found: _Found
) -> _Inputs:
    """What a method needs, its constructor's inputs first.
    `listed` is every parameter written on the method, with `self` or `cls`."""
    if "method.property" in marks:
        return _Inputs([], f"{owner.name}.{name} is a property, not a method")
    own = _parameters(listed)
    if "method.static" in marks:
        return _Inputs(own)
    own = own[1:]
    if "method.class" in marks:
        return _Inputs(own)

    constructor = _constructor_inputs(owner, found)
    refusal = constructor.refusal or _by_position(f"{owner.name}.{name}", listed)
    if refusal:
        return _Inputs(own, refusal)
    shared = {each.name for each in constructor.parameters} & {each.name for each in own}
    if shared:
        both = ", ".join(sorted(shared))
        return _Inputs(own, f"{owner.name}.{name} and the constructor of {owner.name} both take {both}")
    return _Inputs([*constructor.parameters, *own])


def _constructor_inputs(owner: _Class, found: _Found) -> _Inputs:
    """What building the class takes, as far as its source says."""
    if owner.constructor is not None:
        listed = found.parameters.get(owner.constructor, _ParameterList())
        constructor = _parameters(listed)[1:]
        if listed.rest:
            rest = ", ".join(listed.rest)
            return _Inputs([], f"the constructor of {owner.name} takes {rest}: its inputs are not known")
        return _Inputs(constructor, _by_position(f"the constructor of {owner.name}", listed))
    if owner.made_elsewhere:
        return _Inputs([], f"{owner.name} has no constructor of its own to read: write the binding by hand")
    return _Inputs(owner.fields if owner.is_dataclass else [])


def _by_position(label: str, listed: _ParameterList) -> str:
    """Why a method or constructor cannot take its inputs by name, "" when it can. `self` does not count."""
    names = [
        match["parameter.name"][0].text.decode()
        for match in _in_source_order(listed.named, "parameter")
        if match["parameter"][0].start_byte < listed.by_position_until
    ]
    if not names[1:]:
        return ""
    return f"{label} needs {', '.join(names[1:])} by position, and inputs are passed by name"


def _is_top_level(captures: dict, found: _Found) -> bool:
    """Whether a method's class is at the top of the file. A query finds no function that is not."""
    return "class" not in captures or _class_span(captures) in found.top_classes


def _class_span(captures: dict) -> tuple[int, int]:
    return _span(captures["class"][0])


def _is_callable(captures: dict, kit: Kit) -> bool:
    """Whether a binding can call it: async functions only where the kit's adapter awaits them."""
    # The grammar puts the `async` keyword first in an async definition.
    definition = captures["function"][0]
    while definition.type in ("decorated_definition", "export_statement"):
        field = "definition" if definition.type == "decorated_definition" else "declaration"
        definition = definition.child_by_field_name(field)
    if any(
        child.type == "storage_class_specifier" and child.text == b"static" for child in definition.children
    ):
        return False  # internal linkage: no other file can call it
    return kit.async_functions or definition.children[0].type != "async"


def _in_source_order(matches: list[dict], capture: str) -> list[dict]:
    """The matches by where the node of that capture starts."""
    return sorted(matches, key=lambda each: each[capture][0].start_byte)


def _span(node) -> tuple[int, int]:
    return (node.start_byte, node.end_byte)


def _docstring(nodes: list) -> str:
    """The docstring's text. A run of `//` comments on neighbouring lines is one docstring, as Go writes it, and
    comments further above the function are not part of it."""
    run = [nodes[-1]]
    for node in reversed(nodes[:-1]):
        if node.end_point.row + 1 != run[0].start_point.row:
            break
        run.insert(0, node)
    return "\n".join(_unquoted(node.text.decode()) for node in run)


def _unquoted(text: str) -> str:
    """The text of a string literal without its prefix and quotes."""
    return re.sub(QUOTES, "", text.strip())
