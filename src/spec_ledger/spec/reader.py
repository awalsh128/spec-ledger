"""Read a Markdown spec into proposed clauses. Deterministic, and it never writes the file."""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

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

# Content rules for Spec Kit and OpenSpec files (Q-340). Each fires only on a marker those tools write, so a
# Kiro or plain-Markdown file reads as it always has.
SPEC_KIT_HEADER_LINE = re.compile(r"\*\*(Feature Branch|Created|Status|Input)\*\*:")
SPEC_KIT_STORY_NOTE = re.compile(r"\*\*(Why this priority|Independent Test)\*\*:", re.IGNORECASE)
SPEC_KIT_SCENARIOS_LABEL = re.compile(r"\*\*Acceptance Scenarios(\*\*:|:\*\*)", re.IGNORECASE)
NEEDS_CLARIFICATION = re.compile(r"\[NEEDS CLARIFICATION:?(.*?)\]", re.DOTALL)
OPENSPEC_STEP = re.compile(r"(\*\*)?(GIVEN|WHEN|THEN|AND|BUT)\b")
OPENSPEC_SCENARIO = "Scenario:"
OPENSPEC_REQUIREMENT = "Requirement:"
# The whitespace-normalized text of each block of the official Spec Kit template, hashed: an unfilled line
# left in a spec is not a rule. From github/spec-kit templates/spec-template.md at 756d632 (MIT), less
# "**Status**: Draft" and "**Acceptance Scenarios**:", which the header and label rules cover.
SPEC_KIT_TEMPLATE_LINES = frozenset(
    {
        "27f31d6c845477ffb58aad0feb089ec02710447b987967a79d2db7de6816524f",
        "d7dbf1bff81a4f51f1f47fa72d8f890d8432efaba37148a2700f3c381ca83c67",
        "8e2dffc9ef528d7adf3e002aa046f3a7a46890310862c4475e062597be713874",
        "2751693d7c14cddf9300f8ef045d0d386c147a02058cc40bcd0929b04b7148ad",
        "fae10fe2cae0153ea7761c5e4273b31fb2cfcf767bd3e467e009e3bd0cf46a22",
        "043a8752c57a52f21fe8e9c821833ede154a6a624a3ad3ebf3622e1cbf006d31",
        "752df096eb85a3e213038a6d01a61dd58dea88b3841b56dc84dc75b34404e82f",
        "2c73115dd6cfa389d8974b0da53e7063e44314050e16e2ec4d10505b2a63a0d1",
        "f9914250931f27a9a1fe74b35c09769b82738d76b3806c41f171347304c87b73",
        "b0d5a7f0b80c4a8ad2f410f1682d90a4b1321a3671f7bdadefceaffa5556e09c",
        "fe72c79e23434cfd336fe6a4c589b4c991fe737d7e0279e34e31f591cef69258",
        "176cf23ff88a1a5c38353fc142ea48a39582a63748ae7304355ec54706c3bd0f",
        "785dc19d8f10db40817219ecdc1c4691b6fab0bc503725ae8364d613bd65e78a",
        "6b209a46abe5622caa77cc085807141b83c48acaaf8671daf1bb274dc4d9d63b",
        "10f12daec91cc6ff6f61726212b2d63b3e648079df04e2f352b68fc6445d8ba8",
        "4d93875ffb0539ad1fa5b7d275ec17b4b869cfa666834dd0fd2224d10b9f7025",
        "8f3d041c2afde393c49803ada74bbdfd5928b913815c98d03fc9c508863f1ac5",
        "48e4b9f9ef501d3547ec2d6d9c8e0971e9cbfa6705cc0b9238d2efd9204df6fd",
        "9bc83d3ce39d4da61009efebda237a7cf08a55a3df4207107fa740404b79dd11",
        "42078b2dd862b89f83c1162cc5b666e2bb4203bfec6ceb2696280feaeae0f2a7",
        "5f05f7b7f0868a3196a7321171061e39eebb2cd43b8a06cb43eef32beaa14742",
        "c82986ecadf6745e8eedbc36af093129036168876c31f90c24f2b3028db76e38",
        "d02c01e78e0b5500b275ac433ce79470b1f222fb8da34309cf187b9af0857ca3",
        "d4eb242c624cc5b59c6b8c0dcf2ae91d21c6e944da2d518d7fb1d1717cb15fc0",
        "043b1d0319dc1ce9d4e77325d7f445d2102e4c87f5489986780d8ad3a6f529a1",
        "73ad0a1f95c347b62dddb9291677b817f4bf64bee968cfbeb57478e1d176fd9b",
        "680ef1e7a1b9a0cb9c3f8ea7527a210f609b65c877e572f0b72e9829d0adf3b8",
        "c0906e9f43d0a65dcb26b4963e5f0725bcba233d01aaf63e98e3a014775d326c",
        "383ec90cb6bdcbb0b5c603f025b351a0340298e8f1284cf54d48c43d2e27722d",
    }
)


