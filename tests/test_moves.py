import pytest

from spec_ledger.spec.ledger import LedgerError, load_ledger
from spec_ledger.spec.moves import find_stray_records, moved_spec_hint, stray_record_errors
from spec_ledger.spec.reader import read_spec

SPEC_TEXT = "# Pricing\n\nGold members get 10% off.\n"
OTHER_TEXT = "# Shipping\n\nOrders ship in two days.\n"
FAILURES = """\
version: 1
failures:
  - clause: c1
    kind: examples
    result: fail
    failed: [e1]
    deleted: []
    flaky: []
    detail: ''
    binding_hash: b
    code_hash: c
    check_hash: k
    env_hash: v
    oracle_version: '1'
    recorded_at: '2026-12-01T00:00:00+00:00'
"""


def ledger_for(text):
    anchor = read_spec(text).clauses[0].hash
    return (
        "version: 1\nclauses:\n  - id: c1\n    text: t\n"
        f"    anchor: {{ file: x.md, headings: [H], hash: {anchor} }}\n"
    )


def write(root, files):
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def test_stray_record_errors_ledger_in_a_nested_project_is_not_stray(tmp_path):
    write(
        tmp_path,
        {"demo/spec-ledger.yaml": "", "demo/a.ledger.yaml": ledger_for(SPEC_TEXT), "a.md": SPEC_TEXT},
    )

    errors = stray_record_errors(tmp_path, ("a.md",))

    assert errors == []


def test_stray_record_errors_spec_that_already_has_a_ledger_is_not_named(tmp_path):
    write(
        tmp_path,
        {"old.ledger.yaml": ledger_for(SPEC_TEXT), "new.md": SPEC_TEXT, "new.ledger.yaml": "version: 1\n"},
    )

    errors = stray_record_errors(tmp_path, ("new.md",))

    assert errors == [
        "old.ledger.yaml: belongs to no spec in the configuration: "
        "move it beside its spec, or delete it with "
        "the spec's other records if the spec is gone"
    ]


def test_stray_record_errors_failures_target_exists_says_to_merge(tmp_path):
    files = {"old.ledger.yaml": ledger_for(SPEC_TEXT), "old.failures.yaml": FAILURES, "new.md": SPEC_TEXT}
    write(tmp_path, {**files, "new.failures.yaml": FAILURES})

    errors = stray_record_errors(tmp_path, ("new.md",))

    assert errors == [
        "new.md: its ledger is still old.ledger.yaml: git mv old.ledger.yaml new.ledger.yaml",
        "new.md: its failures file is still old.failures.yaml, and new.failures.yaml exists: "
        "merge them by hand",
    ]


def test_find_stray_records_two_specs_match_equally_names_neither(tmp_path):
    write(tmp_path, {"old.ledger.yaml": ledger_for(SPEC_TEXT), "a.md": SPEC_TEXT, "b.md": SPEC_TEXT})

    strays = find_stray_records(tmp_path, ("a.md", "b.md"))

    assert [(each.path.name, each.spec) for each in strays] == [("old.ledger.yaml", None)]


def test_find_stray_records_spec_with_other_text_is_not_matched(tmp_path):
    write(tmp_path, {"old.ledger.yaml": ledger_for(SPEC_TEXT), "a.md": OTHER_TEXT})

    strays = find_stray_records(tmp_path, ("a.md",))

    assert [each.spec for each in strays] == [None]


def test_find_stray_records_failures_file_follows_a_ledger_that_moved(tmp_path):
    write(
        tmp_path, {"a.md": SPEC_TEXT, "a.ledger.yaml": ledger_for(SPEC_TEXT), "old.failures.yaml": FAILURES}
    )

    strays = find_stray_records(tmp_path, ("a.md",))

    assert [(each.path.name, each.spec) for each in strays] == [("old.failures.yaml", "a.md")]


@pytest.mark.parametrize("folder", ["", "a/"], ids=["project_folder", "folder_named_like_a_spec"])
def test_find_stray_records_files_named_only_by_their_suffix_follow_the_spec_they_match(tmp_path, folder):
    records = {f"{folder}.ledger.yaml": ledger_for(OTHER_TEXT), f"{folder}.failures.yaml": FAILURES}
    write(tmp_path, {**records, "a.md": SPEC_TEXT, "moved.md": OTHER_TEXT})

    strays = find_stray_records(tmp_path, ("a.md", "moved.md"))

    found = [(each.path.relative_to(tmp_path).as_posix(), each.spec) for each in strays]
    assert found == [(name, "moved.md") for name in records]


def test_find_stray_records_unreadable_ledger_is_stray_without_a_spec(tmp_path):
    write(tmp_path, {"old.ledger.yaml": "clauses: [", "a.md": SPEC_TEXT})

    strays = find_stray_records(tmp_path, ("a.md",))

    assert [each.spec for each in strays] == [None]


def test_moved_spec_hint_gone_spec_without_a_ledger_gives_no_hint(tmp_path):
    write(tmp_path, {"new.md": SPEC_TEXT})

    hint = moved_spec_hint(tmp_path, "old.md")

    assert hint == ""


def test_moved_spec_hint_renamed_spec_names_the_entry_and_both_moves(tmp_path):
    write(
        tmp_path,
        {"old.ledger.yaml": ledger_for(SPEC_TEXT), "old.failures.yaml": FAILURES, "docs/new.md": SPEC_TEXT},
    )

    hint = moved_spec_hint(tmp_path, "old.md")

    assert hint == (
        "its ledger matches docs/new.md: change the entry to docs/new.md and run "
        "git mv old.ledger.yaml docs/new.ledger.yaml and git mv old.failures.yaml docs/new.failures.yaml"
    )


@pytest.mark.parametrize(
    "marker",
    [
        pytest.param("<<<<<<< HEAD", id="ours"),
        pytest.param("=======", id="separator"),
        pytest.param("||||||| base", id="base-of-diff3"),
        pytest.param(">>>>>>> branch", id="theirs"),
    ],
)
def test_load_ledger_each_conflict_marker_is_refused(tmp_path, marker):
    path = tmp_path / "a.ledger.yaml"
    path.write_text(f"version: 1\n{marker}\n", encoding="utf-8")

    with pytest.raises(LedgerError, match="line 2: merge conflict marker"):
        load_ledger(path)


def test_load_ledger_equals_signs_inside_a_value_are_not_a_marker(tmp_path):
    path = tmp_path / "a.ledger.yaml"
    path.write_text("version: 1\nclauses:\n  - id: c1\n    text: |\n      =======\n", encoding="utf-8")

    with pytest.raises(LedgerError) as raised:
        load_ledger(path)

    assert "merge conflict marker" not in str(raised.value)
