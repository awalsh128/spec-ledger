"""Read a Markdown spec into proposed clauses. Deterministic, and it never writes the file."""

from collections.abc import Sequence
from pathlib import Path
import hashlib
import re
from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from ruamel.yaml import YAML, YAMLError

from spec_ledger.spec.ledger import Clause

SKIPPED_KINDS = {
    "fence": "code block",
    "code_block": "code block",
    "table": "table",
    "blockquote": "block quote",
    "html_block": "HTML block",
}
FRONT_MATTER_OPEN = "---"
FRONT_MATTER_CLOSE = ("---", "...")


@dataclass(frozen=True)
class ProposedClause:
    """A block of a spec that could become a clause."""

    headings: tuple[str, ...]
    text: str
    line: int
    hash: str  # of the context and text, with whitespace normalized (Q-143)
    # The lead-in and parent items a sub-item belongs under, outermost first.
    context: tuple[str, ...] = ()


@dataclass(frozen=True)
class SkippedBlock:
    """A block no clause is proposed for, listed so that nothing is dropped silently."""

    kind: str
    line: int


@dataclass(frozen=True)
class Reading:
    """Everything found in one spec."""

    clauses: tuple[ProposedClause, ...]
    skipped: tuple[SkippedBlock, ...]


MATCHED, SOURCE_CHANGED, ORPHANED = "matched", "source_changed", "orphaned"


def spec_unreadable(root: Path, spec: str, allow_missing: bool = True) -> str | None:
    """Why the spec cannot be read, as a message that starts with its path; None when it can.

    A spec gone from disk is not unreadable: its clauses may be confirmed as meant to go (Q-208). Gone
    means the file is absent from a folder that exists, not a broken link or a missing folder, which
    could be a mount or a rename in progress. With `allow_missing` false a gone spec is a problem too.
    """
    path = root / spec
    try:
        path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        if allow_missing and path.parent.is_dir() and not path.is_symlink():
            return None
        return f"{path}: cannot be read: {error}"
    except (OSError, UnicodeDecodeError) as error:
        return f"{path}: cannot be read: {error}"
    return None


def ensure_readable(root: Path, spec: str, allow_missing: bool = False) -> None:
    """Raises ValueError, with the reason, when the spec cannot be read. For code that writes records.

    Only confirming that a clause was meant to go may proceed without the file (Q-208).
    """
    problem = spec_unreadable(root, spec, allow_missing)
    if problem:
        raise ValueError(problem)


def match_reading(clauses: Sequence[Clause], reading: Reading) -> list:
    """`anchor_matches` for these clauses' anchors."""
    return anchor_matches([(c.anchor.headings, c.anchor.hash) for c in clauses], reading)


def match_clauses(root: Path, spec: str, clauses: Sequence[Clause]) -> list:
    """`match_reading` against the spec's file. Raises OSError or UnicodeDecodeError."""
    return match_reading(clauses, read_spec((root / spec).read_text(encoding="utf-8")))


def anchor_states(anchors: list[tuple[tuple[str, ...], str]], reading: Reading) -> list[str]:
    """For each (headings, hash) anchor, whether the spec still says what it said, in the same order."""
    return [state for state, _ in anchor_matches(anchors, reading)]


def anchor_matches(
    anchors: list[tuple[tuple[str, ...], str]], reading: Reading
) -> list[tuple[str, ProposedClause | None]]:
    """For each anchor, its state and the block of the spec it now stands for."""
    unmatched = list(reading.clauses)
    states = [ORPHANED] * len(anchors)
    blocks_taken: list[ProposedClause | None] = [None] * len(anchors)

    def take(index: int, state: str, wanted) -> None:
        found = next((clause for clause in unmatched if wanted(clause)), None)
        if found is not None:
            states[index] = state
            blocks_taken[index] = found
            unmatched.remove(found)

    for index, (headings, digest) in enumerate(anchors):
        take(index, MATCHED, lambda c: c.hash == digest and c.headings == headings)
    # The same text under other headings: a heading can change what a sentence means.
    for index, (_, digest) in enumerate(anchors):
        if states[index] == ORPHANED:
            take(index, SOURCE_CHANGED, lambda c: c.hash == digest)
    # One anchor and one block left under the same headings: the text changed.
    left = [headings for (headings, _), state in zip(anchors, states) if state == ORPHANED]
    for index, (headings, _) in enumerate(anchors):
        blocks = [clause for clause in unmatched if clause.headings == headings]
        if states[index] == ORPHANED and left.count(headings) == 1 and len(blocks) == 1:
            take(index, SOURCE_CHANGED, lambda c: c.headings == headings)
    return list(zip(states, blocks_taken))


