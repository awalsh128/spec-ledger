"""Q-341, refined by Q-372: only a `[NEEDS CLARIFICATION]` marker in prose flags its clause.

A spec that quotes the marker as code, in an inline code span or a fenced code block, is talking about the
marker, not leaving a question open. The self-check pilot (PR 57, finding 1) found a clause of docs/spec.md
flagged for quoting the marker in a code span.
"""

import pytest

from spec_ledger.spec.reader import read_spec


def flags(text: str) -> list[tuple[str, ...]]:
    """The markers each proposed clause carries, in reading order."""
    return [clause.needs_clarification for clause in read_spec(text).clauses]


def test_read_spec_marker_in_prose_flags_its_clause():
    text = "Data is kept for [NEEDS CLARIFICATION: how long?].\n"

    result = flags(text)

    assert result == [("how long?",)]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("A clause quoting `[NEEDS CLARIFICATION: how long?]` carries it.\n", id="single-backtick"),
        pytest.param("A clause quoting ``[NEEDS CLARIFICATION: how long?]`` carries it.\n", id="double-backtick"),
        pytest.param("- A clause quoting `[NEEDS CLARIFICATION: how long?]` carries it.\n", id="list-item"),
    ],
)
def test_read_spec_marker_in_inline_code_span_does_not_flag_its_clause(text):
    result = flags(text)

    assert result == [()]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(
            "The tool writes this line:\n\n```\n[NEEDS CLARIFICATION: how long?]\n```\n",
            id="after-a-paragraph",
        ),
        pytest.param(
            "- The tool writes this line:\n\n  ```\n  [NEEDS CLARIFICATION: how long?]\n  ```\n",
            id="inside-a-list-item",
        ),
    ],
)
def test_read_spec_marker_in_fenced_code_block_flags_no_clause(text):
    result = flags(text)

    assert result == [()]


def test_read_spec_clause_with_marker_in_prose_and_in_code_carries_only_the_prose_marker():
    text = "Data is kept for [NEEDS CLARIFICATION: how long?], written `[NEEDS CLARIFICATION: quoted]`.\n"

    result = flags(text)

    assert result == [("how long?",)]
