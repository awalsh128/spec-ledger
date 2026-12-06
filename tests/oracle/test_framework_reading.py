"""Q-340 to Q-343: reading Spec Kit and OpenSpec files into clauses.

The rules are content-based and always on (Q-340): each fires only on a marker those tools write, so a Kiro or
plain-Markdown file reads exactly as before. A `[NEEDS CLARIFICATION]` marker flags its clause and changes no
status (Q-341). An OpenSpec scenario is one clause, anchored to its requirement statement (Q-342, D-55).

The fixtures are real project output, pinned in tests/fixtures/specs. The template lines quoted below are from
github/spec-kit `templates/spec-template.md` at 756d63212987152564ed0a52ddfd7f8e9b504e09 (MIT).
"""

import hashlib
import tomllib
from pathlib import Path

import pytest

from spec_ledger.spec.reader import read_spec

SPECS_DIR = Path(__file__).parent.parent / "fixtures" / "specs"
NEW_SKIPPED_KINDS = {"metadata", "story note", "template line"}


def fixture_text(name: str) -> str:
    return (SPECS_DIR / name / "spec.md").read_text(encoding="utf-8")


def fixtures_of(*frameworks: str) -> list[str]:
    return sorted(
        path.parent.name
        for path in SPECS_DIR.glob("*/SOURCE.toml")
        if tomllib.loads(path.read_text(encoding="utf-8"))["framework"] in frameworks
    )


def anchors_digest(text: str) -> str:
    """One value for every clause's headings and hash, in order: equal digests mean equal anchors."""
    clauses = read_spec(text).clauses
    return hashlib.sha256("\n".join("\0".join((*c.headings, c.hash)) for c in clauses).encode()).hexdigest()


# --- Files the new rules must leave alone ---

# Taken with the reader before these rules (main at 848a038).
EXISTING_ANCHORS = {
    "devanshjoshi2804-sanctioned": (78, "76d66666f9f80f0f0f4d44ec33029d8e3a2640bfe12d723da55018b4e4154496"),
    "ibrahim-alhindi-smart-downloads-organizer": (64, "01e75bf2bc0f9baa43e4b17732224e9cdfc4fdd63110179b3a2bd76b2273dd6a"),
    "jlhpacheco-kiroween-skeleton-crew": (45, "d1b3b80681922e18172c9c16eed712ce9ce2604bf1a9d9696bf7c919dcad14eb"),
    "nanpuhaha-board-games": (60, "281e7a82c6180a7046301b80b2b800683be0230d72adae771f3d5296465dd523"),
}


@pytest.mark.parametrize("name", sorted(EXISTING_ANCHORS))
def test_read_spec_existing_fixture_keeps_every_clause_anchor(name):
    clauses, digest = EXISTING_ANCHORS[name]
    text = fixture_text(name)

    reading = read_spec(text)

    assert (len(reading.clauses), anchors_digest(text)) == (clauses, digest)


@pytest.mark.parametrize("name", fixtures_of("Kiro", "Markdown"))
def test_read_spec_kiro_or_markdown_file_matches_no_framework_rule(name):
    reading = read_spec(fixture_text(name))

    assert not {block.kind for block in reading.skipped} & NEW_SKIPPED_KINDS
    assert all(clause.needs_clarification == () for clause in reading.clauses)


def test_read_spec_bold_label_other_than_acceptance_scenarios_stays_a_clause():
    text = "**Preconditions**:\n\n- the cart is not empty\n"

    reading = read_spec(text)

    assert [clause.text for clause in reading.clauses] == ["**Preconditions**:", "the cart is not empty"]


# --- Spec Kit ---


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        pytest.param(
            "**Feature Branch**: `006-x`\n\n**Created**: 2026-05-16\n\n**Status**: Draft\n\n**Input**: User description: \"x\"\n",
            [1, 3, 5, 7],
            id="one-paragraph-each",
        ),
        pytest.param(
            "**Feature Branch**: `002-x`  \n**Created**: February 5, 2026  \n**Status**: Draft  \n**Input**: User description: \"x\"\n",
            [1],
            id="hard-breaks",
        ),
    ],
)
def test_read_spec_spec_kit_header_is_skipped_as_metadata(text, lines):
    reading = read_spec(text)

    assert reading.clauses == ()
    assert [(block.kind, block.line) for block in reading.skipped] == [("metadata", line) for line in lines]


