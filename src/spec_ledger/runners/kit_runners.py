"""Which runner judges a binding: the one for the kit its module is written in."""

from contextlib import ExitStack
from pathlib import Path
from typing import Protocol, Self

from spec_ledger.config import Config
from spec_ledger.kits import Kit, kit_for_module, load_kit, python_kit_directory
from spec_ledger.runners.docker_runner import DockerRunner
from spec_ledger.runners.runner import CannotStart, Runner, RunnerOutput, Seeds
from spec_ledger.spec.ledger import Clause, Ledger
from spec_ledger.spec.records import binding_of


def call_of(ledger: Ledger, clause: Clause) -> str:
    """The call of the clause's binding, or "" when it has none (which runs in the Python kit)."""
    binding = binding_of(ledger, clause)
    return binding.call if binding else ""


class RunnerChoice(Protocol):
    """Gives the runner for a binding's call, given as `module:function`. A call with no module gives the
    Python runner."""

    def runner_for(self, call: str) -> Runner: ...


class KitRunners:
    """One Docker runner per kit, opened the first time a binding needs it. The Python runner is opened on
    entry, so a project that cannot run Python code fails here as it always has. Any other kit that cannot be
    opened gives a runner whose every call says so, which the judge reports as a check that did not start."""

    def __init__(self, project: Path, config: Config, build: bool = True):
        self._project = project
        self._config = config
        self._build = build
        self._stack = ExitStack()
        self._runners: dict[str, Runner] = {}
        self._compiled: dict = {}  # shared by the kits' runners, so a project compiles once per check

    def __enter__(self) -> Self:
        python = load_kit(python_kit_directory())
        self._runners[python.name] = self._stack.enter_context(self._docker(python))
        return self

    def __exit__(self, *exc_info) -> None:
        self._stack.close()

    def runner_for(self, call: str) -> Runner:
        kit = kit_for_module(self._project, self._config.source_roots, call.partition(":")[0])
        if kit.name not in self._runners:
            self._runners[kit.name] = self._open(kit)
        return self._runners[kit.name]

    def _docker(self, kit: Kit) -> DockerRunner:
        return DockerRunner(self._project, self._config, build=self._build, kit=kit, compiled=self._compiled)

    def _open(self, kit: Kit) -> Runner:
        try:
            return self._stack.enter_context(self._docker(kit))
        except CannotStart as error:
            return Unopened(str(error))


class Fixed:
    """A runner the caller gave, used for every binding."""

    def __init__(self, runner: Runner):
        self._runner = runner

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info) -> None:
        return None

    def runner_for(self, call: str) -> Runner:
        return self._runner


class Unopened:
    """The runner of a kit whose container could not be set up. Nothing runs, and the reason is said."""

    run_root = ""
    source_modules: tuple[str, ...] = ()
    code_hash = ""

    def __init__(self, reason: str):
        self._reason = reason

    def environment_hash(self) -> str:
        raise CannotStart(self._reason)

    def run(self, requests: list[str], seeds: Seeds) -> RunnerOutput:
        raise CannotStart(self._reason)
