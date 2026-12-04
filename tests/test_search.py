"""M5: probes, candidate checks, grouping and the search report, with a fake sampler."""

import shutil
from decimal import Decimal

import pytest

from spec_ledger.checks import binding_hash
from spec_ledger.cli import main
from spec_ledger.ledger import load_ledger
from spec_ledger.probes import make_probes
from spec_ledger.runner import CannotStart
from spec_ledger.sampler import Sample, build_prompt, extract_code
from spec_ledger.search import search_project, source_problem

needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

LEDGER = """\
version: 1
clauses:
  - id: c1
    text: Orders of 100 or more ship free.
    anchor: { file: shipping.md, headings: [], hash: abc }
    binding:
      call: shipping:fee
      inputs:
        total: { type: int, min: 0, max: 1000 }
      outputs:
        fee: { type: int }
      errors: [BadTotal]
CONFIRMEDexamples:
  - { id: e1, clause: c1, given: { total: 50 }, expect: { fee: 5 }, source: human }
"""
STRICT = "def fee(total):\n    return 0 if total > 100 else 5\n"
INCLUSIVE = "def fee(total):\n    return 0 if total >= 100 else 5\n"
WRONG_ON_EXAMPLE = "def fee(total):\n    return 7\n"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "shop"
    root.mkdir()
    (root / "shipping.md").write_text("Orders of 100 or more ship free.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [shipping.md]\nsource_roots: [src]\n", encoding="utf-8")
    ledger = root / "shipping.ledger.yaml"
    ledger.write_text(LEDGER.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(load_ledger(ledger).clauses[0].binding)
    ledger.write_text(LEDGER.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return root


class FakeSampler:
    """Hands out the given sources in turn, as fenced code."""

    identity = "fake"

    def __init__(self, *sources, tool_calls=()):
        self.sources = sources
        self.tool_calls = tool_calls
        self.prompts = []

    def sample(self, prompt):
        source = self.sources[len(self.prompts) % len(self.sources)]
        self.prompts.append(prompt)
        return Sample(f"Here it is.\n```python\n{source}```\n", self.tool_calls)


def binding_of(project):
    return load_ledger(project / "shipping.ledger.yaml").clauses[0].binding


def test_build_prompt_holds_the_signature_clauses_and_records_and_no_repository_code(project):
    (project / "src").mkdir()
    (project / "src" / "shipping.py").write_text("SECRET_IMPLEMENTATION = 1\n", encoding="utf-8")
    ledger = load_ledger(project / "shipping.ledger.yaml")

    prompt = build_prompt(ledger, "c1", variant=0)

    for part in ("def fee(total: int)", "Orders of 100 or more ship free.", "BadTotal", "total: 50", "fee: 5"):
        assert part in prompt
    assert "SECRET_IMPLEMENTATION" not in prompt


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("```python\nx = 1\n```", "x = 1\n"),
        ("a\n```\nx = 1\n```\nb", "x = 1\n"),
        ("no code here", None),
        ("```python\na\n```\n```python\nb\n```", None),
    ],
)
def test_extract_code_takes_exactly_one_fenced_block(text, code):
    assert extract_code(text) == code


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        pytest.param("def fee(total):\n    return 0\n", None, id="fine"),
        pytest.param("import decimal\n\ndef fee(total):\n    return 0\n", None, id="stdlib"),
        pytest.param("def fee(:\n", "parse", id="syntax"),
        pytest.param("import requests\n\ndef fee(total):\n    return 0\n", "requests", id="third-party"),
        pytest.param("def other(total):\n    return 0\n", "fee", id="missing-function"),
        pytest.param("def fee(amount):\n    return 0\n", "signature", id="wrong-signature"),
    ],
)
def test_source_problem_names_why_a_candidate_is_discarded(project, source, problem):
    found = source_problem(source, binding_of(project))

    assert found is None if problem is None else problem in found


def test_make_probes_includes_examples_boundaries_and_clause_numbers_once(project):
    ledger = load_ledger(project / "shipping.ledger.yaml")

    probes = make_probes(ledger, "c1", seed=1, budget=60)

    totals = [probe.inputs["total"] for probe in probes]
    assert totals[0] == 50
    for value in (0, 1000, 99, 100, 101):
        assert value in totals
    assert len(totals) == len(set(totals)) <= 60
    # With one input every boundary is already a variant of the example.
    assert {probe.source for probe in probes} >= {"example", "variant", "clause", "random"}


@needs_docker
def test_search_project_candidates_that_differ_give_a_disagreement(project):
    sampler = FakeSampler(STRICT, INCLUSIVE, INCLUSIVE, WRONG_ON_EXAMPLE, "def fee(:\n")

    (found,) = search_project(project, sampler, count=5)

    assert (found.state, found.usable) == ("completed", 3)
    assert [reason for reason, _ in found.discarded] == ["failed e1", "does not parse"]
    first = found.disagreements[0]
    assert first.inputs == {"total": 100}
    assert sorted((reading.shown, reading.count) for reading in first.readings) == [("fee=0", 2), ("fee=5", 1)]


@needs_docker
def test_search_project_candidates_that_agree_report_counts_not_certainty(project, capsys, monkeypatch):
    monkeypatch.setattr("spec_ledger.cli.ClaudeSampler", lambda: FakeSampler(INCLUSIVE))

    exit_code = main(["search", str(project), "--candidates", "3", "--yes"])

    assert exit_code == 0
    assert "no disagreement found with 3 candidates and" in capsys.readouterr().out


@needs_docker
def test_search_project_fewer_than_two_usable_candidates_is_not_completed(project):
    (found,) = search_project(project, FakeSampler(INCLUSIVE, "nonsense("), count=2)

    assert (found.state, found.disagreements) == ("not completed", ())


@needs_docker
def test_search_project_candidate_whose_session_used_a_tool_is_discarded(project):
    (found,) = search_project(project, FakeSampler(INCLUSIVE, tool_calls=("Read",)), count=2)

    assert (found.usable, {reason for reason, _ in found.discarded}) == (0, {"its session used a tool"})


def test_search_project_reuses_cached_samples(project, monkeypatch):
    sampler = FakeSampler("nonsense(")
    search_project(project, sampler, count=2)

    search_project(project, sampler, count=2)

    assert len(sampler.prompts) == 2


def test_main_search_without_yes_shows_the_session_count_and_stops(project, capsys, monkeypatch):
    sampler = FakeSampler(INCLUSIVE)
    monkeypatch.setattr("spec_ledger.cli.ClaudeSampler", lambda: sampler)
    monkeypatch.setattr("builtins.input", lambda prompt: "n")

    exit_code = main(["search", str(project)])

    assert (exit_code, sampler.prompts) == (1, [])
    assert "8 sessions" in capsys.readouterr().out


class Unavailable:
    identity = "none"

    def sample(self, prompt):
        raise CannotStart("not signed in")


def test_search_project_sampler_that_cannot_start_says_why(project):
    with pytest.raises(CannotStart, match="not signed in"):
        search_project(project, Unavailable(), count=2)
