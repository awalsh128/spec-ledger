"""init and bind, through the command line."""

from spec_ledger.cli import main


def test_main_init_new_project_writes_the_configuration_and_says_what_to_add(tmp_path, capsys):
    (tmp_path / "a.md").write_text("A.\n")

    exit_code = main(["init", str(tmp_path), "--spec", "a.md", "--source", "src"])

    assert exit_code == 0
    assert (tmp_path / "spec-ledger.yaml").exists()
    assert "agent instructions" in capsys.readouterr().out


def test_main_init_project_already_configured_is_left_alone(tmp_path):
    (tmp_path / "a.md").write_text("A.\n")
    (tmp_path / "spec-ledger.yaml").write_text("kept\n")

    exit_code = main(["init", str(tmp_path), "--spec", "a.md", "--source", "src"])

    assert exit_code == 1
    assert (tmp_path / "spec-ledger.yaml").read_text() == "kept\n"


def test_main_bind_drafts_from_the_signature_without_running_the_module(tmp_path, capsys):
    (tmp_path / "a.md").write_text("A.\n")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [a.md]\nsource_roots: [src]\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text("raise SystemExit(9)\n\ndef f(n: int, x) -> bool:\n    ...\n")

    assert main(["bind", "m:f", str(tmp_path)]) == 0

    drafted = capsys.readouterr().out
    for part in ("call: m:f", "n: { type: int }", "x: { type: TODO }", "result: { type: bool }"):
        assert part in drafted


def test_main_init_quotes_a_name_holding_a_quote(tmp_path):
    (tmp_path / "bob's.md").write_text("A.\n")

    assert main(["init", str(tmp_path), "--spec", "bob's.md", "--source", "src"]) == 0
