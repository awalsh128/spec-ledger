"""Plan decision D-241: a compiled kit's evidence names the exact build it ran, as a fifth key.

Runs a real C++ build through Docker, as test_conformance does, and reads the stored evidence back. Not
approved yet: written for owner approval before any code.
"""

import shutil

import pytest
from test_conformance import write_project

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.evidence import load_evidence

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

COMMENT_ONLY = "// a comment that changes the source, not the build\n"


@pytest.fixture
def project(tmp_path):
    write_project(tmp_path, "cpp")
    return tmp_path


def build_of(root, clause="int-echo"):
    """The build hash evidence recorded for a clause after a check."""
    check_project(root)
    recorded = load_evidence(root)
    return next(evidence for (_, found, _), evidence in recorded.items() if found == clause).keys


def test_a_compiled_check_records_a_build_hash(project):
    keys = build_of(project)

    assert len(keys.build_hash) == 64


def test_the_same_source_builds_to_the_same_hash(project):
    first = build_of(project)

    second = build_of(project)

    assert second.build_hash == first.build_hash


def test_a_comment_only_edit_changes_the_source_but_not_the_build(project):
    first = build_of(project)
    header = project / "src" / "echo.h"
    header.write_text(header.read_text(encoding="utf-8") + COMMENT_ONLY, encoding="utf-8")

    second = build_of(project)

    assert second.code_hash != first.code_hash
    assert second.build_hash == first.build_hash
