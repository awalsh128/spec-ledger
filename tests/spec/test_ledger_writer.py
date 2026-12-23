"""Editing a ledger without losing what is in it."""

import pytest

from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.spec.ledger import LedgerError
from spec_ledger.spec.ledger_writer import edit_ledger


def test_edit_ledger_file_changed_during_the_write_is_refused(project):
    path = project / "shipping.ledger.yaml"
    calls = []

    def change(document):
        if not calls:
            path.write_text("version: 1\n", encoding="utf-8")
        calls.append(document)

    with pytest.raises(LedgerError, match="changed"):
        edit_ledger(path, change)

    assert path.read_text() == "version: 1\n"


def test_edit_ledger_change_made_since_the_caller_read_is_refused(project):
    path = project / "shipping.ledger.yaml"

    with pytest.raises(LedgerError, match="changed"):
        edit_ledger(path, lambda document: None, read="version: 1\n")


def test_edit_ledger_keeps_windows_line_endings(project):
    path = project / "shipping.ledger.yaml"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))

    answer_question(project, "shipping.md", "c1", 0, Answer("either"))

    written = path.read_bytes()
    assert written.count(b"\r\n") == written.count(b"\n")