def test_read_spec_header_paragraph_with_another_key_stays_a_clause():
    text = "**Status**: Draft  \n**Owner**: the payments team\n"

    reading = read_spec(text)

    assert len(reading.clauses) == 1


@pytest.mark.parametrize("label", ["Why this priority", "Independent Test", "Independent test"])
def test_read_spec_story_note_is_skipped_and_listed(label):
    text = f"### User Story 1 - Pay (Priority: P1)\n\nA shopper pays.\n\n**{label}**: it is the core of the feature.\n"

    reading = read_spec(text)

    assert [clause.text for clause in reading.clauses] == ["A shopper pays."]
    assert ("story note", 5) in [(block.kind, block.line) for block in reading.skipped]


@pytest.mark.parametrize("label", ["**Acceptance Scenarios**:", "**Acceptance scenarios**:"])
def test_read_spec_acceptance_scenarios_label_is_context_not_a_clause(label):
    scenario = "**Given** a paid order, **When** a refund is asked, **Then** it is paid back."
    text = f"{label}\n\n1. {scenario}\n"

    reading = read_spec(text)

    assert [(clause.text, clause.context) for clause in reading.clauses] == [(scenario, (label,))]


@pytest.mark.parametrize(
    "line",
    [
        "[Describe this user journey in plain language]",
        "[Add more user stories as needed, each with an assigned priority]",
        "*Example of marking unclear requirements:*",
        "- **FR-001**: System MUST [specific capability, e.g., \"allow users to create accounts\"]",
        "- **FR-006**: System MUST authenticate users via [NEEDS CLARIFICATION: auth method not specified - email/password, SSO, OAuth?]",
        "- **[Entity 1]**: [What it represents, key attributes without implementation]",
        "- What happens when [boundary condition]?",
    ],
)
def test_read_spec_unfilled_template_line_is_skipped_and_listed(line):
    reading = read_spec(line + "\n")

    assert reading.clauses == ()
    assert [(block.kind, block.line) for block in reading.skipped] == [("template line", 1)]


def test_read_spec_filled_template_line_stays_a_clause():
    text = "- **FR-001**: System MUST allow users to create accounts\n"

    reading = read_spec(text)

    assert [clause.text for clause in reading.clauses] == ["**FR-001**: System MUST allow users to create accounts"]


def test_read_spec_needs_clarification_marker_flags_its_clause():
    text = "- **FR-007**: System MUST retain data for [NEEDS CLARIFICATION: retention period not specified]\n"

    reading = read_spec(text)

    assert reading.clauses[0].needs_clarification == ("retention period not specified",)
    assert "[NEEDS CLARIFICATION:" in reading.clauses[0].text


def test_read_spec_needs_clarification_marker_does_not_change_the_clause_hash_rule():
    marked = "Data is kept for [NEEDS CLARIFICATION: how long?].\n"

    reading = read_spec(marked)

    expected = hashlib.sha256(" ".join(marked.split()).encode()).hexdigest()
    assert reading.clauses[0].hash == expected


def test_read_spec_clause_without_a_marker_has_no_clarification():
    reading = read_spec("Data is kept for 30 days.\n")

    assert reading.clauses[0].needs_clarification == ()


def test_read_spec_marker_wrapped_across_lines_is_read_whole():
    reading = read_spec(fixture_text("loop3d-loopstructural"))

    flagged = [clause for clause in reading.clauses if clause.needs_clarification]
    assert [clause.needs_clarification for clause in flagged] == [
        ("the plan checks if the send message can carry the settings; the user-visible result is the same",)
    ]
    assert flagged[0].line == 213


# --- OpenSpec ---

OPENSPEC = """\
### Requirement: Item Count Limiting
The `extract` command SHALL cap the number of
emitted items.

#### Scenario: Limiting emitted items
- **WHEN** a user runs `extract <url> --limit 5`
- **THEN** exactly the first five items are rendered
"""
REQUIREMENT = "The `extract` command SHALL cap the number of\nemitted items."


