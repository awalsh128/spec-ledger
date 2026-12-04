import pytest

from spec_ledger.config import ConfigError, load_config


@pytest.fixture
def project(tmp_path):
    def make(specs, *files):
        for name in files:
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("Rule.\n", encoding="utf-8")
        (tmp_path / "spec-ledger.yaml").write_text(f"specs: {specs}\nsource_roots: [src]\n", encoding="utf-8")
        return tmp_path

    return make


@pytest.mark.parametrize(
    ("pattern", "files", "expected"),
    [
        pytest.param(
            "'specs/*/spec.md'",
            ("specs/002-b/spec.md", "specs/001-a/spec.md", "specs/001-a/plan.md"),
            ("specs/001-a/spec.md", "specs/002-b/spec.md"),
            id="spec-kit",
        ),
        pytest.param(
            "'.kiro/specs/*/requirements.md'",
            (".kiro/specs/b/requirements.md", ".kiro/specs/a/requirements.md"),
            (".kiro/specs/a/requirements.md", ".kiro/specs/b/requirements.md"),
            id="kiro",
        ),
        pytest.param("'**/*.md'", ("b.md", "a/c.md"), ("a/c.md", "b.md"), id="any-depth"),
    ],
)
def test_load_config_pattern_expands_to_matching_files_in_a_stable_order(project, pattern, files, expected):
    root = project(f"[{pattern}]", *files)

    config = load_config(root)

    assert config.specs == expected


def test_load_config_file_named_twice_is_listed_once_where_first_named(project):
    root = project("[b.md, '*.md']", "a.md", "b.md")

    assert load_config(root).specs == ("b.md", "a.md")


def test_load_config_existing_path_with_pattern_characters_is_taken_literally(project):
    root = project("['spec[1].md']", "spec[1].md")

    assert load_config(root).specs == ("spec[1].md",)


@pytest.mark.parametrize("pattern", ["'specs/*/spec.md'", "'/etc/*.md'"], ids=["no-match", "absolute"])
def test_load_config_pattern_that_cannot_match_is_an_error_naming_it(project, pattern):
    root = project(f"[{pattern}]")

    with pytest.raises(ConfigError) as raised:
        load_config(root)

    assert pattern.strip("'") in str(raised.value)
