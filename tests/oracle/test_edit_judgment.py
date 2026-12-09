"""D-183 (the IDE plan's live warning), proposed for the oracle: what an unsaved edit would do to each clause.

An editor shows "this edit will need re-accepting" while the person types, before the spec is saved. The
judgment must be the one `report` makes after the save, so it reuses the reader's anchor matching on the
edited text instead of a second rule.

New public surface these tests pin:
  edit_changes(clauses, saved, edited) -> tuple[ClauseEdit, ...]   in spec_ledger.spec.reader
      `clauses` are a ledger's clauses; `saved` and `edited` are the spec's Markdown on disk and in the
      editor. One entry for each clause whose anchor state differs between the two, in ledger order.
  ClauseEdit(clause: str, saved: str, edited: str, line: int | None)
      `clause` is the clause id; `saved` and `edited` are anchor states (MATCHED, SOURCE_CHANGED,
      ORPHANED); `line` is the 1-based line in the edited text of the block the clause would stand for,
      None when it would stand for none.
"""

import pytest
from projects import SPEC_TEXT, Project

from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import MATCHED, ORPHANED, SOURCE_CHANGED, ClauseEdit, edit_changes, match_clauses

CLAUSE_LINE = 3  # "Gold members get 10% off." in SPEC_TEXT
EDITED_CLAUSE = "# Pricing\n\nGold members get 15% off.\n"
OTHER_PARAGRAPH_ADDED = "# Pricing\n\nGold members get 10% off.\n\nPrices are in dollars.\n"
PARAGRAPH_BEFORE = "# Pricing\n\nPrices are in dollars.\n\nGold members get 10% off.\n"
CLAUSE_DELETED = "# Pricing\n\nPrices are in dollars.\n\nShipping is free.\n"
OTHER_HEADING = "# Discounts\n\nGold members get 10% off.\n"
WHITESPACE_ONLY = "# Pricing\n\nGold   members get\n10% off.\n"


@pytest.fixture
def clauses(tmp_path):
    project = Project(tmp_path / "project")
    return load_ledger(project.ledger).clauses


def test_edit_changes_unchanged_text_returns_nothing(clauses):
    changes = edit_changes(clauses, SPEC_TEXT, SPEC_TEXT)

    assert changes == ()


@pytest.mark.parametrize(
    "edited",
    [
        pytest.param(OTHER_PARAGRAPH_ADDED, id="paragraph-added-after"),
        pytest.param(WHITESPACE_ONLY, id="whitespace-only"),
    ],
)
def test_edit_changes_edit_that_keeps_the_clause_text_returns_nothing(clauses, edited):
    changes = edit_changes(clauses, SPEC_TEXT, edited)

    assert changes == ()


def test_edit_changes_clause_moved_down_returns_nothing(clauses):
    changes = edit_changes(clauses, SPEC_TEXT, PARAGRAPH_BEFORE)

    assert changes == ()


def test_edit_changes_clause_text_edited_reads_source_changed_at_its_line(clauses):
    changes = edit_changes(clauses, SPEC_TEXT, EDITED_CLAUSE)

    assert changes == (ClauseEdit("c1", MATCHED, SOURCE_CHANGED, CLAUSE_LINE),)


def test_edit_changes_clause_under_another_heading_reads_source_changed(clauses):
    changes = edit_changes(clauses, SPEC_TEXT, OTHER_HEADING)

    assert changes == (ClauseEdit("c1", MATCHED, SOURCE_CHANGED, CLAUSE_LINE),)


def test_edit_changes_clause_deleted_reads_orphaned_with_no_line(clauses):
    changes = edit_changes(clauses, SPEC_TEXT, CLAUSE_DELETED)

    assert changes == (ClauseEdit("c1", MATCHED, ORPHANED, None),)


def test_edit_changes_edit_that_restores_saved_changed_text_reads_matched(clauses):
    changes = edit_changes(clauses, EDITED_CLAUSE, SPEC_TEXT)

    assert changes == (ClauseEdit("c1", SOURCE_CHANGED, MATCHED, CLAUSE_LINE),)


def test_edit_changes_agrees_with_what_the_saved_file_reads_as(tmp_path):
    # The warning while typing must be what `report` says once the edit is saved.
    project = Project(tmp_path / "project")
    clauses = load_ledger(project.ledger).clauses
    (change,) = edit_changes(clauses, SPEC_TEXT, EDITED_CLAUSE)
    project.spec.write_text(EDITED_CLAUSE, encoding="utf-8")

    ((state, block),) = match_clauses(project.root, "pricing.md", clauses)

    assert (change.edited, change.line) == (state, block.line)
