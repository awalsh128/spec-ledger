"""Evidence: what a check found, and the four keys that say what it was checked against (Q-11).

Evidence sits in the ignored state directory and is disposable.
"""

import hashlib
import io
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ruamel.yaml import YAML, YAMLError

from spec_ledger.ledger import Ledger
from spec_ledger.records import GENERATED, binding_of
from spec_ledger.store import locked, replace_file

ORACLE_VERSION = "1"  # raise it when the judge or a fixed run limit changes what can pass
STATE_DIR = ".spec-ledger"


@dataclass(frozen=True)
class Keys:
    code_hash: str
    check_hash: str
    env_hash: str
    oracle_version: str

    def changed_since(self, earlier: "Keys") -> tuple[str, ...]:
        names = {"code_hash": "code", "check_hash": "records", "env_hash": "environment"}
        names["oracle_version"] = "oracle version"
        return tuple(label for key, label in names.items() if getattr(self, key) != getattr(earlier, key))


@dataclass(frozen=True)
class Evidence:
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
    binding = binding_of(ledger, clause)
    content = {
        "text": clause.text,
        "anchor": asdict(clause.anchor),
        "binding": {**asdict(binding), "errors": sorted(binding.errors)} if binding else None,
        "examples": sorted(
            (e.id, json.dumps([e.given, e.expect], sort_keys=True))
            for e in ledger.examples
            if e.clause == clause_id and e.source != GENERATED
        ),
        "invariants": sorted((i.id, i.text) for i in ledger.invariants if i.clause == clause_id),
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def load_evidence(root: Path) -> dict[tuple[str, str, str], Evidence]:
    """The latest evidence for each spec, clause and kind. A damaged file counts as none."""
    path = root / STATE_DIR / "evidence.yaml"
    try:
        document = YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))
        records = [
            Evidence(**{**item, "keys": Keys(**item["keys"]), "runs": tuple(item["runs"])})
            for item in document["evidence"]
        ]
    except (OSError, UnicodeDecodeError, YAMLError, TypeError, KeyError):
        return {}
    return {(record.spec, record.clause, record.kind): record for record in records}


def store_evidence(root: Path, new: list[Evidence]) -> None:
    if not new:
        return
    state = root / STATE_DIR
    state.mkdir(exist_ok=True)
    (state / ".gitignore").write_text("*\n", encoding="utf-8")
    with locked(state):
        records = load_evidence(root)
        records.update({(record.spec, record.clause, record.kind): record for record in new})
        output = io.StringIO()
        yaml = YAML(typ="safe", pure=True)
        yaml.default_flow_style = False
        items = [{**asdict(record), "runs": list(record.runs)} for record in records.values()]
        yaml.dump({"evidence": items}, output)
        replace_file(state / "evidence.yaml", output.getvalue())
