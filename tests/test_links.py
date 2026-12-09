"""Addresses into the review page."""

import re

import pytest

from spec_ledger.review.links import clause_anchor

# What an HTML id and a URL fragment both take without escaping.
SAFE = re.compile(r"[A-Za-z0-9._-]+")


@pytest.mark.parametrize("spec", ["pricing.md", "specs/001-fees/spec.md", "a b/ü.md"])
def test_clause_anchor_any_spec_path_gives_an_id_safe_as_a_fragment(spec):
    anchor = clause_anchor(spec, "c1")

    assert SAFE.fullmatch(anchor)


def test_clause_anchor_plain_names_stay_readable():
    anchor = clause_anchor("pricing.md", "c1")

    assert anchor == "clause-pricing.md--c1"


def test_clause_anchor_paths_that_differ_only_in_escaped_characters_give_different_anchors():
    specs = ["a/b.md", "a_b.md", "a_2f_b.md", "a-b.md"]

    anchors = {clause_anchor(spec, "c1") for spec in specs}

    assert len(anchors) == len(specs)


def test_clause_anchor_hyphens_in_the_spec_or_clause_do_not_move_where_they_join():
    pairs = [("a.md--b", "c"), ("a.md", "b--c")]

    anchors = {clause_anchor(spec, clause) for spec, clause in pairs}

    assert len(anchors) == len(pairs)
