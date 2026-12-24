from pathlib import Path

import pytest

from spec_ledger.spec.reader import anchor_matches, ensure_readable, read_spec, spec_unreadable

SPECS_DIR = Path(__file__).parent.parent / "fixtures" / "specs"
FIXTURE_SPECS = sorted(SPECS_DIR.glob("*/spec.md"))


def test_read_spec_list_items_and_paragraphs_become_clauses_under_their_headings():
    text = "# Pricing\n\nAll prices are in dollars.\n\n## Gold\n\n- Gold gets 10% off.\n- Coupons stack.\n"

    reading = read_spec(text)

    assert [(clause.headings, clause.text, clause.line) for clause in reading.clauses] == [
        (("Pricing",), "All prices are in dollars.", 3),
        (("Pricing", "Gold"), "Gold gets 10% off.", 7),
        (("Pricing", "Gold"), "Coupons stack.", 8),
    ]


def test_read_spec_heading_at_a_higher_level_replaces_the_deeper_path():
    text = "# A\n\n## B\n\n### C\n\n## D\n\nRule.\n"

    reading = read_spec(text)

    assert reading.clauses[0].headings == ("A", "D")


def test_read_spec_nested_list_item_is_its_own_clause():
    text = "- Parent rule:\n  - Child rule.\n"

    reading = read_spec(text)

    assert [clause.text for clause in reading.clauses] == ["Parent rule:", "Child rule."]


def test_read_spec_item_with_two_paragraphs_is_one_clause():
    text = "- First part.\n\n  Second part.\n"

    reading = read_spec(text)

    assert [clause.text for clause in reading.clauses] == ["First part.\n\nSecond part."]


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        pytest.param("```\nx = 1\n```\n", "code block", id="fenced-code"),
        pytest.param("    x = 1\n", "code block", id="indented-code"),
        pytest.param("| a | b |\n|---|---|\n| 1 | 2 |\n", "table", id="table"),
        pytest.param("> quoted rule\n>\n> - quoted item\n", "block quote", id="block-quote"),
        pytest.param("---\ntitle: x\n---\n", "front matter", id="front-matter"),
        pytest.param("<div>\nhi\n</div>\n", "HTML block", id="html"),
    ],
)
def test_read_spec_non_prose_block_is_skipped_and_listed(text, kind):
    reading = read_spec(text)

    assert reading.clauses == ()
    assert [(block.kind, block.line) for block in reading.skipped] == [(kind, 1)]


def test_read_spec_lines_after_front_matter_keep_their_file_line_numbers():
    reading = read_spec("---\ntitle: x\n---\n\nRule.\n")

    assert reading.clauses[0].line == 5


def test_read_spec_rewrapped_text_keeps_its_hash_and_changed_text_does_not():
    original = read_spec("Gold members get 10% off.\n").clauses[0]

    rewrapped = read_spec("Gold members\nget   10% off.\n").clauses[0]
    changed = read_spec("Gold members get 20% off.\n").clauses[0]

    assert rewrapped.hash == original.hash
    assert changed.hash != original.hash


@pytest.mark.parametrize("spec", FIXTURE_SPECS, ids=lambda path: path.parent.name)
def test_read_spec_public_spec_gives_the_same_clauses_twice(spec):
    text = spec.read_text(encoding="utf-8")

    first = read_spec(text)
    second = read_spec(text)

    assert first == second
    assert first.clauses
    assert all(clause.text.strip() for clause in first.clauses)


def test_read_spec_parking_spec_splits_numbered_criteria():
    text = (SPECS_DIR / "jlhpacheco-kiroween-skeleton-crew" / "spec.md").read_text(encoding="utf-8")

    reading = read_spec(text)

    fees = [clause for clause in reading.clauses if clause.text.startswith("Demo fees SHALL be")]
    assert len(fees) == 1
    assert fees[0].headings[-1] == "Requirement 4 — Money moves once, or not at all"


def test_read_spec_sanctioned_spec_lists_its_tables_and_code_blocks_as_skipped():
    text = (SPECS_DIR / "devanshjoshi2804-sanctioned" / "spec.md").read_text(encoding="utf-8")

    reading = read_spec(text)

    kinds = {block.kind for block in reading.skipped}
    assert {"table", "code block", "block quote"} <= kinds