@dataclass(frozen=True)
class ProposedClause:
    """A block of a spec that could become a clause."""

    headings: tuple[str, ...]
    text: str
    line: int
    hash: str  # of the context and text, with whitespace normalized (Q-143)
    # The lead-in and parent items a sub-item belongs under, outermost first.
    context: tuple[str, ...] = ()
    # The text of each [NEEDS CLARIFICATION: ...] marker, whitespace-normalized (Q-341). It flags the clause
    # and changes no status.
    needs_clarification: tuple[str, ...] = ()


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


@dataclass(frozen=True)
class ClauseEdit:
    """How an unsaved edit would change one clause's anchor state. `line` is the 1-based line in the edited
    text of the block the clause would stand for; None when it would stand for none."""

    clause: str
    saved: str
    edited: str
    line: int | None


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
    return anchor_matches(
        [(c.anchor.headings, c.anchor.hash) for c in clauses],
        reading,
    )


def match_clauses(root: Path, spec: str, clauses: Sequence[Clause]) -> list:
    """`match_reading` against the spec's file. Raises OSError or UnicodeDecodeError."""
    return match_reading(clauses, read_spec((root / spec).read_text(encoding="utf-8")))


def edit_changes(clauses: Sequence[Clause], saved: str, edited: str) -> tuple[ClauseEdit, ...]:
    """The clauses whose anchor state differs between the spec as saved and as edited, in ledger order. It
    uses the same matching a report makes once the edit is saved, so an editor can warn while typing."""
    before = match_reading(clauses, read_spec(saved))
    after = match_reading(clauses, read_spec(edited))
    changes = []
    for clause, (saved_state, _), (edited_state, block) in zip(clauses, before, after, strict=True):
        if saved_state == edited_state:
            continue
        changes.append(ClauseEdit(clause.id, saved_state, edited_state, block.line if block else None))
    return tuple(changes)


def anchor_states(anchors: list[tuple[tuple[str, ...], str]], reading: Reading) -> list[str]:
    """For each (headings, hash) anchor, whether the spec still says what it said, in the same order."""
    return [state for state, _ in anchor_matches(anchors, reading)]


