import pytest

from spec_ledger.cli import QUESTIONS_SHOWN, main, print_search
from spec_ledger.ledger import load_ledger
from spec_ledger.reader import read_spec
from spec_ledger.search import COMPLETED, Disagreement, Reading, SearchResult


def test_main_read_prints_clauses_and_skipped_blocks(tmp_path, capsys):
    spec = tmp_path / "pricing.md"
    spec.write_text("# Pricing\n\n- Coupons stack.\n\n```\ncode\n```\n", encoding="utf-8")

    exit_code = main(["read", str(spec)])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "line 3  Pricing\n    Coupons stack." in output
    assert "skipped line 5: code block" in output


def test_main_read_missing_file_reports_it_and_fails(tmp_path, capsys):
    exit_code = main(["read", str(tmp_path / "absent.md")])

    assert exit_code == 1
    assert "absent.md" in capsys.readouterr().err


def test_main_read_does_not_change_the_spec(tmp_path):
    spec = tmp_path / "pricing.md"
    spec.write_bytes(b"- Coupons stack.\r\n")

    main(["read", str(spec)])

    assert spec.read_bytes() == b"- Coupons stack.\r\n"


def test_main_read_prints_an_anchor_that_loads_in_a_ledger(tmp_path, capsys):
    spec = tmp_path / "pricing.md"
    spec.write_text("# Pricing: [gold]\n\n- Coupons stack.\n", encoding="utf-8")
    main(["read", str(spec)])
    output = capsys.readouterr().out
    anchor = next(line.strip() for line in output.splitlines() if line.strip().startswith("anchor:"))
    ledger_path = tmp_path / "pricing.ledger.yaml"
    ledger_path.write_text(f"version: 1\nclauses:\n  - id: c1\n    text: t\n    {anchor}\n", encoding="utf-8")

    loaded = load_ledger(ledger_path).clauses[0].anchor

    assert loaded.file == "pricing.md"
    assert loaded.headings == ("Pricing: [gold]",)
    assert loaded.hash == read_spec(spec.read_text(encoding="utf-8")).clauses[0].hash


def test_main_read_shows_the_rule_a_sub_item_belongs_to(tmp_path, capsys):
    spec = tmp_path / "refunds.md"
    spec.write_text("- Refuse when:\n  - it was used.\n", encoding="utf-8")

    main(["read", str(spec)])

    assert "    under: Refuse when:\n    it was used." in capsys.readouterr().out


@pytest.mark.parametrize(("arguments", "expected"), [([], 0), (["--strict"], 1)], ids=["default", "strict"])
def test_main_check_unchecked_clause_fails_only_when_strict(tmp_path, arguments, expected):
    (tmp_path / "src").mkdir()
    (tmp_path / "pricing.md").write_text("Rule.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [pricing.md]\nsource_roots: [src]\n", encoding="utf-8")

    exit_code = main(["check", str(tmp_path), *arguments])

    assert exit_code == expected


def test_main_check_names_an_unread_lock_even_beside_uv_lock(tmp_path, capsys):
    (tmp_path / "src").mkdir()
    (tmp_path / "pricing.md").write_text("Rule.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [pricing.md]\nsource_roots: [src]\n", encoding="utf-8")
    for name in ("uv.lock", "poetry.lock"):
        (tmp_path / name).write_text("", encoding="utf-8")

    main(["check", str(tmp_path)])

    assert "Not used: poetry.lock" in capsys.readouterr().out


# The questions shown, at three points around QUESTIONS_SHOWN.
@pytest.mark.parametrize(("open_questions", "shown"), [(2, 2), (3, 3), (4, 3)], ids=["below", "at", "above"])
def test_print_search_shows_at_most_the_first_questions(capsys, open_questions, shown):
    found = tuple(Disagreement({"n": str(n)}, (Reading("a", 1, {}), Reading("b", 1, {})), 1) for n in range(open_questions))
    assert QUESTIONS_SHOWN == 3

    print_search(SearchResult("a.md", "c1", COMPLETED, usable=2, probes=4, disagreements=found))

    printed = capsys.readouterr().out
    assert f"{open_questions} open question(s), showing {shown}" in printed
    assert printed.count("probes]") == shown
