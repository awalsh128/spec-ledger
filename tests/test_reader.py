from pathlib import Path

import pytest

from spec_ledger.reader import read_spec

SPECS_DIR = Path(__file__).parent / "fixtures" / "specs"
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
