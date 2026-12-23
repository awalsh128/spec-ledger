"""The `spec-ledger` command line."""

import argparse
import contextlib
import io
import json
import shlex
import subprocess
import sys
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from ruamel.yaml import YAML

from spec_ledger.ambiguity.agents import (
    AGENTS,
    DEFAULT_AGENT,
    AgentSampler,
    agent_named,
    caveats,
    choose_agent,
)
from spec_ledger.ambiguity.sampler import Sampler
from spec_ledger.ambiguity.sampling_container import AgentCli, build_image
from spec_ledger.ambiguity.search import CANDIDATES, COMPLETED, SearchResult, search_project, searchable
from spec_ledger.config import CONFIG_NAME, ConfigError, load_config
from spec_ledger.detect import detect
from spec_ledger.doctor import (
    Check,
    MachineProbe,
    checks_as_json,
    format_checks,
    has_blocking_failure,
    run_doctor,
)
from spec_ledger.events import command_origin, log_event
from spec_ledger.judging.checks import check_project, checked_count
from spec_ledger.judging.judge import NO_EXAMPLE, PASS, ClauseCheck, binding_hash
from spec_ledger.judging.report import Report, report_as_json, report_project
from spec_ledger.review.links import REVIEW_URL_PREFIX
from spec_ledger.review.server import make_server
from spec_ledger.runners.runner import CannotStart, Runner
from spec_ledger.setup import AGENT_LINE, check_choices, config_text, draft_binding, init_project
from spec_ledger.spec.ledger import Binding, LedgerError, load_ledger
from spec_ledger.spec.reader import ProposedClause, Reading, read_spec
from spec_ledger.start import CI_SNIPPET, DONE, FAILED, SKIPPED, files_to_commit
from spec_ledger.start import mark as mark_step

UNREAD_LOCK_FILES = ("poetry.lock", "Pipfile.lock")
OUTSTANDING = "A failure or error is outstanding: see report."


