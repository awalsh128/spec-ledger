"""`init --detect`: what it proposes for each layout, and that it writes only after a yes."""

import shutil
import tomllib
from pathlib import Path

import pytest

from spec_ledger.cli import main
from spec_ledger.config import CONFIG_NAME, load_config, parse_config
from spec_ledger.detect import KIT_ROOTS, detect, kits_used
from spec_ledger.kits import SHIPPED_KITS

SPECS_DIR = Path(__file__).parent / "fixtures" / "specs"
# Each spec tool's fixtures, at the path its project keeps them; plain-Markdown specs have no fixed layout.
FRAMEWORK_SOURCES = sorted(
    path
    for path in SPECS_DIR.glob("*/SOURCE.toml")
    if tomllib.loads(path.read_text(encoding="utf-8"))["framework"] in ("Kiro", "Spec Kit", "OpenSpec")
)


def touch(root, *names):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("- A clause.\n" if name.endswith(".md") else "", encoding="utf-8")


@pytest.mark.parametrize(
    "layout, pattern",
    [
        (".kiro/specs/invoices/requirements.md", ".kiro/specs/*/requirements.md"),
        ("specs/001-login/spec.md", "specs/*/spec.md"),
        ("openspec/specs/auth/spec.md", "openspec/specs/**/spec.md"),
        ("openspec/specs/identity/user-auth/spec.md", "openspec/specs/**/spec.md"),
        ("SPEC.md", "SPEC.md"),
    ],
    ids=["kiro", "spec-kit", "openspec", "openspec-nested", "root-spec"],
)
def test_detect_known_spec_layout_proposes_its_pattern(tmp_path, layout, pattern):
    touch(tmp_path, layout)

    assert detect(tmp_path).specs == (pattern,)


def test_detect_docs_only_when_no_known_layout_exists(tmp_path):
    touch(tmp_path, "docs/guide/a.md")

    assert detect(tmp_path).specs == ("docs/**/*.md",)


def test_detect_known_layout_wins_over_docs(tmp_path):
    touch(tmp_path, "docs/a.md", "specs/1/spec.md")

    assert detect(tmp_path).specs == ("specs/*/spec.md",)


def test_detect_skips_spec_files_inside_ignored_folders(tmp_path):
    touch(tmp_path, "node_modules/pkg/SPEC.md", ".venv/lib/SPEC.md")

    assert detect(tmp_path).specs == ()


def test_detect_empty_folder_proposes_nothing_and_says_what_to_pass(tmp_path):
    proposal = detect(tmp_path)

    assert proposal.specs == () and proposal.source_roots == ()
    assert any("--spec" in note for note in proposal.notes) and any(
        "--source" in note for note in proposal.notes
    )


@pytest.mark.parametrize(
    "pyproject",
    [
        '[tool.setuptools.packages.find]\nwhere = ["lib"]\n',
        '[tool.setuptools.package-dir]\n"" = "lib"\n',
        '[tool.hatch.build.targets.wheel]\npackages = ["lib/mypkg"]\n',
        '[tool.poetry]\npackages = [{ include = "mypkg", from = "lib" }]\n',
    ],
    ids=["setuptools-find", "setuptools-package-dir", "hatch", "poetry"],
)
def test_detect_source_root_declared_in_pyproject_is_proposed(tmp_path, pyproject):
    (tmp_path / "lib" / "mypkg").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(pyproject, encoding="utf-8")

    assert detect(tmp_path).source_roots == ("lib",)


def test_detect_declared_root_that_is_not_a_folder_inside_the_project_is_dropped(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.setuptools.packages.find]\nwhere = ["../elsewhere", "/abs", "missing"]\n'
    )

    assert detect(tmp_path).source_roots == ()


def test_detect_unreadable_pyproject_falls_back_to_the_src_folder(tmp_path):
    (tmp_path / "pyproject.toml").write_text("not = [toml", encoding="utf-8")
    (tmp_path / "src").mkdir()

    assert detect(tmp_path).source_roots == ("src",)


def test_detect_packages_at_the_top_are_left_to_the_person_with_a_hint(tmp_path):
    # Regression: "." would copy the specs, ledgers and tests into the hashed source.
    touch(tmp_path, "scripts/__init__.py", "mypkg/__init__.py")

    proposal = detect(tmp_path)

    assert proposal.source_roots == ()
    assert any("--source ." in note for note in proposal.notes)


def test_detect_hatch_package_deeper_than_one_folder_is_not_guessed(tmp_path):
    (tmp_path / "lib" / "ns" / "pkg").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text('[tool.hatch.build.targets.wheel]\npackages = ["lib/ns/pkg"]\n')

    assert detect(tmp_path).source_roots == ()


