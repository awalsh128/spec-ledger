"""Fixtures shared by the judging tests."""

import pytest

from support import DEMO_BINDING, DEMO_EXAMPLE, Project, write_confirmed


@pytest.fixture
def project(tmp_path):
    return Project(tmp_path / "project")


@pytest.fixture
def make_ledger(tmp_path):
    """Build a ledger through the real loader, with its binding confirmed."""

    def make(binding=DEMO_BINDING, examples=DEMO_EXAMPLE):
        head = (
            "version: 1\nclauses:\n  - id: c1\n    text: Gold members get 10% off.\n"
            "    anchor: { file: pricing.md, headings: [Pricing], hash: abc }\n    binding:\n"
        )
        tail = f"examples:\n{examples}" if examples else ""
        return write_confirmed(tmp_path / "pricing.ledger.yaml", head + binding + "CONFIRMED" + tail)

    return make
