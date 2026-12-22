import sys

import pytest

from spec_ledger.config import ConfigError, SamplerChoice, load_config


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


@pytest.mark.parametrize(
    ("specs", "files", "problem"),
    [
        pytest.param("[pricng.md]", ("pricing.md",), "pricng.md", id="mistyped-file"),
        pytest.param("['docs/a.*']", ("docs/a.md", "docs/a.txt"), "same ledger", id="two-specs-one-ledger"),
    ],
)
def test_load_config_specs_that_cannot_be_checked_are_an_error(project, specs, files, problem):
    root = project(specs, *files)

    with pytest.raises(ConfigError) as raised:
        load_config(root)

    assert problem in str(raised.value)


@pytest.mark.skipif(sys.version_info >= (3, 13), reason="Python 3.13 accepts `**.md` as a pattern")
def test_load_config_pattern_python_cannot_read_is_an_error_naming_it(project):
    root = project("['specs/**.md']", "specs/a.md")

    with pytest.raises(ConfigError, match="invalid pattern"):
        load_config(root)


@pytest.mark.skipif(sys.version_info < (3, 13), reason="before Python 3.13 `**.md` is refused")
def test_load_config_double_star_before_a_suffix_matches(project):
    root = project("['specs/**.md']", "specs/a.md")

    assert load_config(root).specs == ("specs/a.md",)


def test_load_config_pattern_skips_ledgers_and_installed_packages(project):
    root = project("['**/*']", "a.md", "a.ledger.yaml", ".venv/lib/readme.md", "node_modules/x/readme.md")
    (root / "spec-ledger.yaml").write_text("specs: ['**/*.*']\nsource_roots: [src]\n", encoding="utf-8")

    config = load_config(root)

    assert config.specs == ("a.md",)


def test_load_config_same_file_written_two_ways_is_listed_once(project):
    root = project("[./b.md, '*.md']", "a.md", "b.md")

    assert load_config(root).specs == ("b.md", "a.md")


@pytest.mark.parametrize(
    ("value", "accepted"), [(-1, False), (0, False), (1, True)], ids=["below", "zero", "one"]
)
def test_load_config_limit_must_be_at_least_one(project, value, accepted):
    root = project("[a.md]", "a.md")
    path = root / "spec-ledger.yaml"
    path.write_text(path.read_text() + f"limits: {{ case_seconds: {value} }}\n", encoding="utf-8")

    if accepted:
        assert load_config(root).limits.case_seconds == value
        return
    with pytest.raises(ConfigError, match="limits"):
        load_config(root)


def test_load_config_cmake_target_is_read_and_is_none_without_the_section(project):
    root = project("[a.md]", "a.md")
    path = root / "spec-ledger.yaml"
    without = load_config(root)
    path.write_text(path.read_text() + "cmake: { target: shop }\n", encoding="utf-8")

    chosen = load_config(root)

    assert (without.cmake_target, chosen.cmake_target) == (None, "shop")


@pytest.mark.parametrize(
    "section",
    ["shop", "{}", "{ target: }", "{ target: '' }", "{ target: 3 }", "{ target: shop, options: [] }"],
    ids=["not-a-mapping", "no-target", "null", "empty", "number", "unknown-key"],
)
def test_load_config_cmake_section_without_one_target_name_is_an_error(project, section):
    root = project("[a.md]", "a.md")
    path = root / "spec-ledger.yaml"
    path.write_text(path.read_text() + f"cmake: {section}\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="cmake: expected one key, target"):
        load_config(root)


@pytest.mark.parametrize(
    ("section", "expected"),
    [
        pytest.param("", None, id="absent"),
        pytest.param("sampler: { agent: claude }", SamplerChoice("claude"), id="agent"),
        pytest.param(
            "sampler: { agent: claude, model: m }", SamplerChoice("claude", "m"), id="agent-and-model"
        ),
    ],
)
def test_load_config_sampler_names_an_agent_and_optionally_a_model(project, section, expected):
    root = project("[a.md]", "a.md")
    path = root / "spec-ledger.yaml"
    path.write_text(path.read_text() + section + "\n", encoding="utf-8")

    assert load_config(root).sampler == expected


@pytest.mark.parametrize(
    "section",
    [
        "claude",
        "{}",
        "{ model: m }",
        "{ agent: }",
        "{ agent: '' }",
        "{ agent: 3 }",
        "{ agent: claude, image: i }",
    ],
    ids=["not-a-mapping", "empty", "model-only", "null", "blank", "number", "unknown-key"],
)
def test_load_config_malformed_sampler_is_an_error(project, section):
    root = project("[a.md]", "a.md")
    path = root / "spec-ledger.yaml"
    path.write_text(path.read_text() + f"sampler: {section}\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="sampler: expected agent"):
        load_config(root)