def test_detect_declared_root_that_is_a_symlink_out_of_the_project_is_dropped(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    (project / "lib").symlink_to(outside)
    (project / "pyproject.toml").write_text('[tool.setuptools.packages.find]\nwhere = ["lib"]\n')

    assert detect(project).source_roots == ()


def test_detect_reads_no_spec_text(tmp_path, monkeypatch):
    touch(tmp_path, "specs/a/spec.md")
    original = type(tmp_path).read_text

    def refuse_markdown(self, *args, **kwargs):
        if self.suffix == ".md":
            raise AssertionError(f"read {self}")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(type(tmp_path), "read_text", refuse_markdown)

    assert detect(tmp_path).specs == ("specs/*/spec.md",)


def project(tmp_path):
    touch(tmp_path, ".kiro/specs/a/requirements.md", "src/pkg/__init__.py")
    return tmp_path


def test_main_init_detect_yes_writes_a_configuration_that_loads(tmp_path, capsys):
    project(tmp_path)

    exit_code = main(["init", str(tmp_path), "--detect", "--yes"])

    assert exit_code == 0
    config = load_config(tmp_path)
    assert config.specs == (".kiro/specs/a/requirements.md",) and config.source_roots == ("src",)
    assert "Proposed spec-ledger.yaml" in capsys.readouterr().out


def test_main_init_detect_answered_yes_writes(tmp_path, monkeypatch):
    project(tmp_path)
    monkeypatch.setattr("builtins.input", lambda prompt: "y")

    assert main(["init", str(tmp_path), "--detect"]) == 0
    assert (tmp_path / CONFIG_NAME).exists()


@pytest.mark.parametrize("answer", ["", "n", "maybe"])
def test_main_init_detect_any_other_answer_writes_nothing(tmp_path, monkeypatch, answer):
    project(tmp_path)
    monkeypatch.setattr("builtins.input", lambda prompt: answer)

    exit_code = main(["init", str(tmp_path), "--detect"])

    assert exit_code == 1
    assert not (tmp_path / CONFIG_NAME).exists()


def test_main_init_detect_with_no_terminal_writes_nothing_and_says_how_to(tmp_path, monkeypatch, capsys):
    project(tmp_path)

    def no_input(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", no_input)

    assert main(["init", str(tmp_path), "--detect"]) == 1
    assert not (tmp_path / CONFIG_NAME).exists()
    assert "Pass --yes" in capsys.readouterr().out


def test_main_init_detect_existing_configuration_is_left_alone(tmp_path, capsys):
    project(tmp_path)
    (tmp_path / CONFIG_NAME).write_text("keep: me\n", encoding="utf-8")

    exit_code = main(["init", str(tmp_path), "--detect", "--yes"])

    assert exit_code == 1
    assert (tmp_path / CONFIG_NAME).read_text(encoding="utf-8") == "keep: me\n"
    assert "already exists" in capsys.readouterr().err


def test_main_init_detect_nothing_found_asks_for_flags_and_writes_nothing(tmp_path, capsys):
    exit_code = main(["init", str(tmp_path), "--detect", "--yes"])

    assert exit_code == 1
    assert "--spec" in capsys.readouterr().err
    assert not (tmp_path / CONFIG_NAME).exists()


def test_main_init_detect_explicit_flags_replace_what_was_detected(tmp_path):
    project(tmp_path)
    touch(tmp_path, "other.md")

    main(["init", str(tmp_path), "--detect", "--yes", "--spec", "other.md"])

    assert load_config(tmp_path).specs == ("other.md",)
    assert load_config(tmp_path).source_roots == ("src",)


def test_main_init_detect_invalid_explicit_pattern_writes_nothing(tmp_path):
    project(tmp_path)

    exit_code = main(["init", str(tmp_path), "--detect", "--yes", "--spec", "nothing/*.md"])

    assert exit_code == 1
    assert not (tmp_path / CONFIG_NAME).exists()


def test_main_init_without_detect_or_flags_fails_and_says_why(tmp_path, capsys):
    assert main(["init", str(tmp_path)]) == 1
    assert "--detect" in capsys.readouterr().err


@pytest.mark.parametrize("source", ["nonexistent", "../x", "/abs"])
def test_main_init_detect_source_override_that_is_not_a_folder_inside_the_project_writes_nothing(
    tmp_path, source
):
    project(tmp_path)

    exit_code = main(["init", str(tmp_path), "--detect", "--yes", "--source", source])

    assert exit_code == 1
    assert not (tmp_path / CONFIG_NAME).exists()


@pytest.mark.parametrize(
    ("names", "listed"),
    [
        ("abcd", "docs/a.md, docs/b.md, docs/c.md, docs/d.md\n"),
        ("abcde", "docs/a.md, docs/b.md, docs/c.md, docs/d.md, docs/e.md\n"),
        ("abcdef", "docs/a.md, docs/b.md, docs/c.md, docs/d.md, docs/e.md, ...\n"),
    ],
    ids=["below", "at", "above"],
)
def test_main_init_detect_names_at_most_the_first_five_specs_matched(tmp_path, capsys, names, listed):
    touch(tmp_path, *[f"docs/{name}.md" for name in names], "src/x.py")

    main(["init", str(tmp_path), "--detect", "--yes"])

    assert f"match {len(names)} spec file(s): {listed}" in capsys.readouterr().out


@pytest.mark.parametrize("source", FRAMEWORK_SOURCES, ids=lambda path: path.parent.name)
def test_detect_public_fixture_at_its_real_path_proposes_a_config_that_loads_it(tmp_path, source):
    path = tomllib.loads(source.read_text(encoding="utf-8"))["path"]
    (tmp_path / path).parent.mkdir(parents=True)
    shutil.copyfile(source.parent / "spec.md", tmp_path / path)
    touch(tmp_path, "src/pkg/__init__.py")

    proposal = detect(tmp_path)

    config = parse_config(
        tmp_path, {"specs": list(proposal.specs), "source_roots": list(proposal.source_roots)}, tmp_path
    )
    assert config.specs == (path,)


def test_kits_used_ignores_files_in_folders_specs_skip(tmp_path):
    (tmp_path / "package.json").write_text('{"name": "pricing"}\n', encoding="utf-8")
    (tmp_path / "node_modules" / "lib").mkdir(parents=True)
    (tmp_path / "node_modules" / "lib" / "index.py").write_text("x = 1\n", encoding="utf-8")

    assert kits_used(tmp_path) == ["typescript"]


def test_every_shipped_kit_says_how_it_proposes_source_roots():
    assert set(KIT_ROOTS) == set(SHIPPED_KITS)
