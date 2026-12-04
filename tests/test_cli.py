from spec_ledger.cli import main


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
