"""init and bind, through the command line, and the checks init and the Set up page share."""

import pytest

from spec_ledger.cli import main
from spec_ledger.config import ConfigError, load_config
from spec_ledger.setup import check_choices


def test_main_init_new_project_writes_the_configuration_and_says_what_to_add(tmp_path, capsys):
    (tmp_path / "a.md").write_text("A.\n")
    (tmp_path / "src").mkdir()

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
    (tmp_path / "src").mkdir()

    assert main(["init", str(tmp_path), "--spec", "bob's.md", "--source", "src"]) == 0
    assert load_config(tmp_path).specs == ("bob's.md",)


def test_main_init_pattern_matching_nothing_fails_and_writes_no_configuration(tmp_path, capsys):
    # Regression: a failed init left an invalid file behind, and a second init then refused to run.
    (tmp_path / "src").mkdir()

    exit_code = main(["init", str(tmp_path), "--spec", "nothing/*.md", "--source", "src"])

    assert exit_code == 1
    assert "nothing matches nothing/*.md" in capsys.readouterr().err
    assert not (tmp_path / "spec-ledger.yaml").exists()


def test_main_init_after_a_failed_init_succeeds_with_corrected_patterns(tmp_path):
    (tmp_path / "a.md").write_text("A.\n")
    (tmp_path / "src").mkdir()
    main(["init", str(tmp_path), "--spec", "nothing/*.md", "--source", "src"])

    exit_code = main(["init", str(tmp_path), "--spec", "a.md", "--source", "src"])

    assert exit_code == 0


@pytest.mark.parametrize("source", ["missing", "../outside", "a.md"])
def test_main_init_source_that_is_not_a_folder_inside_the_project_writes_nothing(tmp_path, capsys, source):
    project = tmp_path / "project"
    project.mkdir()
    (project / "a.md").write_text("A.\n")
    (tmp_path / "outside").mkdir()

    exit_code = main(["init", str(project), "--spec", "a.md", "--source", source])

    assert exit_code == 1
    assert f"source root {source}: not a folder inside the project" in capsys.readouterr().err
    assert not (project / "spec-ledger.yaml").exists()


def _bare(root):
    (root / "specs").mkdir()
    (root / "specs" / "a.md").write_text("A.\n")
    (root / "src").mkdir()
    return root


def test_check_choices_valid_choices_expand_the_patterns_and_write_nothing(tmp_path):
    root = _bare(tmp_path)

    config = check_choices(root, ["specs/*.md"], ["src"])

    assert config.specs == ("specs/a.md",)
    assert not (root / "spec-ledger.yaml").exists()


@pytest.mark.parametrize(
    ("specs", "roots", "error"),
    [
        pytest.param([], ["src"], ValueError, id="no-specs"),
        pytest.param(["specs/*.md"], [], ValueError, id="no-roots"),
        pytest.param(["specs/*.md"], ["missing"], ValueError, id="root-missing"),
        pytest.param(["specs/*.md"], ["../elsewhere"], ValueError, id="root-outside"),
        pytest.param(["nowhere/*.md"], ["src"], ConfigError, id="pattern-matches-nothing"),
    ],
)
def test_check_choices_invalid_choices_raise(tmp_path, specs, roots, error):
    root = _bare(tmp_path)

    with pytest.raises(error):
        check_choices(root, specs, roots)


def test_check_choices_existing_configuration_raises(tmp_path):
    root = _bare(tmp_path)
    (root / "spec-ledger.yaml").write_text("kept\n")

    with pytest.raises(ValueError, match="already exists"):
        check_choices(root, ["specs/*.md"], ["src"])
