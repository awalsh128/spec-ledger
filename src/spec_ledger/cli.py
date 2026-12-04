"""The `spec-ledger` command line."""

import argparse
import io
import sys
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.reader import ProposedClause, Reading, read_spec


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="spec-ledger")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="propose clauses from Markdown specs")
    read.add_argument("specs", nargs="+", type=Path)
    arguments = parser.parse_args(argv)

    exit_code = 0
    for spec in arguments.specs:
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
