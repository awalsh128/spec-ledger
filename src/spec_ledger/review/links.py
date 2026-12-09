"""Addresses into the review page that other tools build, such as the editor's click-through to a clause.

Kept apart from the page itself so a reader, like the language server, can build them without importing
the page's writers.
"""

import re

# The line `spec-ledger review` prints first; an editor reads the page's address from it.
REVIEW_URL_PREFIX = "Review page: "

# Letters, digits and dots stay; any other character, underscores and hyphens included, becomes _<hex>_.
# Two different specs or clauses then never give the same anchor, and "--" only ever joins the two.
_UNSAFE = re.compile(r"[^A-Za-z0-9.]")


def clause_anchor(spec: str, clause: str) -> str:
    """The HTML id of the clause's section on the Ledger view, safe to use as a URL fragment unchanged."""
    return f"clause-{_safe(spec)}--{_safe(clause)}"


def _safe(text: str) -> str:
    return _UNSAFE.sub(lambda found: f"_{ord(found.group()):x}_", text)
