"""The lines a language kit speaks with the core: one request line per case, and one reply line per case.

A process that dies takes its whole batch with it, so every case in that batch is a crash. A case that gets
no reply at all is missing, which is never a pass.

What every kit's adapter keeps to:

- Only replies reach the reply channel. What the project's code prints is dropped.
- A `cannot_start` reply, to any request, means the whole batch did not start. An adapter may stop there or
  repeat it for the other requests.
- An input whose type tag the adapter does not know is refused.
- A returned text goes back under its declared type. The core judges whether it is a decimal or a date.
"""

import json
from collections.abc import Mapping, Sequence

from spec_ledger.spec.values import ValueType

CRASH = "crash"
MISSING = "missing"


def request_line(
    case_id: str, call: str, inputs: dict, outputs: Mapping[str, ValueType] | None = None
) -> str:
    """The one-line request for a case: its id, the function to call, the encoded inputs and, when given, the
    declared type of each output. A kit that returns plain values (TypeScript) needs the declared types to tag
    what it returns; the Python kit ignores them."""
    request = {"id": case_id, "call": call, "inputs": inputs}
    if outputs is not None:
        request["outputs"] = output_descriptors(outputs)
    return json.dumps(request)


def output_descriptors(outputs: Mapping[str, ValueType]) -> dict:
    """Each declared output as a JSON type descriptor: its type name, and for list, optional and record the
    parts it is made of."""
    return {name: _descriptor(value_type) for name, value_type in outputs.items()}


def _descriptor(value_type: ValueType) -> dict:
    described: dict = {"type": value_type.name}
    if value_type.name == "list":
        described["items"] = _descriptor(value_type.item_type)
    elif value_type.name == "optional":
        described["of"] = _descriptor(value_type.inner_type)
    elif value_type.name == "record":
        described["fields"] = {name: _descriptor(part) for name, part in value_type.fields.items()}
    elif value_type.name == "enum":
        described["values"] = list(value_type.values)
    return described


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
