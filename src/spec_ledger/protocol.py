"""The lines a language kit speaks with the core: one request line per case, and one reply line per case.

A process that dies takes its whole batch with it, so every case in that batch is a crash. A case that gets
no reply at all is missing, which is never a pass.
"""

import json
from collections.abc import Sequence

CRASH = "crash"
MISSING = "missing"


def request_line(case_id: str, call: str, inputs: dict) -> str:
    """The one-line request for a case: exactly its id, the function to call and the encoded inputs."""
    return json.dumps({"id": case_id, "call": call, "inputs": inputs})


def replies_for_batch(case_ids: Sequence[str], lines: Sequence[str], failure: str | None) -> dict[str, dict]:
    """Each case's reply, keyed by case id. `failure` says why the process did not finish; when it is set,
    every case is a crash whatever the lines held. A line that is not JSON answers no case."""
    if failure is not None:
        return {case_id: {"id": case_id, "outcome": CRASH, "detail": failure} for case_id in case_ids}
    by_id = {}
    for line in lines:
        try:
            reply = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(reply, dict) and isinstance(reply.get("id"), str):
            by_id[reply["id"]] = reply
    return {case_id: by_id.get(case_id, {"id": case_id, "outcome": MISSING}) for case_id in case_ids}