@pytest.mark.parametrize(
    ("text", "clauses"),
    [
        pytest.param("---\n\n- Refunds never exceed the total.\n\n---\n", 1, id="rules-between-dividers"),
        pytest.param("---\ntitle: x\n...\nRule.\n", 1, id="dots-close-front-matter"),
        pytest.param("﻿# Pricing\n\nRule.\n", 1, id="byte-order-mark"),
        pytest.param("Orders ship free. - Except to Alaska.\n", 1, id="unicode-line-separator"),
    ],
)
def test_read_spec_unusual_markers_do_not_hide_or_split_rules(text, clauses):
    reading = read_spec(text)

    assert len(reading.clauses) == clauses
    assert "title" not in reading.clauses[0].text


@pytest.mark.parametrize(
    ("text", "skipped"),
    [
        pytest.param("# Fees SHALL never be negative\n", [("heading", 1)], id="heading"),
        pytest.param("Late fees are $10.\n---\n", [("heading", 1)], id="setext-heading"),
        pytest.param("[Rule]: never\n", [("unread line", 1)], id="link-definition"),
    ],
)
def test_read_spec_text_that_is_not_a_clause_is_listed(text, skipped):
    reading = read_spec(text)

    assert [(block.kind, block.line) for block in reading.skipped] == skipped


@pytest.mark.parametrize("spec", FIXTURE_SPECS, ids=lambda path: path.parent.name)
def test_read_spec_public_spec_has_no_unread_lines(spec):
    reading = read_spec(spec.read_text(encoding="utf-8"))

    assert [block.line for block in reading.skipped if block.kind == "unread line"] == []


def test_read_spec_nested_item_carries_its_parent_items_outermost_first():
    reading = read_spec("- Fail when:\n  - the plate is blank, such as:\n    - spaces only.\n")

    assert [clause.context for clause in reading.clauses] == [
        (),
        ("Fail when:",),
        ("Fail when:", "the plate is blank, such as:"),
    ]


@pytest.mark.parametrize(
    ("lead_in", "context"),
    [
        pytest.param("Refunds are refused when:", ("Refunds are refused when:",), id="ends-with-colon"),
        pytest.param("**Refused when:**", ("**Refused when:**",), id="emphasised-colon"),
        pytest.param("Refunds have rules.", (), id="no-colon"),
    ],
)
def test_read_spec_lead_in_paragraph_with_a_colon_is_context_for_its_list(lead_in, context):
    reading = read_spec(f"{lead_in}\n\n- the order is old.\n- it was used.\n\nLater rule.\n")

    assert [clause.context for clause in reading.clauses] == [(), context, context, ()]


@pytest.mark.parametrize(
    "between",
    [
        pytest.param("- old\n* used\n", id="marker-change"),
        pytest.param("<!-- note -->\n\n- used\n", id="comment"),
    ],
)
def test_read_spec_lead_in_reaches_a_list_split_by_markers_or_comments(between):
    reading = read_spec(f"Refused when:\n\n{between}")

    assert reading.clauses[-1].context == ("Refused when:",)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param("Refused when any is true:", "Refused when all are true:", id="lead-in-changed"),
        pytest.param("- Refused when:", "- Allowed when:", id="parent-changed"),
    ],
)
def test_read_spec_changed_rule_above_a_sub_item_changes_its_hash(before, after):
    original = read_spec(f"{before}\n\n  - the order is old.\n").clauses[-1]

    edited = read_spec(f"{after}\n\n  - the order is old.\n").clauses[-1]

    assert edited.text == original.text
    assert edited.hash != original.hash


def test_read_spec_rewrapped_rule_above_a_sub_item_keeps_its_hash():
    original = read_spec("Refused when:\n\n- the order is old.\n").clauses[-1]

    rewrapped = read_spec("Refused\nwhen:\n\n- the order is old.\n").clauses[-1]

    assert rewrapped.hash == original.hash


def test_read_spec_kiro_criterion_conditions_carry_the_rule_they_belong_to():
    text = (SPECS_DIR / "jlhpacheco-kiroween-skeleton-crew" / "spec.md").read_text(encoding="utf-8")

    reading = read_spec(text)

    blank = next(clause for clause in reading.clauses if clause.text.startswith("driver name is blank"))
    assert blank.context[-1].startswith("THE SYSTEM SHALL fail an application")