def anchor_matches(
    anchors: list[tuple[tuple[str, ...], str]],
    reading: Reading,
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
        take(index, MATCHED, lambda c, d=digest, h=headings: c.hash == d and c.headings == h)
    # The same text under other headings: a heading can change what a sentence means.
    for index, (_, digest) in enumerate(anchors):
        if states[index] == ORPHANED:
            take(index, SOURCE_CHANGED, lambda c, d=digest: c.hash == d)
    # One anchor and one block left under the same headings: the text changed.
    left = [headings for (headings, _), state in zip(anchors, states, strict=True) if state == ORPHANED]
    for index, (headings, _) in enumerate(anchors):
        blocks = [clause for clause in unmatched if clause.headings == headings]
        if states[index] == ORPHANED and left.count(headings) == 1 and len(blocks) == 1:
            take(index, SOURCE_CHANGED, lambda c, h=headings: c.headings == h)
    return list(zip(states, blocks_taken, strict=True))


def _span(node: SyntaxTreeNode) -> tuple[int, int]:
    """The block's first line and the line after its last, counted from 0. Raises ValueError for a node
    with no source lines, which a block never is.
    """
    if node.map is None:
        raise ValueError(f"a {node.type} node has no source lines")
    return node.map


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
    for number, line in enumerate(
        lines[front_matter_lines:],
        start=front_matter_lines + 1,
    ):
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
        # The statement under the latest OpenSpec "Requirement:" heading, and that heading path (Q-342).
        self.requirement: tuple[tuple[str, ...], str] | None = None

    def walk(self, node: SyntaxTreeNode, context: tuple[str, ...] = ()) -> None:
        lead_in: tuple[str, ...] = ()
        for child in node.children:
            if child.type == "paragraph":
                self._visit(child, context)
                lead_in = _lead_in(child)
            elif child.type in ("bullet_list", "ordered_list"):
                if not self._add_scenario(child):
                    self._visit(child, context + lead_in)
            else:
                self._visit(child, context)
                lead_in = _lead_in_after(child, lead_in)

    def _visit(self, node: SyntaxTreeNode, context: tuple[str, ...]) -> None:
        if node.type in ("heading", "paragraph", "hr", *SKIPPED_KINDS):
            first, end = _span(node)
            self.read_lines.update(
                range(self.line_offset + first + 1, self.line_offset + end + 1),
            )
        elif node.type == "list_item":
            self.read_lines.add(self._line_of(node))

        if node.type == "heading":
            self._enter_heading(node)
            self.skipped.append(SkippedBlock("heading", self._line_of(node)))
        elif node.type == "paragraph":
            self._add_block([node], context)
        elif node.type == "list_item":
            self._visit_list_item(node, context)
        elif node.type in SKIPPED_KINDS:
            self.skipped.append(
                SkippedBlock(SKIPPED_KINDS[node.type], self._line_of(node)),
            )
        else:
            self.walk(node, context)

    def _visit_list_item(self, item: SyntaxTreeNode, context: tuple[str, ...]) -> None:
        """The item's own paragraphs make one clause; nested lists and other blocks are visited after."""
        paragraphs = [child for child in item.children if child.type == "paragraph"]
        under_item = context
        if paragraphs and self._add_block(paragraphs, context):
            under_item = (*context, self.clauses[-1].text)
        for paragraph in paragraphs:
            first, end = _span(paragraph)
            self.read_lines.update(
                range(self.line_offset + first + 1, self.line_offset + end + 1),
            )
        for child in item.children:
            if child.type != "paragraph":
                self._visit(child, under_item)

    def _enter_heading(self, node: SyntaxTreeNode) -> None:
        level = int(node.tag.removeprefix("h"))
        while self.headings and self.headings[-1][0] >= level:
            self.headings.pop()
        self.headings.append((level, _inline_text(node)))

    def _add_block(self, paragraphs: list[SyntaxTreeNode], context: tuple[str, ...]) -> bool:
        """Propose the paragraphs as a clause unless a framework rule says they are not one; True if
        proposed."""
        text = "\n\n".join(_inline_text(paragraph) for paragraph in paragraphs)
        kind = _not_a_clause(text)
        if kind:
            self.skipped.append(SkippedBlock(kind, self._line_of(paragraphs[0])))
            return False
        self._add_clause(text, paragraphs, context)
        if self.headings and self.headings[-1][1].startswith(OPENSPEC_REQUIREMENT):
            path = tuple(heading for _, heading in self.headings)
            if self.requirement is None or self.requirement[0] != path:
                self.requirement = (path, text)
        return True

    def _add_scenario(self, node: SyntaxTreeNode) -> bool:
        """An OpenSpec scenario's GIVEN/WHEN/THEN list is one clause under its requirement; False if not
        one."""
        if not self.headings or not self.headings[-1][1].startswith(OPENSPEC_SCENARIO):
            return False
        found = [_only_paragraph(item) for item in node.children]
        steps = [step for step in found if step is not None]
        if (
            not steps
            or len(steps) != len(found)
            or any(not OPENSPEC_STEP.match(_inline_text(s)) for s in steps)
        ):
            return False
        for step in steps:
            first, end = _span(step)
            self.read_lines.update(range(self.line_offset + first + 1, self.line_offset + end + 1))
        path = tuple(heading for _, heading in self.headings)
        context: tuple[str, ...] = ()
        if self.requirement is not None and path[: len(self.requirement[0])] == self.requirement[0]:
            context = (self.requirement[1],)
        self._add_clause("\n".join(_inline_text(step) for step in steps), steps, context)
        return True

    def _add_clause(self, text: str, paragraphs: list[SyntaxTreeNode], context: tuple[str, ...]) -> None:
        # A changed rule above a condition changes what the condition means.
        normalized = "\0".join(" ".join(part.split()) for part in (*context, text))
        self.clauses.append(
            ProposedClause(
                headings=tuple(heading for _, heading in self.headings),
                text=text,
                line=self._line_of(paragraphs[0]),
                hash=hashlib.sha256(normalized.encode()).hexdigest(),
                context=context,
                needs_clarification=tuple(
                    " ".join(marker.split())
                    for paragraph in paragraphs
                    for marker in _prose_markers(paragraph)
                ),
            )
        )

    def _line_of(self, node: SyntaxTreeNode) -> int:
        first_line, _ = _span(node)
        return self.line_offset + first_line + 1


def _not_a_clause(text: str) -> str | None:
    """The skipped-block kind for text a Spec Kit rule says is not a rule, or None for a clause."""
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if lines and all(SPEC_KIT_HEADER_LINE.match(line) for line in lines):
        return "metadata"
    if SPEC_KIT_STORY_NOTE.match(text):
        return "story note"
    if SPEC_KIT_SCENARIOS_LABEL.fullmatch(text.strip()):
        return "label"
    if hashlib.sha256(" ".join(text.split()).encode()).hexdigest() in SPEC_KIT_TEMPLATE_LINES:
        return "template line"
    return None


def _only_paragraph(item: SyntaxTreeNode) -> SyntaxTreeNode | None:
    """The list item's one paragraph, or None when it holds anything else."""
    if len(item.children) != 1 or item.children[0].type != "paragraph":
        return None
    return item.children[0]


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


def _prose_markers(paragraph: SyntaxTreeNode) -> list[str]:
    """The text of each [NEEDS CLARIFICATION] marker in the paragraph's prose (Q-372).

    A marker that opens inside an inline code span quotes the marker rather than leaving a question open, so
    it is left out. The text is rebuilt from markdown-it's inline tokens, which say where each code span is;
    a prose marker may still hold a code span, so a match is dropped only when it opens inside one.
    """
    pieces: list[str] = []
    code_spans: list[range] = []
    length = 0
    tokens = [
        token
        for node in paragraph.children
        if node.type == "inline" and node.token is not None  # an inline node always holds its token
        for token in node.token.children or []
    ]
    for token in tokens:
        if token.type in ("softbreak", "hardbreak"):
            piece = "\n"
        elif token.type == "code_inline":
            piece = f"{token.markup}{token.content}{token.markup}"
            code_spans.append(range(length, length + len(piece)))
        else:
            piece = token.content or token.markup
        pieces.append(piece)
        length += len(piece)
    prose = "".join(pieces)

    markers = []
    position = 0
    while found := NEEDS_CLARIFICATION.search(prose, position):
        if any(found.start() in span for span in code_spans):
            # Look again just past the quoted marker's opening, so a quote cannot swallow a later marker.
            position = found.start() + 1
            continue
        markers.append(found.group(1))
        position = found.end()
    return markers


def _inline_text(node: SyntaxTreeNode) -> str:
    return "".join(child.content for child in node.children if child.type == "inline")
