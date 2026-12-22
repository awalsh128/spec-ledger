"""The status table: the headline is the first row that applies."""

from dataclasses import dataclass, fields

UNCHECKED = "unchecked"
# Outside the table (Q-147): the clause's text is gone from the spec, so no row about it can be trusted.
ORPHANED = "orphaned"


@dataclass(frozen=True)
class Facts:
    """Which rows apply to one clause, declared in the table's order."""

    source_changed: bool
    failing: bool
    ambiguous: bool
    property_checked: bool
    example_verified: bool
    human_confirmed: bool


def headline(facts: Facts) -> str:
    """The name of the first row that applies, else UNCHECKED."""
    return next(
        (row.name for row in fields(Facts) if getattr(facts, row.name)),
        UNCHECKED,
    )
