"""The invariant language: a small subset of Python expression syntax, evaluated by walking its tree.

The text is parsed with `ast` and never given to `eval`. Every number is exact: literals and whole-number
fields are decimals, and mixing a float with a decimal in arithmetic is an error.
"""

import ast
import datetime
import math
import operator
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, DecimalException, Overflow, localcontext

from spec_ledger.spec.ledger import Binding

PRECISION = 1000
OUTPUT_PREFIX = "out_"
ARITHMETIC = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
COMPARISONS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
FUNCTIONS: dict[str, Callable] = {"abs": abs, "min": min, "max": max, "len": len}


class InvariantError(Exception):
    """The text is not in the language, or cannot be evaluated on a case."""


@dataclass(frozen=True)
class ParsedInvariant:
    """An invariant checked against one binding, ready to evaluate."""

    tree: ast.expr
    source: str
    names: dict[str, tuple[str, str]]  # name in the text to ("input" | "output", field)

    def evaluate(self, inputs: dict[str, object], outputs: dict[str, object]) -> bool:
        """Whether it holds for one case, which must hold every field the text names.
        Raises InvariantError when that cannot be decided.
        """
        values = {"input": inputs, "output": outputs}
        scope = {name: _exact(values[side][field]) for name, (side, field) in self.names.items()}
        try:
            with localcontext() as context:
                context.prec = PRECISION
                context.traps[Overflow] = True
                result = _value(self.tree, self.source, scope)
        except (
            ArithmeticError,
            DecimalException,
            TypeError,
            ValueError,
            RecursionError,
            MemoryError,
        ) as error:
            raise InvariantError(
                f"cannot be evaluated: {type(error).__name__}: {error}",
            ) from error
        if not isinstance(result, bool):
            raise InvariantError("the result is not true or false")
        return result


def parse_invariant(text: str, binding: Binding) -> ParsedInvariant:
    """Raises InvariantError for text outside the language, naming a field the binding does not have, or
    not true or false.
    """
    names = {name: ("input", name) for name in binding.inputs}
    for name in binding.outputs:
        written = f"{OUTPUT_PREFIX}{name}" if name in binding.inputs else name
        names[written] = ("output", name)
    booleans = {name for name, (side, field) in names.items() if _declared(binding, side, field) == "bool"}

    try:
        tree = ast.parse(text, mode="eval").body
        _require_allowed(tree, names)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        raise InvariantError(f"cannot be read: {error}") from error
    if not _is_boolean(tree, booleans):
        raise InvariantError("an invariant must be true or false")
    return ParsedInvariant(tree, text, names)


def _declared(binding: Binding, side: str, field: str) -> str:
    return (binding.inputs if side == "input" else binding.outputs)[field].name


def _require_allowed(node: ast.AST, names: dict) -> None:
    """Raise for any node outside the language. Operators are checked with the node that holds them."""
    match node:
        case ast.Constant(value=bool() | int() | float() | str()):
            return
        case ast.Name(id=name):
            if name not in names:
                raise InvariantError(f"unknown name {name}")
            return
        case ast.BoolOp(values=parts):
            children = parts
        case ast.UnaryOp(op=ast.Not() | ast.USub() | ast.UAdd(), operand=operand):
            children = [operand]
        case ast.BinOp(left=left, op=op, right=right) if type(op) in ARITHMETIC:
            children = [left, right]
        case ast.Compare(left=left, ops=ops, comparators=rest) if all(type(op) in COMPARISONS for op in ops):
            children = [left, *rest]
        case ast.Call(func=ast.Name(id=function), args=args, keywords=[]) if function in FUNCTIONS:
            children = args
        case _:
            raise InvariantError(f"not allowed in an invariant: {type(node).__name__}")
    for child in children:
        _require_allowed(child, names)


def _is_boolean(node: ast.expr, booleans: set[str]) -> bool:
    match node:
        case ast.Compare() | ast.Constant(value=bool()):
            return True
        case ast.UnaryOp(op=ast.Not()):
            return True
        case ast.BoolOp(values=parts):
            return all(_is_boolean(part, booleans) for part in parts)
        case ast.Name(id=name):
            return name in booleans
        case _:
            return False


