"""The `spec-ledger` command line."""

import argparse
import io
import json
import sys
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.judge import NO_EXAMPLE, PASS, ClauseCheck, binding_hash
from spec_ledger.ambiguity.claude_sampler import ClaudeSampler
from spec_ledger.config import CONFIG_NAME, ConfigError, load_config, parse_config
from spec_ledger.detect import detect, is_folder_inside
from spec_ledger.doctor import MachineProbe, checks_as_json, format_checks, has_blocking_failure, run_doctor
from spec_ledger.events import command_origin, log_event
from spec_ledger.spec.ledger import Binding, LedgerError, load_ledger
from spec_ledger.spec.reader import ProposedClause, Reading, read_spec
from spec_ledger.judging.report import report_project
from spec_ledger.runners.runner import CannotStart, Runner
from spec_ledger.ambiguity.sampler import Sampler
from spec_ledger.ambiguity.search import CANDIDATES, SearchResult, search_project, searchable
from spec_ledger.review.server import make_server
from spec_ledger.setup import AGENT_LINE, config_text, draft_binding, init_project

UNREAD_LOCK_FILES = ("poetry.lock", "Pipfile.lock")


def main(argv: list[str] | None = None, runner: Runner | None = None, sampler: Sampler | None = None) -> int:
    """Run one command and return its exit code. A runner or sampler passed in replaces the real one."""
    parser = argparse.ArgumentParser(prog="spec-ledger")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="propose clauses from Markdown specs")
    read.add_argument("specs", nargs="+", type=Path)
    check = commands.add_parser("check", help="run the accepted examples against the code")
    check.add_argument("project", nargs="?", type=Path, default=Path("."))
    check.add_argument("--strict", action="store_true", help="also fail unless every accepted clause and output field was checked")
    report = commands.add_parser("report", help="print the trust status of every clause")
    report.add_argument("project", nargs="?", type=Path, default=Path("."))
    report.add_argument("--fresh", action="store_true", help="run the checks again instead of trusting stored evidence")
    search = commands.add_parser("search", help="sample candidates and show where they disagree")
    search.add_argument("project", nargs="?", type=Path, default=Path("."))
    search.add_argument("--candidates", type=int, default=CANDIDATES)
    search.add_argument("--yes", action="store_true", help="start the sessions without asking")
    review = commands.add_parser("review", help="serve the review page on this machine")
    review.add_argument("project", nargs="?", type=Path, default=Path("."))
    review.add_argument("--port", type=int, default=0)
    init = commands.add_parser("init", help="write the configuration file")
    init.add_argument("project", nargs="?", type=Path, default=Path("."))
    init.add_argument("--spec", action="append", help="a spec file or pattern; with --detect, replaces the detected specs")
    init.add_argument("--source", action="append", help="a source folder; with --detect, replaces the detected folders")
    init.add_argument("--detect", action="store_true", help="propose the configuration from the folder's layout")
    init.add_argument("--yes", action="store_true", help="with --detect, write without asking")
    bind = commands.add_parser("bind", help="draft a binding from a function's signature")
    bind.add_argument("call", help="module:function")
    bind.add_argument("project", nargs="?", type=Path, default=Path("."))
    confirm = commands.add_parser("binding-hash", help="print the value that confirms each binding")
    confirm.add_argument("ledger", type=Path)
    doctor = commands.add_parser("doctor", help="check this machine can run spec-ledger, and print each fix")
    doctor.add_argument("project", nargs="?", type=Path, default=Path("."))
    doctor.add_argument("--json", action="store_true", help="print the results as JSON")
    arguments = parser.parse_args(argv)

    if arguments.command == "doctor":
        return _doctor(arguments.project, arguments.json)
    if arguments.command == "check":
        return _check(arguments.project, arguments.strict, runner)
    if arguments.command == "report":
        return _report(arguments.project, arguments.fresh, runner)
    if arguments.command == "search":
        return _search(arguments.project, arguments.candidates, arguments.yes, sampler)
    if arguments.command == "review":
        return _review(arguments.project, arguments.port)
    if arguments.command in ("init", "bind"):
        return _setup(arguments)
    if arguments.command == "binding-hash":
        return _print_binding_hashes(arguments.ledger)
    return _read(arguments.specs)


