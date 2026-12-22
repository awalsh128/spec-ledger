"""Evidence: what a check found, and the four keys that say what it was checked against (Q-11).

Evidence sits in the ignored state directory and is disposable.
"""

import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path

from dataclasses_json import DataClassJsonMixin, Undefined, config
from dataclasses_json.undefined import UndefinedParameterError
from ruamel.yaml import YAML, YAMLError

from spec_ledger.spec.ledger import Ledger
from spec_ledger.store import STATE_DIR, locked, replace_file, state_dir

ORACLE_VERSION = "2"  # raise it when the judge or a fixed run limit changes what can pass


# A stored record with a field this version does not know is damaged, not read past.
STRICT = config(undefined=Undefined.RAISE)["dataclasses_json"]


@dataclass(frozen=True)
class Keys(DataClassJsonMixin):
    """The four things a result was checked against. It is current only while all four are unchanged
    (Q-11).
    """

    dataclass_json_config = STRICT

    code_hash: str
    check_hash: str
    env_hash: str
    oracle_version: str
    # Of the compiled output the result ran on. Empty for a kit with no build step, and for evidence
    # recorded before this key existed.
    build_hash: str = ""

    def changed_since(self, earlier: "Keys") -> tuple[str, ...]:
        """The names, for a person, of the keys that differ from `earlier`."""
        names = {
            "code_hash": "code",
            "check_hash": "records",
            "env_hash": "environment",
        }
        names["oracle_version"] = "oracle version"
        names["build_hash"] = "build"
        return tuple(label for key, label in names.items() if getattr(self, key) != getattr(earlier, key))


@dataclass(frozen=True)
class Evidence(DataClassJsonMixin):
    """The latest recorded result of one kind of check on one clause. A check that records nothing leaves the
    older result in place.
    """

    dataclass_json_config = STRICT
    spec: str
    clause: str
    result: str
    detail: str
    keys: Keys
    runs: tuple[dict[str, int], ...]  # the seeds of each repeat
    checked_at: str
    kind: str = "examples"  # examples | property
    case_seed: int = 0  # property: the seed the cases came from


def check_hash(ledger: Ledger, clause_id: str) -> str:
    """The clause text, anchor, binding, accepted examples and invariants used, in canonical form."""
    clause = next(c for c in ledger.clauses if c.id == clause_id)
    binding = ledger.binding_of(clause)
    content = {
        "text": clause.text,
        "anchor": clause.anchor.to_dict(),
        "binding": {
            **binding.to_dict(),
            "errors": sorted(binding.errors),
        }
        if binding
        else None,
        "examples": sorted(
            (e.id, json.dumps([e.given, e.expect], sort_keys=True))
            for e in ledger.accepted_examples({clause_id})
        ),
        "invariants": sorted((i.id, i.text) for i in ledger.invariants if i.clause == clause_id),
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def load_evidence(root: Path) -> dict[tuple[str, str, str], Evidence]:
    """The latest evidence for each spec, clause and kind. A damaged file counts as none."""
    path = root / STATE_DIR / "evidence.yaml"
    try:
        document = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
        records = [Evidence.from_dict(item) for item in document["evidence"]]
    except (
        OSError,
        UnicodeDecodeError,
        YAMLError,
        TypeError,
        KeyError,
        AttributeError,
        UndefinedParameterError,
    ):
        return {}
    return {(record.spec, record.clause, record.kind): record for record in records}


def store_evidence(root: Path, new: list[Evidence]) -> None:
    """Replace what is held for each spec, clause and kind in `new`, keeping the rest."""
    if not new:
        return
    state = state_dir(root)
    with locked(state):
        records = load_evidence(root)
        records.update(
            {(record.spec, record.clause, record.kind): record for record in new},
        )
        output = io.StringIO()
        yaml = YAML(typ="safe", pure=True)
        yaml.default_flow_style = False
        items = [record.to_dict() for record in records.values()]
        yaml.dump({"evidence": items}, output)
        replace_file(state / "evidence.yaml", output.getvalue())
