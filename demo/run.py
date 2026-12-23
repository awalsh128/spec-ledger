"""Runs a demo: every command in its README, in order, checking what each one prints.

Usage: uv run python demo/run.py [shipping|life|kiro|spec-kit|openspec|tour|all] [--keep]
       uv run python demo/run.py NAME --new

With no name it lists the demos. Each run works in a new copy of the demo's project and removes it at the end;
--keep leaves it, and --new only makes the copy and prints its path.

A README's steps are its `sh` blocks. The block right after one, if it is not `sh` too, is what the command
prints, errors included, where `...` stands for any text. The first step makes the copy.
"""

import argparse
import doctest
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from markdown_it import MarkdownIt

from demo_copy import DEMOS, new_copy

REPO = Path(__file__).resolve().parent.parent
STEP_SECONDS = 600  # the first check of a project builds its image


class Step(NamedTuple):
    """One command of a README, and what it says the command prints. None when it does not say."""

    command: str
    printed: str | None


class DemoFailed(Exception):
    """A step did not do what the README says."""


def steps_of(readme: str) -> list[Step]:
    """The steps in a README's text, in order."""
    tokens = MarkdownIt().parse(readme)
    steps = []
    for index, token in enumerate(tokens):
        if token.type != "fence" or token.info != "sh":
            continue
        following = [after for after in tokens[index + 1 : index + 2] if after.type == "fence"]
        printed = next((after.content for after in following if after.info != "sh"), None)
        steps.append(Step(token.content, printed))
    return steps


def copy_command(name: str) -> str:
    """The first step of a demo's README. The runner makes the copy itself, to have its path."""
    return f"D=$(uv run python demo/run.py {name} --new)\n"


def run_step(step: Step, root: Path) -> None:
    """Run one command from the repository root with the copy as $D. Raises DemoFailed."""
    print("".join(f"$ {line}\n" for line in step.command.splitlines()), end="", flush=True)
    # The runner was started by uv, so the environment is there; syncing again could print into the output.
    environment = {**os.environ, "D": str(root), "UV_NO_SYNC": "1"}
    try:
        done = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", step.command],
            cwd=REPO,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=STEP_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        raise DemoFailed(f"the command took longer than {STEP_SECONDS} seconds") from error
    print(done.stdout, flush=True)
    if done.returncode != 0:
        raise DemoFailed(f"the command exited {done.returncode}")
    if step.printed is None:
        return
    if not doctest.OutputChecker().check_output(step.printed, done.stdout, doctest.ELLIPSIS):
        raise DemoFailed(f"the README says it prints:\n{step.printed}")


def run_demo(name: str, keep: bool) -> None:
    """Run every step of the demo's README in a new copy. Raises DemoFailed at the first that differs."""
    first, *steps = steps_of(DEMOS[name].readme.read_text(encoding="utf-8"))
    if first.command != copy_command(name):
        raise DemoFailed(f"the README's first step should be:\n{copy_command(name)}")
    root = new_copy(name)
    try:
        for step in steps:
            run_step(step, root)
    finally:
        if keep:
            print(f"The project is in {root}")
        else:
            shutil.rmtree(root)


def main() -> int:
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument("name", nargs="?", choices=[*DEMOS, "all"])
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--new", action="store_true")
    arguments = parser.parse_args()

    if arguments.name is None:
        print("\n".join(f"{name}: {demo.readme.relative_to(REPO)}" for name, demo in DEMOS.items()))
        return 0
    if arguments.new:
        if arguments.name == "all":
            parser.error("--new makes a copy of one demo")
        print(new_copy(arguments.name))
        return 0

    for name in DEMOS if arguments.name == "all" else [arguments.name]:
        print(f"=== {name}\n")
        try:
            run_demo(name, arguments.keep)
        except DemoFailed as error:
            print(f"The {name} demo failed: {error}", file=sys.stderr)
            return 1
    print("Every step did what the README says.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