def _doctor(project: Path, as_json: bool) -> int:
    checks = run_doctor(project, MachineProbe())
    print(json.dumps(checks_as_json(checks), indent=2) if as_json else format_checks(checks))
    return 1 if has_blocking_failure(checks) else 0


def _check(project: Path, strict: bool, runner: Runner | None) -> int:
    try:
        checks = check_project(project, runner)
        for check in checks:
            origin = command_origin()
            log_event(project, "check", origin, spec=check.spec, clause=check.clause, result=check.result)
        # A failure stays until cleared, so it counts even when this run did not see it.
        recorded = report_project(project, runner, ran_checks=True)
    except (ConfigError, LedgerError, CannotStart) as error:
        print(error, file=sys.stderr)
        log_event(project, "check", command_origin(), result="not_started")
        return 1
    # No line here is a trust status; those come from `report`.
    print("Results of this run. For the trust status of each clause, run report.")
    unread = [name for name in UNREAD_LOCK_FILES if (project / name).is_file()]
    if unread:
        locked = (project / "uv.lock").is_file()
        source = "uv.lock" if locked else "requirements and pyproject.toml"
        print(f"Not used: {', '.join(unread)}. Dependencies come from {source}.")
    for check in checks:
        print(f"{check.spec} {check.clause}: {check.result or 'not checked'}  {check.reason}".rstrip())
        if check.unchecked_fields:
            print(f"    no example checks: {', '.join(check.unchecked_fields)}")
        if check.properties:
            found = check.properties
            print(f"    invariants: {found.result or 'not checked'}  {found.reason}".rstrip())
    for error in recorded.errors:
        print(f"error: {error}")
    if recorded.exit_code:
        print("A failure or error is outstanding: see report.")
    results = [check.result for check in checks]
    results += [check.properties.result for check in checks if check.properties]
    failed = recorded.exit_code or any(result not in (PASS, None) for result in results)
    if strict:
        unchecked = any(_not_checked(check) for check in checks)
        return int(bool(failed or not checks or unchecked))
    return int(bool(failed))


def _not_checked(check: ClauseCheck) -> bool:
    """Whether strict mode must fail for this clause: something in it did not run and pass."""
    properties = check.properties.result if check.properties else None
    if check.properties and properties != PASS:
        return True
    # A clause may rest on invariants alone: there is then no example to run.
    if check.result is None and properties == PASS and check.reason.startswith(NO_EXAMPLE):
        return False
    return check.result != PASS or bool(check.unchecked_fields)


def _report(project: Path, fresh: bool, runner: Runner | None) -> int:
    try:
        report = report_project(project, runner, fresh=fresh)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    for status in report.clauses:
        flags = f" [{', '.join(status.flags)}]" if status.flags else ""
        print(f"{status.spec} {status.clause}: {status.line}{flags}")
    for failure in report.removed:
        names = ", ".join(failure.failed)
        print(f"removed clause {failure.clause}: recorded {failure.result} ({names}), awaiting your confirmation")
    for error in report.errors:
        print(f"error: {error}")
    return report.exit_code