def main(argv: list[str] | None = None, runner: Runner | None = None, sampler: Sampler | None = None) -> int:
    """Run one command and return its exit code. A runner or sampler passed in replaces the real one."""
    parser = argparse.ArgumentParser(prog="spec-ledger")
    parser.add_argument(
        "--version", action="version", version=version("spec-ledger"), help="print the version and exit"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    read = commands.add_parser("read", help="propose clauses from Markdown specs")
    read.add_argument("specs", nargs="+", type=Path)

    check = commands.add_parser("check", help="run the accepted examples against the code")
    check.add_argument("project", nargs="?", type=Path, default=Path("."))
    check.add_argument(
        "--strict",
        action="store_true",
        help="also fail unless every accepted clause and output field was checked",
    )

    report = commands.add_parser("report", help="print the trust status of every clause")
    report.add_argument("project", nargs="?", type=Path, default=Path("."))
    report.add_argument(
        "--fresh", action="store_true", help="run the checks again instead of trusting stored evidence"
    )
    report.add_argument(
        "--json", action="store_true", help="print the report as JSON, with the same exit code"
    )

    search = commands.add_parser("search", help="sample candidates and show where they disagree")
    search.add_argument("project", nargs="?", type=Path, default=Path("."))
    search.add_argument("--candidates", type=int, default=CANDIDATES)
    search.add_argument("--yes", action="store_true", help="start the sessions without asking")
    search.add_argument(
        "--agent", choices=AGENTS, default="", help=f"the agent CLI to sample with. {caveats()}"
    )
    search.add_argument("--model", default="", help="the model the agent uses")

    sign_in = commands.add_parser(
        "sign-in", help="build the search's agent image and print the sign-in command for you to run"
    )
    sign_in.add_argument("project", nargs="?", type=Path, default=Path("."))
    sign_in.add_argument("--agent", choices=AGENTS, default="", help="the agent CLI to sign in to")

    review = commands.add_parser("review", help="serve the review page on this machine")
    review.add_argument("project", nargs="?", type=Path, default=Path("."))
    review.add_argument("--port", type=int, default=0)

    init = commands.add_parser("init", help="write the configuration file")
    init.add_argument("project", nargs="?", type=Path, default=Path("."))
    init.add_argument(
        "--spec", action="append", help="a spec file or pattern; with --detect, replaces the detected specs"
    )
    init.add_argument(
        "--source", action="append", help="a source folder; with --detect, replaces the detected folders"
    )
    init.add_argument(
        "--detect", action="store_true", help="propose the configuration from the folder's layout"
    )
    init.add_argument("--yes", action="store_true", help="with --detect, write without asking")

    bind = commands.add_parser("bind", help="draft a binding from a function's signature")
    bind.add_argument("call", help="module:function, or module:Class.method")
    bind.add_argument("project", nargs="?", type=Path, default=Path("."))

    confirm = commands.add_parser("binding-hash", help="print the value that confirms each binding")
    confirm.add_argument("ledger", type=Path)

    doctor = commands.add_parser("doctor", help="check this machine can run spec-ledger, and print each fix")
    doctor.add_argument("project", nargs="?", type=Path, default=Path("."))
    doctor.add_argument("--json", action="store_true", help="print the results as JSON")

    start = commands.add_parser(
        "start", help="guided setup: check the machine, write the configuration, open the Set up page"
    )
    start.add_argument("project", nargs="?", type=Path, default=Path("."))
    start.add_argument(
        "--yes",
        action="store_true",
        help="no questions and no page: write the configuration and run the first check",
    )
    start.add_argument(
        "--json",
        action="store_true",
        help="print the steps as JSON (no page; needs --yes to write the configuration)",
    )
    start.add_argument("--port", type=int, default=0)

    commands.add_parser("lsp", help="serve the language server for editors, over stdin and stdout")

    arguments = parser.parse_args(argv)

    if arguments.command == "lsp":
        return _lsp()

    if arguments.command == "start":
        return _start(arguments, runner, sampler)
    if arguments.command == "doctor":
        return _doctor(arguments.project, arguments.json)
    if arguments.command == "check":
        return _check(arguments.project, arguments.strict, runner)
    if arguments.command == "report":
        return _report(arguments.project, arguments.fresh, arguments.json, runner)
    if arguments.command == "search":
        ended = _search(
            arguments.project, arguments.candidates, arguments.yes, sampler, arguments.agent, arguments.model
        )
        return int(ended != DONE)
    if arguments.command == "sign-in":
        return _sign_in(arguments.project, arguments.agent)
    if arguments.command == "review":
        return _review(arguments.project, arguments.port)
    if arguments.command in ("init", "bind"):
        return _setup(arguments)
    if arguments.command == "binding-hash":
        return _print_binding_hashes(arguments.ledger)
    return _read(arguments.specs)


def _start(arguments: argparse.Namespace, runner: Runner | None, sampler: Sampler | None) -> int:
    """Doctor, the configuration, then either the Set up page (a person) or the first check
    (`--yes`, `--json`). Accepting clauses, bindings, examples and answers happen only on the page."""
    project, quiet = arguments.project, arguments.yes or arguments.json
    steps: dict[str, str] = {}

    extra: dict = {}  # more for the JSON: why doctor failed, what the check found

    def finish(code: int) -> int:
        if arguments.json:
            steps_list = [{"name": n, "status": s} for n, s in steps.items()]
            print(json.dumps({"ok": code == 0, "steps": steps_list, **extra}))
        return code

    def record(step: str, status: str) -> None:
        steps[step] = status
        mark_step(project, step, status)
        log_event(project, "start_step", command_origin(), step=step, result=status)

    checks = run_doctor(project, MachineProbe())
    if not arguments.json:
        print(format_checks(checks))
    if has_blocking_failure(checks):
        steps["doctor"] = "failed"
        extra["doctor_checks"] = checks_as_json(checks)["checks"]
        return finish(1)
    record("doctor", "done")

    if not (project / CONFIG_NAME).exists():
        if arguments.json and not arguments.yes:
            print("No configuration yet: pass --yes to write the detected one.", file=sys.stderr)
            return finish(1)
        if not quiet:
            # A person: the Set up page shows the proposal, lets them edit it and writes it on their click.
            print("\n".join(detect(project).notes))
            print(f"No {CONFIG_NAME} yet: review the proposal and write it on the Set up page.")
            return _guided(project, arguments.port, runner, sampler, checks)
        detected = argparse.Namespace(
            command="init", project=project, spec=None, source=None, yes=quiet, detect=True
        )
        if _init_for_start(detected, silent=arguments.json):
            record("config", "failed")
            return finish(1)
    record("config", "done")

    if quiet:
        return finish(_first_check_quietly(project, runner, record, arguments.json, extra))
    return _guided(project, arguments.port, runner, sampler, checks)


def _init_for_start(detected: argparse.Namespace, silent: bool) -> int:
    """`init --detect` as `start` runs it: errors go to stderr, and `silent` keeps its text off a
    JSON stdout."""
    try:
        with contextlib.redirect_stdout(io.StringIO()) if silent else contextlib.nullcontext():
            return _init_detected(detected)
    except (ConfigError, ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1


def _first_check_quietly(project: Path, runner: Runner | None, record, as_json: bool, extra: dict) -> int:
    """The first check, for `--yes`. Exits 1 as `check` does when any clause failed, and says what it found:
    `ok` means the steps ran and nothing failed, not that every clause is verified."""
    run = _run_checks(project, runner)
    if run is None:
        record("check", "failed")
        return 1
    record("check", "done")
    extra["results"] = {name or "not_checked": run.results.count(name) for name in set(run.results)}
    for error in run.recorded.errors:
        print(f"error: {error}", file=sys.stderr)
    if run.recorded.exit_code:
        print(OUTSTANDING, file=sys.stderr)
    if not as_json:
        print(
            f"Checked {checked_count(run.checks)} clause(s). "
            "Run `spec-ledger review` to accept clauses, bind and add examples."
        )
    return int(run.failed)


def _guided(
    project: Path, port: int, runner: Runner | None, sampler: Sampler | None, checks: list[Check]
) -> int:
    """Serve the Set up page until Ctrl-C, then offer the optional search and print what to commit.
    `checks` is the doctor result just printed, shown on the page until the person checks again."""
    try:
        server = make_server(project, runner=runner, port=port, checks=checks)
    except (ConfigError, OSError, OverflowError) as error:
        print(error, file=sys.stderr)
        return 1
    with server:
        print(
            f"Set up page: {server.url.replace('/?', '/setup?')}\n"
            "Open it in your browser. Ctrl-C when you are done.",
            flush=True,
        )
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    _offer_search(project, sampler)
    print(f"\nIn CI: {CI_SNIPPET}\nReview and commit: {', '.join(files_to_commit(project)) or 'nothing yet'}")
    return 0


def _offer_search(project: Path, sampler: Sampler | None) -> None:
    """The optional last step: sign in once, then the usual search question. Either may be declined."""
    if not sys.stdin.isatty():
        return  # nobody to ask: leave the step pending rather than record a choice
    if not _confirmed("Sign in for the live search now (runs a container, interactive)? [y/N] "):
        mark_step(project, "search", SKIPPED)
        print("Skipped the search. Run `spec-ledger search` later; demo/README.md shows a scripted one.")
        return
    try:
        cli = _configured_agent(project)
        _build_agent_image(cli)
        signed_in = subprocess.run(shlex.split(cli.sign_in_command), check=False).returncode == 0
    except (ConfigError, CannotStart) as error:
        print(error, file=sys.stderr)
        signed_in = False
    mark_step(project, "search", _search(project, CANDIDATES, False, sampler) if signed_in else FAILED)


def _configured_agent(project: Path) -> AgentCli:
    """The agent a search of this project uses without flags. Raises ConfigError."""
    configured = load_config(project).sampler
    return agent_named(configured.agent) if configured else DEFAULT_AGENT


def _build_agent_image(cli: AgentCli) -> None:
    """The sign-in runs inside this image, so it must exist first. Raises CannotStart."""
    print(f"Building the {cli.label} {cli.version} image. The first time takes a few minutes.", flush=True)
    build_image(cli)


def _sign_in(project: Path, agent: str) -> int:
    """Print the sign-in command. The person runs it, so the tool never handles the credential."""
    try:
        cli = agent_named(agent) if agent else _configured_agent(project)
        _build_agent_image(cli)
    except (ConfigError, CannotStart) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Run this yourself, once, in your own terminal:\n  {cli.sign_in_command}")
    return 0


def _doctor(project: Path, as_json: bool) -> int:
    checks = run_doctor(project, MachineProbe())
    print(json.dumps(checks_as_json(checks), indent=2) if as_json else format_checks(checks))
    return 1 if has_blocking_failure(checks) else 0


@dataclass(frozen=True)
class CheckRun:
    """One run of the checks, and the project's report after it."""

    checks: list[ClauseCheck]
    recorded: Report

    @property
    def results(self) -> list[str | None]:
        """The result of each clause's examples, then of each clause's invariants. None is not checked."""
        invariants = [check.properties.result for check in self.checks if check.properties]
        return [check.result for check in self.checks] + invariants

    @property
    def failed(self) -> bool:
        """A failure stays until cleared, so it counts even when this run did not see it."""
        return bool(self.recorded.exit_code) or any(result not in (PASS, None) for result in self.results)


def _run_checks(project: Path, runner: Runner | None) -> CheckRun | None:
    """Run and log the checks. None when they could not start, after printing why."""
    try:
        checks = check_project(project, runner)
        for check in checks:
            origin = command_origin()
            log_event(project, "check", origin, spec=check.spec, clause=check.clause, result=check.result)
        return CheckRun(checks, report_project(project, runner, ran_checks=True))
    except (ConfigError, LedgerError, CannotStart) as error:
        print(error, file=sys.stderr)
        log_event(project, "check", command_origin(), result="not_started")
        return None


def _check(project: Path, strict: bool, runner: Runner | None) -> int:
    run = _run_checks(project, runner)
    if run is None:
        return 1
    # No line here is a trust status; those come from `report`.
    print("Results of this run. For the trust status of each clause, run report.")
    unread = [name for name in UNREAD_LOCK_FILES if (project / name).is_file()]
    if unread:
        locked = (project / "uv.lock").is_file()
        source = "uv.lock" if locked else "requirements and pyproject.toml"
        print(
            f"Not used: {', '.join(unread)}. Dependencies come from {source}. "
            "An edit to an unused lock file still makes earlier results out of date."
        )
    for check in run.checks:
        print(f"{check.spec} {check.clause}: {check.result or 'not checked'}  {check.reason}".rstrip())
        if check.unchecked_fields:
            print(f"    no example checks: {', '.join(check.unchecked_fields)}")
        if check.properties:
            found = check.properties
            print(f"    invariants: {found.result or 'not checked'}  {found.reason}".rstrip())
    for error in run.recorded.errors:
        print(f"error: {error}")
    if run.recorded.exit_code:
        print(OUTSTANDING)
    if strict:
        unchecked = any(_not_checked(check) for check in run.checks)
        return int(run.failed or not run.checks or unchecked)
    return int(run.failed)


def _not_checked(check: ClauseCheck) -> bool:
    """Whether strict mode must fail for this clause: something in it did not run and pass."""
    properties = check.properties.result if check.properties else None
    if check.properties and properties != PASS:
        return True
    # A clause may rest on invariants alone: there is then no example to run.
    if check.result is None and properties == PASS and check.reason.startswith(NO_EXAMPLE):
        return False
    return check.result != PASS or bool(check.unchecked_fields)


def _report(project: Path, fresh: bool, as_json: bool, runner: Runner | None) -> int:
    try:
        report = report_project(project, runner, fresh=fresh)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    if as_json:
        print(json.dumps(report_as_json(report)))
        return report.exit_code
    for status in report.clauses:
        flags = f" [{', '.join(status.flags)}]" if status.flags else ""
        print(f"{status.spec} {status.clause}: {status.line}{flags}")
    for failure in report.removed:
        names = ", ".join(failure.failed)
        print(
            f"removed clause {failure.clause}: recorded {failure.result} ({names}),"
            " awaiting your confirmation"
        )
    for error in report.errors:
        print(f"error: {error}")
    return report.exit_code


def _lsp() -> int:
    try:
        from spec_ledger.lsp.server import serve
    except ImportError as error:
        print(
            f"the language server needs the lsp extra ({error}): uv tool install --from . 'spec-ledger[lsp]'",
            file=sys.stderr,
        )
        return 1
    return serve()


def _review(project: Path, port: int) -> int:
    try:
        load_config(project)
        server = make_server(project, port=port)
    except (ConfigError, OSError, OverflowError) as error:
        print(error, file=sys.stderr)
        return 1
    with server:
        print(f"{REVIEW_URL_PREFIX}{server.url}\nOpen it in your browser. Ctrl-C stops it.", flush=True)
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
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
            _print_written(path)
    except (ConfigError, ValueError, OSError) as error:
        print(error, file=sys.stderr)
        if arguments.command == "init":
            log_event(arguments.project, "init", command_origin(), result="failed")
        return 1
    return 0


def _print_written(path: Path) -> None:
    print(
        f"Wrote {path}.\nAdd this line to your agent instructions yourself:\n  {AGENT_LINE}\n"
        "`spec-ledger search`, if you run it, sends clause text and records to the model provider of "
        f"{DEFAULT_AGENT.label}, or of the agent you choose. {caveats()}"
    )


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
    config = check_choices(project, specs, roots)  # raises before anything is shown
    shown = ", ".join(config.specs[:SPECS_LISTED]) + (", ..." if len(config.specs) > SPECS_LISTED else "")
    print(
        f"\nProposed {CONFIG_NAME}:\n{config_text(specs, roots)}\n"
        f"These match {len(config.specs)} spec file(s): {shown}\n"
    )
    if not arguments.yes and not _confirmed(f"Write {CONFIG_NAME}? [y/N] "):
        print("Nothing written. Pass --yes to write without asking.")
        return 1
    path = init_project(project, specs, roots)
    log_event(project, "init", command_origin(), result="ok", detected=True)
    _print_written(path)
    return 0


def _confirmed(question: str) -> bool:
    """Whether the person answered yes. Closing the prompt without an answer is a no."""
    try:
        return input(question).strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False


SPECS_LISTED = 5
QUESTIONS_SHOWN = 3


def _search(
    project: Path, count: int, confirmed: bool, sampler: Sampler | None, agent: str = "", model: str = ""
) -> str:
    """Search, and say how it ended: DONE, SKIPPED when the person declined, or FAILED."""
    try:
        choice = choose_agent(load_config(project).sampler, agent, model)
        cli = agent_named(choice.agent)
        functions = searchable(project)
        if not functions:
            print("Nothing to search: no clause has a confirmed binding.")
            return FAILED
        sessions = count * sum(not function.problem for function in functions)
        if cli.caveat:
            print(f"{cli.label} is {cli.caveat}.")
        print(f"A search runs up to {sessions} sessions of {cli.label}, which may count against your usage.")
        if not confirmed and not _confirmed("Start them? [y/N] "):
            return SKIPPED
        log_event(project, "search_started", command_origin(), sessions=sessions)
        results = search_project(project, sampler or AgentSampler(choice), count)
    except (ConfigError, LedgerError, CannotStart) as error:
        print(error, file=sys.stderr)
        log_event(project, "search_finished", command_origin(), state="not_started")
        return FAILED
    for result in results:
        print_search(result, cli.tools_claim)
        _log_search(project, result)
    return DONE if all(result.state == COMPLETED for result in results) else FAILED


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


def print_search(result: SearchResult, tools_claim: str) -> None:
    print(f"{result.spec} {result.clause}: {result.usable} candidates, {result.probes} probes")
    if result.reason:
        print(f"    not completed: {result.reason}")
        return
    print(f"    tools: {tools_claim}; repository: not in the container;")
    print("    added context: the CLI's own instructions are not visible; temperature: not set by the tool")
    for reason, number in result.discarded:
        print(f"    discarded candidate {number + 1}: {reason}")
    if result.state != COMPLETED:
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
        readings = "; ".join(f"{reading.shown} ({reading.candidates})" for reading in found.readings)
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
        for marker in clause.needs_clarification:
            print(f"    needs clarification: {marker}")
        print(f"    {_anchor_yaml(spec, clause)}")
    for block in reading.skipped:
        print(f"skipped line {block.line}: {block.kind}")


def _anchor_yaml(spec: Path, clause: ProposedClause) -> str:
    """The clause's anchor as one line to paste into the ledger beside the spec."""
    yaml = YAML(typ="safe", pure=True)
    yaml.default_flow_style = True
    yaml.width = sys.maxsize
    yaml.allow_unicode = True
    yaml.sort_base_mapping_type_on_output = False  # pyright: ignore[reportAttributeAccessIssue]
    anchor = {"file": spec.name, "headings": list(clause.headings), "hash": clause.hash}
    output = io.StringIO()
    yaml.dump({"anchor": anchor}, output)
    return output.getvalue().strip().removeprefix("{").removesuffix("}")
