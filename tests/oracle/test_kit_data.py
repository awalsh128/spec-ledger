"""D-214 PR 1, proposed: a language kit is data in a directory, and the core runs any kit the same way.

These tests pin the kit loader and the generic runner's command. The command is built, not run, so no Docker
is needed. Not yet approved: they are written for owner approval before code.
"""

from pathlib import Path

import pytest

from spec_ledger.kits import KitError, load_kit, python_kit_directory
from spec_ledger.runners.kit_runner import kit_run_command

REQUIRED = ("name", "extensions", "source_roots", "build", "run", "artefact")

PYTHON_KIT_TOML = """\
name = "python"
extensions = [".py"]
source_roots = ["src"]
build = "pip install --target /out/deps -r requirements.txt"
run = "python3 -I /run/adapter.py"
artefact = "/out"
"""


def write_kit(directory: Path, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "kit.toml").write_text(text, encoding="utf-8")
    return directory


def without(key: str) -> str:
    return "\n".join(line for line in PYTHON_KIT_TOML.splitlines() if not line.startswith(f"{key} =")) + "\n"


def test_load_kit_reads_every_field_from_kit_toml(tmp_path):
    # Arrange
    kit_dir = write_kit(tmp_path / "python", PYTHON_KIT_TOML)

    # Act
    kit = load_kit(kit_dir)

    # Assert
    assert (kit.name, kit.extensions, kit.source_roots) == ("python", (".py",), ("src",))
    assert kit.run == "python3 -I /run/adapter.py"


@pytest.mark.parametrize("key", REQUIRED)
def test_load_kit_missing_a_required_field_names_that_field(tmp_path, key):
    # Arrange
    kit_dir = write_kit(tmp_path / "python", without(key))

    # Act
    with pytest.raises(KitError) as raised:
        load_kit(kit_dir)

    # Assert
    assert key in str(raised.value)


def test_load_kit_unknown_field_is_refused(tmp_path):
    # Arrange
    kit_dir = write_kit(tmp_path / "python", PYTHON_KIT_TOML + 'colour = "blue"\n')

    # Act
    with pytest.raises(KitError) as raised:
        load_kit(kit_dir)

    # Assert
    assert "colour" in str(raised.value)


def test_load_kit_without_kit_toml_is_refused(tmp_path):
    # Arrange
    empty = tmp_path / "nokit"
    empty.mkdir()

    # Act
    with pytest.raises(KitError) as raised:
        load_kit(empty)

    # Assert
    assert "kit.toml" in str(raised.value)


def test_shipped_python_kit_is_loadable_and_names_its_adapter():
    # Arrange
    directory = python_kit_directory()

    # Act
    kit = load_kit(directory)

    # Assert
    assert kit.name == "python"
    assert (directory / "adapter.py").is_file()


def test_kit_run_command_starts_the_kit_run_in_a_no_network_read_only_container(tmp_path):
    # Arrange
    kit = load_kit(write_kit(tmp_path / "python", PYTHON_KIT_TOML))
    source = tmp_path / "run-copy"
    source.mkdir()

    # Act
    command = kit_run_command(kit, image="spec-ledger-deps:abc", source=source, name="c1")

    # Assert
    assert command[:2] == ["docker", "run"]
    network = command.index("--network")
    assert command[network + 1] == "none"
    assert "--read-only" in command
    assert command[-len(kit.run.split()) :] == kit.run.split()


def test_a_new_kit_directory_needs_no_core_change(tmp_path):
    # A kit added as data (a new language) is run by the same generic command: nothing in the core names it.
    # Arrange
    kit = load_kit(
        write_kit(
            tmp_path / "ruby",
            'name = "ruby"\nextensions = [".rb"]\nsource_roots = ["lib"]\n'
            'build = "bundle install"\nrun = "ruby /run/adapter.rb"\nartefact = "/out"\n',
        )
    )
    source = tmp_path / "run-copy"
    source.mkdir()

    # Act
    command = kit_run_command(kit, image="spec-ledger-deps:xyz", source=source, name="c2")

    # Assert
    assert command[-2:] == ["ruby", "/run/adapter.rb"]
    assert "spec-ledger-deps:xyz" in command
