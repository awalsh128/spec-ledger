"""Fails when a link in the docs points at a file or a heading that does not exist.

Usage: uv run python tools/check_links.py

It reads every Markdown file git tracks, `llms.txt` and the VS Code client's install link. It checks links to
this repository, relative or as a GitHub address; it never opens a page on the web.
"""

import itertools
import re
import subprocess
import sys
from functools import cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

REPO = Path(__file__).resolve().parent.parent
GITHUB_FILE = "https://github.com/awalsh128/spec-ledger/blob/main/"
CODE_WITH_LINKS = "editors/vscode/src/extension.ts"
# Copies of other projects' specs, whose links lead to files that were not copied.
SKIPPED = "tests/fixtures/"


class Page(HTMLParser):
    """The links in a rendered Markdown file, and the anchors GitHub gives its headings."""

    def __init__(self, markdown: str) -> None:
        super().__init__()
        self.links: list[str] = []
        self.anchors: set[str] = set()
        self._heading: str | None = None  # the text so far of the heading being read
        self.feed(MarkdownIt("commonmark").enable("table").render(markdown))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if re.fullmatch("h[1-6]", tag):
            self._heading = ""
        self.links += [value for name, value in attrs if name in ("href", "src") and value]

    def handle_data(self, data: str) -> None:
        if self._heading is not None:
            self._heading += data

    def handle_endtag(self, tag: str) -> None:
        if self._heading is None or not re.fullmatch("h[1-6]", tag):
            return
        slug = re.sub(r"[^\w\- ]", "", self._heading.strip().lower()).replace(" ", "-")
        numbered = (f"{slug}-{n}" for n in itertools.count(1))
        self.anchors.add(next(a for a in itertools.chain([slug], numbered) if a not in self.anchors))
        self._heading = None


@cache
def read_page(path: Path) -> Page:
    return Page(path.read_text(encoding="utf-8"))


def broken_links(root: Path, name: str, links: list[str]) -> list[str]:
    """One message for each of the file's links that leads nowhere in the repository at `root`."""
    problems = []
    for link in links:
        in_repo = link.removeprefix(GITHUB_FILE)
        folder = root if in_repo != link else (root / name).parent
        parts = urlsplit(in_repo)
        if parts.scheme or parts.netloc:
            continue
        target = folder / unquote(parts.path) if parts.path else root / name
        if not target.exists():
            problems.append(f"{name}: {link}: no such file")
            continue
        if not parts.fragment or target.suffix != ".md":
            continue
        anchors = read_page(target.resolve()).anchors
        if unquote(parts.fragment) not in anchors:
            problems.append(f"{name}: {link}: no such heading")
    return problems


def main() -> int:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "*.md", "llms.txt"], cwd=REPO, capture_output=True, text=True, check=True
    )
    names = [n for n in listed.stdout.split("\0") if n and not n.startswith(SKIPPED) and (REPO / n).exists()]
    problems = []
    for name in names:
        problems += broken_links(REPO, name, read_page(REPO / name).links)
    code = (REPO / CODE_WITH_LINKS).read_text(encoding="utf-8")
    problems += broken_links(REPO, CODE_WITH_LINKS, re.findall(re.escape(GITHUB_FILE) + r'[^"\s]+', code))
    print("\n".join(problems) or f"Every link in {len(names)} Markdown files leads somewhere.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
