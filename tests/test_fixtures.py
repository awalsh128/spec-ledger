"""Every public spec fixture keeps its license and says where it came from."""

import hashlib
import tomllib
from pathlib import Path

import pytest

SPECS_DIR = Path(__file__).parent / "fixtures" / "specs"
FIXTURE_DIRS = sorted(path for path in SPECS_DIR.iterdir() if path.is_dir())
PINNED_SPECS = 9
FRAMEWORKS = {"Kiro", "Spec Kit", "OpenSpec", "Markdown"}


def test_spec_fixtures_all_planned_specs_are_present():
    assert len(FIXTURE_DIRS) == PINNED_SPECS


@pytest.mark.parametrize("fixture", FIXTURE_DIRS, ids=lambda path: path.name)
def test_spec_fixture_source_record_is_complete_and_matches_the_file(fixture):
    source = tomllib.loads((fixture / "SOURCE.toml").read_text(encoding="utf-8"))

    spec_hash = hashlib.sha256((fixture / "spec.md").read_bytes()).hexdigest()

    assert source["sha256"] == spec_hash
    assert len(source["commit"]) == 40
    assert source["commit"] in source["url"]
    assert source["path"] and source["fetched"]
    assert source["license"] == "MIT"
    assert source["framework"] in FRAMEWORKS
    assert source["license_sha256"] == hashlib.sha256((fixture / "LICENSE").read_bytes()).hexdigest()
    assert (fixture / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")
