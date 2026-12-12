"""The kit format's optional fields, the files a module may be in, and a Python function defined twice."""

from pathlib import Path

import pytest
from spec_ledger.kits import KitError, kit_directory, kit_for_module, load_kit, module_files

from spec_ledger.setup import draft_binding


def test_java_kit_reads_its_compile_fields():
    kit = load_kit(kit_directory("java"))

    assert kit.compile == "sh /run/spec-ledger/kit/compile.sh"
    assert kit.compile_cache == "/opt/spec-ledger/gradle-home"
    assert kit.environment == {"GRADLE_USER_HOME": "/opt/spec-ledger/gradle-home"}
    assert kit.facade_suffix == ""


def test_python_kit_has_no_compile_step_or_environment():
    kit = load_kit(kit_directory("python"))

    assert (kit.compile, kit.compile_cache, kit.environment, kit.facade_suffix) == (None, None, {}, "")


def test_kotlin_module_files_include_the_file_named_for_its_class():
    kit = load_kit(kit_directory("kotlin"))

    files = module_files(kit, "com.example.DiscountKt")

    assert files[0] == Path("com/example/DiscountKt.kt")
    assert Path("com/example/Discount.kt") in files


def test_kotlin_facade_suffix_alone_names_no_file_to_strip_to():
    kit = load_kit(kit_directory("kotlin"))

    assert module_files(kit, "Kt") == [Path("Kt.kt"), Path("Kt/__init__.kt")]


def test_python_module_files_are_unchanged():
    kit = load_kit(kit_directory("python"))

    assert module_files(kit, "pkg.mod") == [Path("pkg/mod.py"), Path("pkg/mod/__init__.py")]


def test_kit_for_module_finds_a_kotlin_facade_by_its_file(tmp_path):
    sources = tmp_path / "src" / "main" / "kotlin" / "com" / "example"
    sources.mkdir(parents=True)
    (sources / "Discount.kt").write_text("package com.example\n", encoding="utf-8")

    kit = kit_for_module(tmp_path, ["src/main/kotlin"], "com.example.DiscountKt")

    assert kit.name == "kotlin"


def test_kit_for_module_with_no_file_is_the_python_kit(tmp_path):
    kit = kit_for_module(tmp_path, ["src"], "com.example.Missing")

    assert kit.name == "python"


def test_kit_refuses_an_unknown_field(tmp_path):
    (tmp_path / "kit.toml").write_text(
        'name = "x"\nextensions = []\nsource_roots = []\nbuild = "true"\nrun = "true"\nartefact = "/a"\n'
        'bogus = "y"\n',
        encoding="utf-8",
    )

    with pytest.raises(KitError, match="unknown field bogus"):
        load_kit(tmp_path)


def test_python_drafting_keeps_the_first_of_two_definitions(tmp_path):
    (tmp_path / "src").mkdir()
    twice = "def double(n: int) -> int:\n    return n\n\n\ndef double(n: int) -> int:\n    return 2 * n\n"
    (tmp_path / "src" / "maths.py").write_text(twice, encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [maths.md]\nsource_roots: [src]\n", encoding="utf-8")
    (tmp_path / "maths.md").write_text("Doubling.\n", encoding="utf-8")

    binding = draft_binding(tmp_path, "maths:double")

    assert "n: { type: int }" in binding


def test_java_drafting_refuses_an_overloaded_name(tmp_path):
    (tmp_path / "src").mkdir()
    overloads = (
        "class Sizes {\n"
        "  public static int size(int a) { return a; }\n"
        "  public static int size(String a) { return 0; }\n"
        "}\n"
    )
    (tmp_path / "src" / "Sizes.java").write_text(overloads, encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [sizes.md]\nsource_roots: [src]\n", encoding="utf-8")
    (tmp_path / "sizes.md").write_text("Sizes.\n", encoding="utf-8")

    with pytest.raises(ValueError, match="overloaded"):
        draft_binding(tmp_path, "Sizes:size")
