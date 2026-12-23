"""`spec-ledger search` with a fake sampler instead of an agent CLI, so the demos need no model or sign-in.

Usage: uv run python demo/fake_search.py COPY

COPY is a folder that demo/run.py made; the candidates fit no other project, so any other is refused. The fake
alternates two candidates written for that demo, each following one reading of its spec:

- shipping: free from 100 up, or only above 100. They disagree at total=100.
- kiro: after the grace period, 25 cents for every day late, or only for the days past the grace period.
- spec-kit: half fares rounded half up, or half to even. They disagree at odd adult fares such as 301.
- openspec: signed out from 15 idle minutes, or only after 15. They disagree at idle_minutes=15.
"""

import sys
from pathlib import Path

from demo_copy import demo_of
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


if len(sys.argv) != 2:
    sys.exit(__doc__)
demo = demo_of(Path(sys.argv[1]))
if demo is None:
    sys.exit(f"{sys.argv[1]} is not a copy made by demo/run.py, so nothing was searched.")
print("Scripted candidates stand in for the agent below: no session starts and nothing is sent.", flush=True)
candidates = CANDIDATES["shipping" if demo == "life" else demo]  # both use the shipping project
cli.AgentSampler = lambda choice: FakeSampler(candidates)
sys.exit(cli.main(["search", sys.argv[1], "--candidates", str(SESSIONS), "--yes"]))
