"""The `spec-ledger` command line."""

import argparse
import io
import sys
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.checks import PASS, binding_hash, check_project
from spec_ledger.config import ConfigError
from spec_ledger.ledger import Binding, LedgerError, load_ledger
from spec_ledger.reader import ProposedClause, Reading, read_spec
from spec_ledger.runner import CannotStart

UNREAD_LOCK_FILES = ("poetry.lock", "Pipfile.lock")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spec-ledger")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="propose clauses from Markdown specs")
    read.add_argument("specs", nargs="+", type=Path)
    check = commands.add_parser("check", help="run the accepted examples against the code")
    check.add_argument("project", nargs="?", type=Path, default=Path("."))
    check.add_argument("--strict", action="store_true", help="also fail unless every accepted clause and output field was checked")
    confirm = commands.add_parser("binding-hash", help="print the value that confirms each binding")
    confirm.add_argument("ledger", type=Path)
    arguments = parser.parse_args(argv)

    if arguments.command == "check":
        return _check(arguments.project, arguments.strict)
    if arguments.command == "binding-hash":
        return _print_binding_hashes(arguments.ledger)
    return _read(arguments.specs)


def _check(project: Path, strict: bool) -> int:
    try:
        checks = check_project(project)
    except (ConfigError, LedgerError, CannotStart) as error:
        print(error, file=sys.stderr)
        return 1
    # Nothing is kept until evidence and code hashes exist, so no line here is a trust status.
    print("Results of this run only: not recorded, and not tied to a code hash.")
    print("The spec text is not compared with the ledger's anchors yet.")
    unread = [name for name in UNREAD_LOCK_FILES if (project / name).is_file()]
    if unread:
        locked = (project / "uv.lock").is_file()
        source = "uv.lock" if locked else "requirements and pyproject.toml"
        print(f"Not used: {', '.join(unread)}. Dependencies come from {source}.")
    for check in checks:
        print(f"{check.spec} {check.clause}: {check.result or 'not checked'}  {check.reason}".rstrip())
        if check.unchecked_fields:
            print(f"    no example checks: {', '.join(check.unchecked_fields)}")
    if strict:
        return int(not checks or any(check.result != PASS or check.unchecked_fields for check in checks))
    return int(any(check.result not in (PASS, None) for check in checks))


def _print_binding_hashes(path: Path) -> int:
    try:
        ledger = load_ledger(path)
    except LedgerError as error:
        print(error, file=sys.stderr)
        return 1
    for clause in ledger.clauses:
        if isinstance(clause.binding, Binding):
            print(f"{clause.id}: confirmed: {binding_hash(clause.binding)}")
    return 0


def _read(specs: list[Path]) -> int:
    exit_code = 0
    for spec in specs:
        try:
            markdown = spec.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            print(f"cannot read {spec}: {error}", file=sys.stderr)
            exit_code = 1
            continue
        _print_reading(spec, read_spec(markdown))
    return exit_code


def _print_reading(spec: Path, reading: Reading) -> None:
    print(f"{spec}: {len(reading.clauses)} proposed clauses, {len(reading.skipped)} skipped blocks")
    for clause in reading.clauses:
        headings = " > ".join(clause.headings)
        print(f"\nline {clause.line}  {headings}")
        for parent in clause.context:
            print(f"    under: {' '.join(parent.split())}")
        for line in clause.text.splitlines():
            print(f"    {line}")
        print(f"    {_anchor_yaml(spec, clause)}")
    for block in reading.skipped:
        print(f"skipped line {block.line}: {block.kind}")


def _anchor_yaml(spec: Path, clause: ProposedClause) -> str:
    """The clause's anchor as one line to paste into the ledger beside the spec."""
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = True
    yaml.width = sys.maxsize
    yaml.allow_unicode = True
    yaml.sort_base_mapping_type_on_output = False
    anchor = {"file": spec.name, "headings": list(clause.headings), "hash": clause.hash}
    output = io.StringIO()
    yaml.dump({"anchor": anchor}, output)
    return output.getvalue().strip().removeprefix("{").removesuffix("}")
