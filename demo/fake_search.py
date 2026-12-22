"""`spec-ledger search` with a fake sampler instead of Claude Code, so the demos need no model or sign-in.

Usage: uv run python demo/fake_search.py <project> [shipping|kiro|spec-kit|openspec]

The fake alternates two candidates written for the named demo (default `shipping`, the one in
demo/project), each following one reading of its spec:

- shipping: free from 100 up, or only above 100. They disagree at total=100.
- kiro: after the grace period, 25 cents for every day late, or only for the days past the grace period.
- spec-kit: half fares rounded half up, or half to even. They disagree at odd adult fares such as 301.
- openspec: signed out from 15 idle minutes, or only after 15. They disagree at idle_minutes=15.

Run against any other project it gives nonsense candidates.
"""

import sys

from spec_ledger import cli
from spec_ledger.ambiguity.sampler import Sample

CANDIDATES = {
    "shipping": (
        "def fee(total):\n    return 0 if total > 100 else 5\n",
        "def fee(total):\n    return 0 if total >= 100 else 5\n",
    ),
    "kiro": (
        "def late_fee(days_late):\n    return 0 if days_late <= 2 else min(25 * days_late, 500)\n",
        "def late_fee(days_late):\n    return 0 if days_late <= 2 else min(25 * (days_late - 2), 500)\n",
    ),
    "spec-kit": (
        "def fare(adult_fare, age):\n    return adult_fare if age >= 12 else (adult_fare + 1) // 2\n",
        "def fare(adult_fare, age):\n    return adult_fare if age >= 12 else round(adult_fare / 2)\n",
    ),
    "openspec": (
        "def signed_out(idle_minutes):\n    return idle_minutes > 15\n",
        "def signed_out(idle_minutes):\n    return idle_minutes >= 15\n",
    ),
}
SESSIONS = 4


class FakeSampler:
    identity = "fake"

    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = 0

    def sample(self, prompt):
        source = self.candidates[self.calls % len(self.candidates)]
        self.calls += 1
        return Sample(f"```python\n{source}```\n")


if len(sys.argv) not in (2, 3) or (len(sys.argv) == 3 and sys.argv[2] not in CANDIDATES):
    sys.exit(__doc__)
demo = sys.argv[2] if len(sys.argv) == 3 else "shipping"
cli.AgentSampler = lambda choice: FakeSampler(CANDIDATES[demo])
sys.exit(cli.main(["search", sys.argv[1], "--candidates", str(SESSIONS), "--yes"]))
