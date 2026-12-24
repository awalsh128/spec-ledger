"""The docs' link check: it finds a link to a missing file or heading, and names headings as GitHub does."""

import pytest
from check_links import GITHUB_FILE, Page, broken_links


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "README.md").write_text("# Top\n")
    (tmp_path / "docs" / "guide.md").write_text("# Guide\n\n## 📦 Install\n")
    return tmp_path


@pytest.mark.parametrize(
    "link",
    [
        "guide.md",
        "../README.md#top",
        "#-install",
        f"{GITHUB_FILE}docs/guide.md#-install",
        "https://example.com/gone.md#nothing",
        "mailto:someone@example.com",
    ],
)
def test_broken_links_link_that_resolves_or_leaves_the_repository_is_accepted(repo, link):
    problems = broken_links(repo, "docs/guide.md", [link])

    assert problems == []


@pytest.mark.parametrize(
    ("link", "reason"),
    [
        ("gone.md", "no such file"),
        ("README.md", "no such file"),  # relative to docs/, not to the top
        (f"{GITHUB_FILE}docs/gone.md", "no such file"),
        ("#installing", "no such heading"),
        ("../README.md#install", "no such heading"),
    ],
)
def test_broken_links_link_that_leads_nowhere_is_named_with_the_reason(repo, link, reason):
    problems = broken_links(repo, "docs/guide.md", [link])

    assert problems == [f"docs/guide.md: {link}: {reason}"]


@pytest.mark.parametrize(
    ("markdown", "anchors"),
    [
        ("## The quick way: `spec-ledger start`", {"the-quick-way-spec-ledger-start"}),
        ("## C++ & Go", {"c--go"}),
        ("## Same\n\n## Same\n\n## Same", {"same", "same-1", "same-2"}),
        ("```md\n## In a code block\n```", set()),
    ],
    ids=["code and punctuation", "symbols", "repeated", "code block"],
)
def test_page_headings_get_githubs_anchors(markdown, anchors):
    page = Page(markdown)

    assert page.anchors == anchors


def test_page_links_from_markdown_tables_and_html_are_all_found():
    markdown = '[a](a.md)\n\n<img src="b.svg">\n\n| x |\n| - |\n| [c](c.md) |\n\n`[d](d.md)`\n'

    page = Page(markdown)

    assert page.links == ["a.md", "b.svg", "c.md"]
