"""Addresses into the review page that other tools build, such as the editor's click-through to a clause.

Kept apart from the page itself so a reader, like the language server, can build them without importing
the page's writers.
"""

import re

# Letters, digits, dots and hyphens stay; any other character, the underscore included, becomes _<hex>_,
# so two different spec paths never give the same anchor.
_UNSAFE = re.compile(r"[^A-Za-z0-9.-]")


def clause_anchor(spec: str, clause: str) -> str:
    """The HTML id of the clause's section on the Ledger view, safe to use as a URL fragment unchanged."""
    return f"clause-{_safe(spec)}--{_safe(clause)}"


def _safe(text: str) -> str:
    return _UNSAFE.sub(lambda found: f"_{ord(found.group()):x}_", text)