def read_spec(markdown: str) -> Reading:
    """Propose one clause for each list item and each paragraph outside a list."""
    # Only these end a line in Markdown; str.splitlines would also split on U+2028 and others.
    text = markdown.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    front_matter_lines = _count_front_matter_lines(lines)
    body = "\n".join(lines[front_matter_lines:])

    walker = _Walker(line_offset=front_matter_lines)
    if front_matter_lines:
        walker.skipped.append(SkippedBlock("front matter", 1))
    tokens = MarkdownIt("commonmark").enable("table").parse(body)
    walker.walk(SyntaxTreeNode(tokens))
    # Anything the parser consumed without a node, such as a link definition, is still listed.
    for number, line in enumerate(lines[front_matter_lines:], start=front_matter_lines + 1):
        if line.strip() and number not in walker.read_lines:
            walker.skipped.append(SkippedBlock("unread line", number))
    skipped = sorted(walker.skipped, key=lambda block: block.line)
    return Reading(tuple(walker.clauses), tuple(skipped))


def _count_front_matter_lines(lines: list[str]) -> int:
    """Front matter is a fenced block at the top that holds a YAML mapping, not any two dividers."""
    if not lines or lines[0].rstrip() != FRONT_MATTER_OPEN:
        return 0
    for index, line in enumerate(lines[1:], start=1):
        if line.rstrip() not in FRONT_MATTER_CLOSE:
            continue
        try:
            document = YAML(typ="base", pure=True).load("\n".join(lines[1:index]))
        except YAMLError:
            return 0
        return index + 1 if isinstance(document, dict) else 0
    return 0


class _Walker:
    def __init__(self, line_offset: int):
        self.line_offset = line_offset
        self.headings: list[tuple[int, str]] = []  # (level, text), outermost first
        self.clauses: list[ProposedClause] = []
        self.skipped: list[SkippedBlock] = []
        self.read_lines: set[int] = set()  # lines that belong to some block

    def walk(self, node: SyntaxTreeNode, context: tuple[str, ...] = ()) -> None:
        lead_in: tuple[str, ...] = ()
        for child in node.children:
            if child.type == "paragraph":
                self._visit(child, context)
                lead_in = _lead_in(child)
            elif child.type in ("bullet_list", "ordered_list"):
                self._visit(child, context + lead_in)
            else:
                self._visit(child, context)
                lead_in = _lead_in_after(child, lead_in)

    def _visit(self, node: SyntaxTreeNode, context: tuple[str, ...]) -> None:
        if node.type in ("heading", "paragraph", "hr", *SKIPPED_KINDS):
            first, end = node.map
            self.read_lines.update(range(self.line_offset + first + 1, self.line_offset + end + 1))
        elif node.type == "list_item":
            self.read_lines.add(self._line_of(node))

        if node.type == "heading":
            self._enter_heading(node)
            self.skipped.append(SkippedBlock("heading", self._line_of(node)))
        elif node.type == "paragraph":
            self._add_clause([node], context)
        elif node.type == "list_item":
            self._visit_list_item(node, context)
        elif node.type in SKIPPED_KINDS:
            self.skipped.append(SkippedBlock(SKIPPED_KINDS[node.type], self._line_of(node)))
        else:
            self.walk(node, context)

    def _visit_list_item(self, item: SyntaxTreeNode, context: tuple[str, ...]) -> None:
        """The item's own paragraphs make one clause; nested lists and other blocks are visited after."""
        paragraphs = [child for child in item.children if child.type == "paragraph"]
        under_item = context
        if paragraphs:
            self._add_clause(paragraphs, context)
            under_item = (*context, self.clauses[-1].text)
        for paragraph in paragraphs:
            first, end = paragraph.map
            self.read_lines.update(range(self.line_offset + first + 1, self.line_offset + end + 1))
        for child in item.children:
            if child.type != "paragraph":
                self._visit(child, under_item)

    def _enter_heading(self, node: SyntaxTreeNode) -> None:
        level = int(node.tag.removeprefix("h"))
        while self.headings and self.headings[-1][0] >= level:
            self.headings.pop()
        self.headings.append((level, _inline_text(node)))

    def _add_clause(self, paragraphs: list[SyntaxTreeNode], context: tuple[str, ...]) -> None:
        text = "\n\n".join(_inline_text(paragraph) for paragraph in paragraphs)
        # A changed rule above a condition changes what the condition means.
        normalized = "\0".join(" ".join(part.split()) for part in (*context, text))
        self.clauses.append(
            ProposedClause(
                headings=tuple(heading for _, heading in self.headings),
                text=text,
                line=self._line_of(paragraphs[0]),
                hash=hashlib.sha256(normalized.encode()).hexdigest(),
                context=context,
            )
        )

    def _line_of(self, node: SyntaxTreeNode) -> int:
        first_line, _ = node.map
        return self.line_offset + first_line + 1


def _lead_in_after(node: SyntaxTreeNode, lead_in: tuple[str, ...]) -> tuple[str, ...]:
    """A comment or a change of list marker does not end what a lead-in introduces."""
    if node.type in ("html_block", "fence", "code_block", "table"):
        return lead_in
    return ()


def _lead_in(paragraph: SyntaxTreeNode) -> tuple[str, ...]:
    """A paragraph ending in a colon introduces the lists that follow it."""
    text = _inline_text(paragraph)
    # The colon may sit inside emphasis, as in **Refused when:**
    visible = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    if not visible.rstrip().rstrip("*_`").endswith(":"):
        return ()
    return (text,)


def _inline_text(node: SyntaxTreeNode) -> str:
    return "".join(child.content for child in node.children if child.type == "inline")