def _review(project: Path, port: int) -> int:
    try:
        load_config(project)
        server = make_server(project, port=port)
    except (ConfigError, OSError, OverflowError) as error:
        print(error, file=sys.stderr)
        return 1
    with server:
        print(f"Review page: {server.url}\nOpen it in your browser. Ctrl-C stops it.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def _setup(arguments: argparse.Namespace) -> int:
    try:
        if arguments.command == "bind":
            print(draft_binding(arguments.project, arguments.call), end="")
        elif arguments.detect:
            return _init_detected(arguments)
        else:
            if not arguments.spec or not arguments.source:
                raise ValueError("init needs --spec and --source, or --detect")
            path = init_project(arguments.project, arguments.spec, arguments.source)
            log_event(arguments.project, "init", command_origin(), result="ok")
            print(f"Wrote {path}.\nAdd this line to your agent instructions yourself:\n  {AGENT_LINE}")
    except (ConfigError, ValueError, OSError, SyntaxError) as error:
        print(error, file=sys.stderr)
        if arguments.command == "init":
            log_event(arguments.project, "init", command_origin(), result="failed")
        return 1
    return 0


def _init_detected(arguments: argparse.Namespace) -> int:
    """Show the proposed configuration, validate it, and write it only after a yes."""
    project = arguments.project
    proposal = detect(project)
    specs = arguments.spec or list(proposal.specs)
    roots = arguments.source or list(proposal.source_roots)
    print("\n".join(proposal.notes))
    if (project / CONFIG_NAME).exists():
        raise ValueError(f"{project / CONFIG_NAME} already exists")
    if not specs or not roots:
        print("Nothing to propose yet. Pass --spec and --source.", file=sys.stderr)
        return 1
    for each in roots:
        if not is_folder_inside(project, each):
            raise ValueError(f"source root {each}: not a folder inside the project")
    config = parse_config(project, {"specs": specs, "source_roots": roots}, project / CONFIG_NAME)  # raises before anything is shown
    shown = ", ".join(config.specs[:SPECS_LISTED]) + (", ..." if len(config.specs) > SPECS_LISTED else "")
    print(f"\nProposed {CONFIG_NAME}:\n{config_text(specs, roots)}\nThese match {len(config.specs)} spec file(s): {shown}\n")
    if not arguments.yes and not _confirmed(f"Write {CONFIG_NAME}? [y/N] "):
        print("Nothing written. Pass --yes to write without asking.")
        return 1
    path = init_project(project, specs, roots)
    log_event(project, "init", command_origin(), result="ok", detected=True)
    print(f"Wrote {path}.\nAdd this line to your agent instructions yourself:\n  {AGENT_LINE}")
    return 0


def _confirmed(question: str) -> bool:
    try:
        return input(question).strip().lower() in ("y", "yes")
    except EOFError:
        return False


SPECS_LISTED = 5
QUESTIONS_SHOWN = 3


def _search(project: Path, count: int, confirmed: bool, sampler: Sampler | None) -> int:
    try:
        functions = searchable(project)
        if not functions:
            print("Nothing to search: no clause has a confirmed binding.")
            return 1
        sessions = count * sum(not function.problem for function in functions)
        print(f"A search runs up to {sessions} sessions of Claude Code, which may count against your usage.")
        if not confirmed and input("Start them? [y/N] ").strip().lower() != "y":
            return 1
        log_event(project, "search_started", command_origin(), sessions=sessions)
        results = search_project(project, sampler or ClaudeSampler(), count)
    except (ConfigError, LedgerError, CannotStart, EOFError) as error:
        print(error, file=sys.stderr)
        log_event(project, "search_finished", command_origin(), state="not_started")
        return 1
    for result in results:
        print_search(result)
        _log_search(project, result)
    return int(any(result.state != "completed" for result in results))


def _log_search(project: Path, result: SearchResult) -> None:
    log_event(
        project,
        "search_finished",
        command_origin(),
        spec=result.spec,
        clause=result.clause,
        state=result.state,
        usable=result.usable,
        probes=result.probes,
        questions=len(result.disagreements),
    )


def print_search(result: SearchResult) -> None:
    print(f"{result.spec} {result.clause}: {result.usable} candidates, {result.probes} probes")
    if result.reason:
        print(f"    not completed: {result.reason}")
        return
    print("    tools: off as reported by the CLI; repository: not in the container;")
    print("    added context: the CLI's own instructions are not visible; temperature: not set by the tool")
    for reason, number in result.discarded:
        print(f"    discarded candidate {number + 1}: {reason}")
    if result.state != "completed":
        print("    not completed: fewer than two usable candidates, or no probe two of them answered")
        return
    if result.failures:
        first = result.failures[0]
        inputs = ", ".join(f"{name}={value}" for name, value in first.inputs.items())
        print(f"    candidates crashed or gave no answer on {len(result.failures)} probes, e.g. {inputs}")
    if result.suppressed:
        print(f"    {result.suppressed} disagreements are settled or suppressed by the records")
    if not result.disagreements:
        counts = f"{result.usable} candidates and {result.compared} probes compared"
        print(f"    no {'open ' if result.suppressed else ''}disagreement found with {counts}")
        return
    shown = result.disagreements[:QUESTIONS_SHOWN]
    print(f"    {len(result.disagreements)} open question(s), showing {len(shown)}:")
    for found in shown:
        inputs = ", ".join(f"{name}={value}" for name, value in found.inputs.items())
        readings = "; ".join(f"{reading.shown} ({reading.count})" for reading in found.readings)
        print(f"      {inputs}: {readings}  [{found.probes} of {result.probes} probes]")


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
