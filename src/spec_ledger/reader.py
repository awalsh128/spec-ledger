"""Read a Markdown spec into proposed clauses. Deterministic, and it never writes the file."""

import hashlib
from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode

SKIPPED_KINDS = {
    "fence": "code block",
    "code_block": "code block",
    "table": "table",
    "blockquote": "block quote",
    "html_block": "HTML block",
}
FRONT_MATTER_FENCE = "---"


@dataclass(frozen=True)
class ProposedClause:
    headings: tuple[str, ...]
    text: str
    line: int
    hash: str  # of the text with whitespace normalized


@dataclass(frozen=True)
class SkippedBlock:
    kind: str
    line: int


@dataclass(frozen=True)
class Reading:
    clauses: tuple[ProposedClause, ...]
    skipped: tuple[SkippedBlock, ...]


def read_spec(markdown: str) -> Reading:
    """Propose one clause for each list item and each paragraph outside a list."""
    lines = markdown.splitlines()
    front_matter_lines = _count_front_matter_lines(lines)
    body = "\n".join(lines[front_matter_lines:])

    walker = _Walker(line_offset=front_matter_lines)
    if front_matter_lines:
        walker.skipped.append(SkippedBlock("front matter", 1))
    tokens = MarkdownIt("commonmark").enable("table").parse(body)
    walker.walk(SyntaxTreeNode(tokens))
    return Reading(tuple(walker.clauses), tuple(walker.skipped))


def _count_front_matter_lines(lines: list[str]) -> int:
    if not lines or lines[0].rstrip() != FRONT_MATTER_FENCE:
        return 0
    for index, line in enumerate(lines[1:], start=1):
        if line.rstrip() == FRONT_MATTER_FENCE:
            return index + 1
    return 0


class _Walker:
    def __init__(self, line_offset: int):
        self.line_offset = line_offset
        self.headings: list[tuple[int, str]] = []  # (level, text), outermost first
        self.clauses: list[ProposedClause] = []
        self.skipped: list[SkippedBlock] = []

    def walk(self, node: SyntaxTreeNode) -> None:
        for child in node.children:
            self._visit(child)

    def _visit(self, node: SyntaxTreeNode) -> None:
        if node.type == "heading":
            self._enter_heading(node)
        elif node.type == "paragraph":
            self._add_clause([node])
        elif node.type == "list_item":
            self._visit_list_item(node)
        elif node.type in SKIPPED_KINDS:
            self.skipped.append(SkippedBlock(SKIPPED_KINDS[node.type], self._line_of(node)))
        else:
            self.walk(node)

    def _visit_list_item(self, item: SyntaxTreeNode) -> None:
        """The item's own paragraphs make one clause; nested lists and other blocks are visited after."""
        paragraphs = [child for child in item.children if child.type == "paragraph"]
        if paragraphs:
            self._add_clause(paragraphs)
        for child in item.children:
            if child.type != "paragraph":
                self._visit(child)

    def _enter_heading(self, node: SyntaxTreeNode) -> None:
        level = int(node.tag.removeprefix("h"))
        while self.headings and self.headings[-1][0] >= level:
            self.headings.pop()
        self.headings.append((level, _inline_text(node)))

    def _add_clause(self, paragraphs: list[SyntaxTreeNode]) -> None:
        text = "\n\n".join(_inline_text(paragraph) for paragraph in paragraphs)
        normalized = " ".join(text.split())
        self.clauses.append(
            ProposedClause(
                headings=tuple(heading for _, heading in self.headings),
                text=text,
                line=self._line_of(paragraphs[0]),
                hash=hashlib.sha256(normalized.encode()).hexdigest(),
            )
        )

    def _line_of(self, node: SyntaxTreeNode) -> int:
        first_line, _ = node.map
        return self.line_offset + first_line + 1


def _inline_text(node: SyntaxTreeNode) -> str:
    return "".join(child.content for child in node.children if child.type == "inline")
