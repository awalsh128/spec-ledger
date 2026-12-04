"""The `spec-ledger` command line."""

import argparse
import sys
from pathlib import Path

from spec_ledger.reader import Reading, read_spec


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
    for block in reading.skipped:
        print(f"skipped line {block.line}: {block.kind}")
