"""`spec-ledger search` with a fake sampler instead of Claude Code, so the demo needs no model or sign-in.

Usage: uv run python demo/fake_search.py <project>

The fake alternates two candidates for demo/project: one that ships free from 100 up, and one that
ships free only above 100. They disagree at total=100, which is the question the demo then shows.
Run against any other project it gives nonsense candidates.
"""

import sys

from spec_ledger import cli
from spec_ledger.ambiguity.sampler import Sample

CANDIDATES = (
    "def fee(total):\n    return 0 if total > 100 else 5\n",
    "def fee(total):\n    return 0 if total >= 100 else 5\n",
)
SESSIONS = 4


class FakeSampler:
    identity = "fake"

    def __init__(self):
        self.calls = 0

    def sample(self, prompt):
        source = CANDIDATES[self.calls % len(CANDIDATES)]
        self.calls += 1
        return Sample(f"```python\n{source}```\n")


if len(sys.argv) != 2:
    sys.exit(__doc__)
cli.ClaudeSampler = FakeSampler
sys.exit(cli.main(["search", sys.argv[1], "--candidates", str(SESSIONS), "--yes"]))
