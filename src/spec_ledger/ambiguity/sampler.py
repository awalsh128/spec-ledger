"""The boundary to the model: the prompt that goes out and the sample that comes back."""

import json
from dataclasses import dataclass
from typing import Protocol

from markdown_it import MarkdownIt
from markdown_it.token import Token

from spec_ledger.kits import parse_call
from spec_ledger.spec.ledger import Binding, Ledger
from spec_ledger.spec.values import ValueType

TEMPLATE_VERSION = "1"
# Fixed variants, so that samples spread without a temperature setting.
VARIANTS = (
    ("", False),
    ("State your assumptions as comments before the code.", False),
    ("", True),
    ("State your assumptions as comments before the code.", True),
)
PYTHON_TYPES = {
    "decimal": "decimal.Decimal",
    "enum": "str",
    "date": "datetime.date",
    "datetime": "datetime.datetime",
    "record": "dict",
}


@dataclass(frozen=True)
class Sample:
    """What one model session replied."""

    text: str
    tool_calls: tuple[str, ...] = ()  # tools the session reports offering or using
    model: str = ""


class Sampler(Protocol):
    identity: str  # names the tool, its version and image, so a cached sample is not reused across them

    def sample(self, prompt: str) -> Sample:
        """One new session. Raises CannotStart when no session can be run."""
        ...


def build_prompt(ledger: Ledger, clause_id: str, variant: int) -> str:
    """Signature, types, every clause on the function and the records. Never repository code."""
    clause = next(c for c in ledger.clauses if c.id == clause_id)
    binding = ledger.required_binding_of(clause)
    clauses = ledger.sharing(binding)
    ids = {c.id for c in clauses}
    instruction, reversed_order = VARIANTS[variant % len(VARIANTS)]
    if reversed_order:
        clauses = clauses[::-1]

    module = parse_call(binding.call).module
    function = candidate_name(binding)
    parameters = ", ".join(f"{name}: {_python_type(t)}" for name, t in binding.inputs.items())
    lines = [
        "Write one Python function that follows the rules below, using only the standard library.",
        "Reply with a single fenced code block holding the whole module. Behave as you judge intended.",
        instruction,
        f"\nModule {module}:\n    def {function}({parameters})",
        "\nInput domain:",
        *(f"- {name}: {_domain(t)}" for name, t in binding.inputs.items()),
        "\nReturn a dict with these keys (or the bare value if there is only one):",
        *(f"- {name}: {_domain(t)}" for name, t in binding.outputs.items()),
    ]
    if binding.errors:
        lines.append(
            f"\nDeclared errors (define each as an exception class): {', '.join(binding.errors)}",
        )
    lines.append("\nRules:")
    for each in clauses:
        under = " > ".join(each.anchor.headings)
        lines.append(f"- {f'[{under}] ' if under else ''}{each.text}")
    records = [
        *(f"- given {_written(e.given)} expect {_written(e.expect)}" for e in ledger.accepted_examples(ids)),
        *(f"- always: {i.text}" for i in ledger.invariants if i.clause in ids),
        # A decision made against text since changed would steer candidates to agree with it (Q-172).
        *(
            f"- decided {d.outcome}: {_written(d.fields)}"
            for d in ledger.decisions
            if d.clause in ids and not d.stale
        ),
    ]
    if records:
        lines.extend(["\nExamples and decisions already made:", *records])
    return "\n".join(lines) + "\n"


def candidate_name(binding: Binding) -> str:
    """The plain function a candidate defines: the call's last name, without its class or C++ namespace. For
    a method, a candidate takes the constructor's inputs and the method's together, so it needs no class."""
    return parse_call(binding.call).function.rpartition("::")[2]


def extract_code(text: str) -> str | None:
    """The one fenced block. None when there is none, more than one to choose between, or one the reply was
    cut off in."""
    blocks = [token for token in MarkdownIt().parse(f"{text}\n") if token.type == "fence"]
    return blocks[0].content if len(blocks) == 1 and _is_closed(blocks[0]) else None


def _is_closed(fence: Token) -> bool:
    """Whether the block has its closing line, which Markdown does not need."""
    assert fence.map is not None  # the parser gives every block its lines
    first, end = fence.map
    return end - first == fence.content.count("\n") + 2


def _python_type(value_type: ValueType) -> str:
    if value_type.name == "optional" and value_type.of is not None:
        return f"{_python_type(value_type.of)} | None"
    if value_type.name == "list" and value_type.items is not None:
        return f"list[{_python_type(value_type.items)}]"
    return PYTHON_TYPES.get(value_type.name, value_type.name)


def _domain(value_type: ValueType) -> str:
    parts = [_python_type(value_type)]
    if value_type.places is not None:
        parts.append(f"{value_type.places} places")
    if value_type.min is not None:
        parts.append(f"at least {value_type.min}")
    if value_type.max is not None:
        parts.append(f"at most {value_type.max}")
    if value_type.values:
        parts.append(f"one of {', '.join(value_type.values)}")
    if value_type.fields:
        parts.append(
            ", ".join(f"{name}: {_domain(t)}" for name, t in value_type.fields.items()),
        )
    return ", ".join(parts)


def _written(values: dict) -> str:
    return json.dumps(values, ensure_ascii=False).replace('"', "")
