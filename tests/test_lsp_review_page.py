"""The review page the language server opens."""

import subprocess
import sys
import urllib.request
from importlib.metadata import version
from urllib.parse import urldefrag

import pytest

from spec_ledger.lsp.review_page import ReviewPage, cli_command
from spec_ledger.review.links import clause_anchor

SPEC = "Orders of 100 or more ship free.\n"


@pytest.fixture
def review_page(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "shipping.md").write_text(SPEC, encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text(
        "specs: [shipping.md]\nsource_roots: [src]\n", encoding="utf-8"
    )
    page = ReviewPage(tmp_path)
    yield page
    page.stop()


def test_url_for_clause_points_at_its_anchor_on_the_served_ledger_view(review_page):
    url = review_page.url_for("shipping.md", "c1")

    address, fragment = urldefrag(url)
    with urllib.request.urlopen(address, timeout=60) as response:
        status = response.status
    assert fragment == clause_anchor("shipping.md", "c1")
    assert status == 200


def test_url_for_twice_reuses_the_running_page(review_page):
    first = review_page.url_for()

    second = review_page.url_for()

    assert first == second


def test_cli_command_from_python_runs_this_spec_ledger(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)

    finished = subprocess.run([*cli_command(), "--version"], capture_output=True, text=True, timeout=60)

    assert finished.stdout.strip() == version("spec-ledger")


def test_cli_command_in_a_frozen_binary_runs_the_binary_itself(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    command = cli_command()

    assert command == [sys.executable]


def test_url_for_page_that_prints_no_address_raises_os_error_saying_so(tmp_path):
    page = ReviewPage(tmp_path, cli=[sys.executable, "-c", "print('boom')"])

    with pytest.raises(OSError, match="the review page did not start: boom"):
        page.url_for()


def test_stop_then_url_for_starts_a_new_page(review_page):
    first = review_page.url_for()

    review_page.stop()
    second = review_page.url_for()

    assert second != first
