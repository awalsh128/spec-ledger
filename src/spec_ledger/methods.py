"""What calling a method takes: the inputs of the method and of the constructor that builds its object, read
from a class's source, and why a binding cannot make the call when it cannot. The rules are Python's (`self`
and `cls`, dataclass fields, static and class methods, properties, positional-only parameters); signatures.py
reads the source and hands the parts over."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from spec_ledger.signatures import Parameter


@dataclass(frozen=True)
class WrittenParameters:
    """One parenthesised list of parameters as written, `self` or `cls` included."""

    parameters: list[Parameter]  # the ones that can be inputs, in source order
    rest: list[str]  # `*args` and `**kwargs` as written
    by_position: list[str]  # the names of the positional-only parameters, in source order


@dataclass
class Class:
    """What a class's source says about building an object of it."""

    name: str
    constructor: tuple[int, int] | None = None  # the span of its own constructor's parameters
    fields: list[Parameter] = field(default_factory=list)  # annotated fields, which a dataclass takes
    is_dataclass: bool = False
    made_elsewhere: bool = False  # a base class or a decorator may supply the constructor


@dataclass(frozen=True)
class Inputs:
    """What a call needs, and why a binding cannot make it ("" when it can)."""

    parameters: list[Parameter]
    refusal: str = ""


def method_inputs(
    name: str,
    written: WrittenParameters,
    owner: Class,
    constructor: WrittenParameters | None,
    marks: set[str],
) -> Inputs:
    """What the method `name` of `owner` needs, its constructor's inputs first. `constructor` is the parameter
    list of the class's own constructor, None when it has none. `marks` are the method's `method.*`
    captures."""
    if "method.property" in marks:
        return Inputs([], f"{owner.name}.{name} is a property, not a method")
    own = written.parameters
    if "method.static" in marks:
        return Inputs(own)
    own = own[1:]
    if "method.class" in marks:
        return Inputs(own)

    building = _constructor_inputs(owner, constructor)
    refusal = building.refusal or _by_position(f"{owner.name}.{name}", written)
    if refusal:
        return Inputs(own, refusal)
    shared = {each.name for each in building.parameters} & {each.name for each in own}
    if shared:
        both = ", ".join(sorted(shared))
        return Inputs(own, f"{owner.name}.{name} and the constructor of {owner.name} both take {both}")
    return Inputs([*building.parameters, *own])


def _constructor_inputs(owner: Class, constructor: WrittenParameters | None) -> Inputs:
    """What building the class takes, as far as its source says."""
    if constructor is not None:
        if constructor.rest:
            rest = ", ".join(constructor.rest)
            return Inputs([], f"the constructor of {owner.name} takes {rest}: its inputs are not known")
        refusal = _by_position(f"the constructor of {owner.name}", constructor)
        return Inputs(constructor.parameters[1:], refusal)
    if owner.made_elsewhere:
        return Inputs([], f"{owner.name} has no constructor of its own to read: write the binding by hand")
    return Inputs(owner.fields if owner.is_dataclass else [])


def _by_position(label: str, written: WrittenParameters) -> str:
    """Why a method or constructor cannot take its inputs by name, "" when it can. `self` does not
    count."""
    names = written.by_position[1:]
    if not names:
        return ""
    return f"{label} needs {', '.join(names)} by position, and inputs are passed by name"