# Written for this test in the layout we recall Spec Kit using; the layout is unchecked and the text is ours.
SPEC_KIT_STYLE = """\
# Feature Specification: Refunds

## Requirements

### Functional Requirements

- **FR-001**: System MUST refuse a refund when:
  - the order is older than 30 days
  - the item was used
- **FR-002**: System MUST record every refund.

**Acceptance Scenarios**:

1. **Given** a new order, **When** a refund is asked, **Then** it is paid.
"""


def test_read_spec_spec_kit_style_requirements_keep_their_context():
    reading = read_spec(SPEC_KIT_STYLE)

    contexts = {clause.text[:20]: clause.context for clause in reading.clauses}
    assert contexts["the item was used"] == ("**FR-001**: System MUST refuse a refund when:",)
    assert contexts["**FR-002**: System M"] == ()
    assert contexts["**Given** a new orde"] == ("**Acceptance Scenarios**:",)


@pytest.mark.parametrize(
    "template",
    [
        pytest.param("Refused when {} is true:\n\n```\nexample\n```\n\n- old.\n", id="code-between"),
        pytest.param("Refused when {} is `true:`\n\n- old.\n", id="colon-in-code"),
        pytest.param("Refused when {} is true: <!-- v2 -->\n\n- old.\n", id="trailing-comment"),
    ],
)
def test_read_spec_decorated_lead_in_is_still_part_of_the_hash(template):
    original = read_spec(template.format("any")).clauses[-1]

    edited = read_spec(template.format("all")).clauses[-1]

    assert edited.hash != original.hash


@pytest.mark.parametrize(
    ("now", "states"),
    [
        pytest.param("# A\n\nOne.\n\nTwo.\n", ["matched", "matched"], id="unchanged"),
        pytest.param("# B\n\nOne.\n\nTwo.\n", ["source_changed", "source_changed"], id="heading-renamed"),
        pytest.param("# A\n\nOne, edited.\n\nTwo.\n", ["source_changed", "matched"], id="one-edited"),
        pytest.param("# A\n\nUno.\n\nDos.\n", ["orphaned", "orphaned"], id="both-replaced"),
        pytest.param("# A\n\nTwo.\n", ["orphaned", "matched"], id="one-removed"),
    ],
)
def test_anchor_matches_say_what_happened_to_each_clause(now, states):
    anchors = [(c.headings, c.hash) for c in read_spec("# A\n\nOne.\n\nTwo.\n").clauses]

    assert [state for state, _ in anchor_matches(anchors, read_spec(now))] == states


def test_spec_unreadable_a_readable_or_missing_spec_is_not_unreadable(tmp_path):
    (tmp_path / "a.md").write_text("Rule.\n", encoding="utf-8")

    assert spec_unreadable(tmp_path, "a.md") is None
    assert spec_unreadable(tmp_path, "gone.md") is None


def test_spec_unreadable_a_spec_that_is_not_utf_8_names_its_path_and_the_problem(tmp_path):
    (tmp_path / "a.md").write_bytes(b"\xff\xfe")

    message = spec_unreadable(tmp_path, "a.md")

    assert message is not None
    assert message.startswith(str(tmp_path / "a.md"))
    assert "cannot be read" in message


def test_ensure_readable_raises_value_error_with_the_same_message(tmp_path):
    (tmp_path / "a.md").write_bytes(b"\xff\xfe")

    with pytest.raises(ValueError, match="cannot be read"):
        ensure_readable(tmp_path, "a.md")


def test_spec_unreadable_a_broken_link_is_not_gone(tmp_path):
    (tmp_path / "a.md").symlink_to(tmp_path / "elsewhere.md")

    assert "cannot be read" in str(spec_unreadable(tmp_path, "a.md"))


def test_spec_unreadable_a_missing_folder_is_not_gone(tmp_path):
    assert "cannot be read" in str(spec_unreadable(tmp_path, "docs/a.md"))


def test_ensure_readable_a_gone_spec_is_refused_unless_missing_is_allowed(tmp_path):
    with pytest.raises(ValueError, match="cannot be read"):
        ensure_readable(tmp_path, "gone.md")

    ensure_readable(tmp_path, "gone.md", allow_missing=True)
