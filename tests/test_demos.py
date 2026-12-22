"""The demos under demo/ run as their READMEs say: check, scripted search, an answer, check and report."""

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from spec_ledger.ambiguity.questions import search_for
from spec_ledger.cli import main
from spec_ledger.judging.checks import binding_hash
from spec_ledger.review.answers import Answer, answer_question
from spec_ledger.spec.ledger import Binding, load_ledger
from support import needs_docker

DEMOS = Path(__file__).resolve().parent.parent / "demo"


@dataclass(frozen=True)
class Demo:
    """One demo project, the question its scripted search should find, and the reading its code follows."""

    name: str  # the argument fake_search.py takes
    project: str  # folder under demo/
    spec: str  # relative to the project
    asked: dict  # the input the question is asked at
    chosen: dict  # the reading to pick there, the one the demo's code gives
    filed_under: str  # the clause the answer is filed under, as the page's "for clause" box picks


CASES = [
    Demo("shipping", "project", "shipping.md", {"total": "100"}, {"fee": "0"}, "c1"),
    Demo(
        "kiro",
        "kiro/project",
        ".kiro/specs/late-fees/requirements.md",
        {"days_late": "3"},
        {"fee": "75"},
        "c1",
    ),
    Demo(
        "spec-kit",
        "spec-kit/project",
        "specs/001-child-fares/spec.md",
        {"adult_fare": "1", "age": "5"},
        {"fare": "0"},
        "c2",
    ),
    Demo(
        "openspec",
        "openspec/project",
        "openspec/specs/sessions/spec.md",
        {"idle_minutes": "15"},
        {"signed_out": "true"},
        "c1",
    ),
]


def _copy_and_confirm(demo: Demo, tmp_path: Path) -> Path:
    """A copy of the demo project with its binding confirmed, as the README's confirm step leaves it."""
    root = tmp_path / demo.name
    shutil.copytree(DEMOS / demo.project, root)
    ledger_file = (root / demo.spec).with_suffix(".ledger.yaml")
    holder = next(c.binding for c in load_ledger(ledger_file).clauses if isinstance(c.binding, Binding))
    confirmed = f"      confirmed: {binding_hash(holder)}\n"
    lines = ledger_file.read_text(encoding="utf-8").splitlines(keepends=True)
    # The binding of the clause that holds it ends with its outputs line in every demo ledger.
    outputs_at = next(n for n, line in enumerate(lines) if line.startswith("      outputs:"))
    lines.insert(outputs_at + 1, confirmed)
    ledger_file.write_text("".join(lines), encoding="utf-8")
    return root


BOUND = "c1"  # the clause holding the binding in every demo ledger, which the search files its question under


def _status_line(out: str, demo: Demo, clause: str) -> str:
    return next(line for line in out.splitlines() if line.startswith(f"{demo.spec} {clause}:"))


@needs_docker
@pytest.mark.parametrize("demo", CASES, ids=[case.name for case in CASES])
# An end-to-end scenario by design: it walks the README, so it acts several times.
def test_demo_walkthrough_answered_question_leaves_no_clause_ambiguous(demo, tmp_path, capsys):
    root = _copy_and_confirm(demo, tmp_path)
    assert main(["check", str(root)]) == 0

    searched = subprocess.run(
        [sys.executable, str(DEMOS / "fake_search.py"), str(root), demo.name], capture_output=True, text=True
    )
    assert searched.returncode == 0, searched.stdout + searched.stderr
    capsys.readouterr()
    main(["report", str(root)])
    assert ": ambiguous: 1 open question(s)" in _status_line(capsys.readouterr().out, demo, BOUND)

    ledger = load_ledger((root / demo.spec).with_suffix(".ledger.yaml"))
    binding = ledger.required_binding_of(next(c for c in ledger.clauses if c.id == BOUND))
    search = search_for(root, demo.spec, ledger, binding)
    assert search is not None
    (question,) = search.questions
    assert question.inputs == demo.asked
    picked = Answer("picked", list(question.readings).index(demo.chosen))
    answer_question(root, demo.spec, BOUND, 0, picked, filed_under=demo.filed_under)
    assert main(["check", str(root)]) == 0
    capsys.readouterr()

    main(["report", str(root)])

    out = capsys.readouterr().out
    assert ": ambiguous" not in out
    assert ", 1 from an answer;" in _status_line(out, demo, demo.filed_under)