def _value(node: ast.expr, source: str, scope: dict) -> object:
    match node:
        case ast.Constant(value=bool() | str() as value):
            return value
        case ast.Constant(value=float()):
            # From the text, so 0.1 means one tenth and not the nearest float.
            segment = ast.get_source_segment(source, node)
            assert segment is not None  # parsed from this source, so the node has a position
            return Decimal(segment.replace("_", ""))
        case ast.Constant(value=int() as value):  # parsing admits no other constant
            return Decimal(value)
        case ast.Name(id=name):
            return scope[name]
        case ast.BoolOp(op=op, values=parts):
            # A loop, not any/all over a generator, which would take another stack frame at each level.
            stop_at = isinstance(op, ast.Or)
            for part in parts:
                if _truth(_value(part, source, scope)) == stop_at:
                    return stop_at
            return not stop_at
        case ast.UnaryOp(op=ast.Not(), operand=operand):
            return not _truth(_value(operand, source, scope))
        case ast.UnaryOp(op=op, operand=operand):
            number = _number(_value(operand, source, scope))
            return -number if isinstance(op, ast.USub) else +number
        case ast.BinOp(left=left, op=op, right=right):
            first = _number(_value(left, source, scope))
            second = _number(_value(right, source, scope))
            return _finite(ARITHMETIC[type(op)](first, second))
        case ast.Compare(left=left, ops=ops, comparators=rest):
            return _compare([left, *rest], ops, source, scope)
        case ast.Call(func=ast.Name(id=function), args=args):
            values = [_present(_value(arg, source, scope)) for arg in args]
            # min and max compare their arguments, so the rule for a written number applies here too.
            floating = next(
                (value for value in values if isinstance(value, float)),
                None,
            )
            values = [_beside(value, floating, arg) for value, arg in zip(values, args, strict=True)]
            result = FUNCTIONS[function](*values)
            return _exact(result)


def _compare(
    sides: list[ast.expr],
    ops: list[ast.cmpop],
    source: str,
    scope: dict,
) -> bool:
    """A chain such as `0 <= x <= 1`, stopping at the first part that does not hold."""
    first = _present(_value(sides[0], source, scope))
    for position, op in enumerate(ops):
        second = _present(_value(sides[position + 1], source, scope))
        left = _beside(first, second, sides[position])
        right = _beside(second, first, sides[position + 1])
        # Python calls unlike things unequal, which would let `!=` pass whatever was returned.
        if _kind(left) != _kind(right):
            raise InvariantError("the two sides of a comparison are of different kinds")
        if not COMPARISONS[type(op)](left, right):
            return False
        first = second
    return True


def _beside(value: object, other: object, node: ast.expr) -> object:
    """A number written in the invariant is read as a float when compared with a float (Q-157)."""
    written = not any(isinstance(part, ast.Name) and part.id not in FUNCTIONS for part in ast.walk(node))
    if not (written and isinstance(value, Decimal) and isinstance(other, float)):
        return value
    converted = float(value)
    if not math.isfinite(converted) or (converted == 0) != (value == 0):
        raise InvariantError(f"{value} is outside what a float can hold")
    return converted


def _exact(value: object) -> object:
    """Whole numbers become decimals, so their arithmetic is exact and bounded."""
    return Decimal(value) if type(value) is int else value


def _truth(value: object) -> bool:
    if not isinstance(value, bool):
        raise InvariantError("and, or and not take true or false")
    return value


def _present(value: object) -> object:
    if value is None:
        raise InvariantError("an absent value cannot be used")
    if isinstance(value, datetime.datetime) and value.tzinfo is None:
        raise InvariantError("a date-time without an offset cannot be used")
    return _exact(value)


def _kind(value: object) -> type:
    return Decimal if isinstance(value, float) else type(value)


def _number(value: object) -> Decimal | float:
    if type(value) is Decimal or type(value) is float:
        return value
    raise InvariantError("arithmetic takes numbers")


def _finite(value: Decimal | float) -> Decimal | float:
    finite = value.is_finite() if isinstance(value, Decimal) else math.isfinite(value)
    if not finite:
        raise InvariantError("an intermediate value is not finite")
    return value
