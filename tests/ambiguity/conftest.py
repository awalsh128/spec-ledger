"""Fixtures shared by the ambiguity tests."""

import pytest

from shop_project import write_shop


@pytest.fixture
def project(tmp_path):
    return write_shop(tmp_path)