def test_read_spec_openspec_scenario_is_one_clause_under_its_requirement():
    reading = read_spec(OPENSPEC)

    assert [(clause.text, clause.line, clause.context) for clause in reading.clauses] == [
        (REQUIREMENT, 2, ()),
        ("**WHEN** a user runs `extract <url> --limit 5`\n**THEN** exactly the first five items are rendered", 6, (REQUIREMENT,)),
    ]
    assert reading.clauses[1].headings == ("Requirement: Item Count Limiting", "Scenario: Limiting emitted items")


@pytest.mark.parametrize(
    ("edit", "same"),
    [
        pytest.param(lambda text: text.replace("cap the number of\nemitted", "cap the number\nof emitted"), True, id="rewrapped"),
        pytest.param(lambda text: text.replace("SHALL cap", "SHALL NOT cap"), False, id="statement-changed"),
    ],
)
def test_read_spec_openspec_scenario_hash_follows_its_requirement_statement(edit, same):
    original = read_spec(OPENSPEC).clauses[-1]

    edited = read_spec(edit(OPENSPEC)).clauses[-1]

    assert edited.text == original.text
    assert (edited.hash == original.hash) is same


@pytest.mark.parametrize(
    "items",
    [
        pytest.param("- **GIVEN** a cache\n- **WHEN** it is cleared\n- **THEN** it is empty\n- **AND** a summary is shown\n", id="bold"),
        pytest.param("- GIVEN a cache\n- WHEN it is cleared\n- THEN it is empty\n- BUT the config stays\n", id="plain"),
    ],
)
def test_read_spec_openspec_scenario_keywords_join_into_one_clause(items):
    text = "#### Scenario: Clearing\n" + items

    reading = read_spec(text)

    assert len(reading.clauses) == 1


def test_read_spec_scenario_list_with_a_bullet_that_is_not_a_step_stays_one_clause_per_bullet():
    text = "#### Scenario: Clearing\n- **WHEN** the cache is cleared\n- a note for the reader\n"

    reading = read_spec(text)

    assert len(reading.clauses) == 2


def test_read_spec_step_list_outside_a_scenario_heading_stays_one_clause_per_bullet():
    text = "#### Clearing\n- **WHEN** the cache is cleared\n- **THEN** it is empty\n"

    reading = read_spec(text)

    assert len(reading.clauses) == 2


# --- Counts on real output ---

# By hand from the rules above: md-fetch 50 - 4 header - 4 story notes - 2 labels; mdify 47 - 1 header -
# 6 story notes - 3 labels - 1 template line; LoopStructural 144 - 14 story notes - 7 labels; newsworker 21 requirements and
# scenarios + Purpose; undatum 35 requirements and scenarios + Purpose.
FRAMEWORK_CLAUSES = {
    "stn1slv-md-fetch": 40,
    "tiroq-mdify": 36,
    "loop3d-loopstructural": 123,
    "ivbeg-newsworker": 22,
    "datenoio-undatum": 36,
}


@pytest.mark.parametrize("name", sorted(FRAMEWORK_CLAUSES))
def test_read_spec_framework_fixture_gives_its_clause_count(name):
    reading = read_spec(fixture_text(name))

    assert len(reading.clauses) == FRAMEWORK_CLAUSES[name]


@pytest.mark.parametrize("name", fixtures_of("Spec Kit"))
def test_read_spec_spec_kit_fixture_keeps_every_requirement_and_criterion(name):
    text = fixture_text(name)

    reading = read_spec(text)

    ids = {word for clause in reading.clauses for word in clause.text.split() if word.startswith(("**FR-", "**SC-"))}
    written = {line.lstrip("- ").split()[0] for line in text.splitlines() if line.lstrip("- ").startswith(("**FR-", "**SC-"))}
    assert written and ids == written


@pytest.mark.parametrize("name", fixtures_of("OpenSpec"))
def test_read_spec_openspec_fixture_gives_one_clause_per_requirement_and_scenario(name):
    text = fixture_text(name)

    reading = read_spec(text)

    blocks = sum(line.startswith(("### Requirement:", "#### Scenario:")) for line in text.splitlines())
    assert len(reading.clauses) == blocks + 1  # and the Purpose paragraph
