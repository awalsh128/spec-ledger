"""M5: probes, candidate checks, grouping and the search report, with a fake sampler."""

import shutil
import subprocess
from decimal import Decimal

import pytest

from spec_ledger.checks import binding_hash
from spec_ledger.claude_sampler import ClaudeSampler
from spec_ledger.cli import main
from spec_ledger.ledger import load_ledger
from spec_ledger.probes import make_probes
from spec_ledger.reader import read_spec
from spec_ledger.report import report_project
from spec_ledger.runner import CannotStart
from spec_ledger.sampler import Sample, build_prompt, extract_code
from spec_ledger.search import search_project, shown_value, source_problem

needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

LEDGER = """\
version: 1
clauses:
  - id: c1
    text: Orders of 100 or more ship free.
    anchor: { file: shipping.md, headings: [], hash: HASH }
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
    anchor = read_spec("Orders of 100 or more ship free.\n").clauses[0].hash
    written = LEDGER.replace("HASH", anchor)
    ledger.write_text(written.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(load_ledger(ledger).clauses[0].binding)
    ledger.write_text(written.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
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
    assert first.inputs == {"total": "100"}
    assert sorted((reading.shown, reading.count) for reading in first.readings) == [("fee=0", 2), ("fee=5", 1)]


@needs_docker
def test_search_project_candidates_that_agree_report_counts_not_certainty(project, capsys, monkeypatch):
    monkeypatch.setattr("spec_ledger.cli.ClaudeSampler", lambda: FakeSampler(INCLUSIVE))

    exit_code = main(["search", str(project), "--candidates", "3", "--yes"])

    assert exit_code == 0
    assert "no disagreement found with 3 candidates and 200 probes compared" in capsys.readouterr().out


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


# Cases found in review of M5.

RAISES_AT_100 = "def fee(total):\n    if total == 100:\n        raise ValueError\n    return 0 if total > 100 else 5\n"
ONLY_THE_EXAMPLE = "def fee(total):\n    if total != 50:\n        raise ValueError\n    return 5\n"
REPLACED = "def fee(total):\n    return 5\nfee = None\n"
ORDER_DEPENDENT = (
    "SEEN = []\n\ndef fee(total):\n    SEEN.append(total)\n"
    "    return 5 if len(SEEN) < 5 or total < 100 else 0\n"
)


@needs_docker
def test_search_project_candidate_that_fails_on_a_probe_is_counted_there(project):
    (found,) = search_project(project, FakeSampler(INCLUSIVE, RAISES_AT_100), count=2)

    assert [(f.inputs, f.failed) for f in found.failures][:1] == [({"total": 100}, 1)]


@needs_docker
def test_search_project_counts_only_probes_where_two_candidates_answered(project):
    (found,) = search_project(project, FakeSampler(ONLY_THE_EXAMPLE), count=2)

    assert (found.compared, found.disagreements) == (1, ())
    assert found.probes > 1


@needs_docker
@pytest.mark.parametrize(
    ("source", "reason"),
    [(REPLACED, "does not run"), (ORDER_DEPENDENT, "different results")],
    ids=["function-replaced", "order-dependent"],
)
def test_search_project_unusable_candidate_is_discarded_and_the_search_goes_on(project, source, reason):
    (found,) = search_project(project, FakeSampler(source, INCLUSIVE, INCLUSIVE), count=3)

    assert found.state == "completed"
    assert [reason in why for why, _ in found.discarded] == [True]


class FailsOnce(FakeSampler):
    def sample(self, prompt):
        if not self.prompts:
            self.prompts.append(prompt)
            raise CannotStart("timed out")
        return super().sample(prompt)


@needs_docker
def test_search_project_one_failed_session_does_not_lose_the_others(project):
    (found,) = search_project(project, FailsOnce(INCLUSIVE), count=3)

    assert (found.usable, found.discarded) == (2, (("no session: timed out", 0),))


def test_search_project_reply_of_a_session_that_used_a_tool_is_not_kept(project):
    search_project(project, FakeSampler("SECRET\n", tool_calls=("Read",)), count=1)

    kept = "".join(p.read_text() for p in (project / ".spec-ledger" / "candidates").glob("*.json"))
    assert "SECRET" not in kept


def test_search_project_spec_with_record_errors_is_reported_not_skipped(project):
    ledger = project / "shipping.ledger.yaml"
    ledger.write_text(ledger.read_text() + "  - { id: e1, clause: c1, given: { total: 1 }, expect: { fee: 1 }, source: human }\n")

    (found,) = search_project(project, FakeSampler(INCLUSIVE), count=2)

    assert (found.state, found.usable) == ("not completed", 0)
    assert "e1" in found.reason


def test_make_probes_many_examples_do_not_crowd_out_the_clause_thresholds(project):
    path = project / "shipping.ledger.yaml"
    more = "".join(
        f"  - {{ id: x{n}, clause: c1, given: {{ total: {n} }}, expect: {{ fee: 5 }}, source: human }}\n"
        for n in range(200, 240)
    )
    path.write_text(path.read_text() + more)

    totals = [probe.inputs["total"] for probe in make_probes(load_ledger(path), "c1", seed=1, budget=100)]

    assert {99, 100, 101} <= set(totals)


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [("-0.00", "0", True), ("1.00000000000000000000000000001", "1", False), ("1E+1000000", "1", False)],
)
def test_shown_value_is_equal_exactly_when_the_decimals_are(first, second, same):
    assert (shown_value(Decimal(first)) == shown_value(Decimal(second))) is same


def test_sample_timed_out_session_container_is_removed(monkeypatch):
    commands = []

    def fake_run(command, **options):
        commands.append(command)
        if command[1] == "run":
            raise subprocess.TimeoutExpired(command, 1)
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    sampler = ClaudeSampler()
    sampler._image = "image"

    with pytest.raises(CannotStart):
        sampler.sample("p")

    name = commands[0][commands[0].index("--name") + 1]
    assert commands[-1] == ["docker", "rm", "--force", name]


DISMISSED = """\
decisions:
  - id: d1
    clause: c1
    outcome: either
    witness: { given: { total: 100 } }
    readings:
      - { name: free, output: { fee: 0 } }
      - { name: paid, output: { fee: 5 } }
"""


@needs_docker
def test_search_project_dismissed_disagreement_is_suppressed_where_it_was_asked(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text() + DISMISSED)

    (found,) = search_project(project, FakeSampler(STRICT, INCLUSIVE), count=2)

    assert (found.suppressed, found.disagreements) == (1, ())
    (status,) = report_project(project).clauses
    assert status.headline != "ambiguous"
    assert [question.settled for question in status.questions] == [True]


@needs_docker
def test_search_project_open_question_makes_the_clause_ambiguous_and_repeats_exactly(project):
    first = search_project(project, FakeSampler(STRICT, INCLUSIVE), count=2)
    (status,) = report_project(project).clauses

    assert search_project(project, FakeSampler(STRICT, INCLUSIVE), count=2) == first
    assert status.headline == "ambiguous"
    assert "search: searched (fake, 2 candidates" in status.line


def test_search_project_another_functions_examples_do_not_break_the_search(project):
    path = project / "shipping.ledger.yaml"
    other = (
        "  - id: c9\n    text: Names.\n    anchor: { file: shipping.md, headings: [], hash: z }\n"
        "    binding: { call: m:name, inputs: { total: { type: str } }, outputs: { name: { type: str } } }\n"
    )
    text = path.read_text().replace("examples:\n", f"{other}examples:\n")
    path.write_text(text + "  - { id: e9, clause: c9, given: { total: abc }, expect: { name: a }, source: human }\n")

    results = search_project(project, FakeSampler("nonsense("), count=2)

    assert [result.reason for result in results] == [""]


def test_make_probes_decision_with_a_malformed_witness_is_ignored(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text() + "decisions:\n  - { id: d1, clause: c1, outcome: either, witness: { given: [total] } }\n")

    assert make_probes(load_ledger(path), "c1", seed=1, budget=20)


def test_build_prompt_leaves_out_stale_decisions(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(path.read_text() + DISMISSED.replace("outcome: either", "outcome: either\n    stale: true"))

    assert "decided" not in build_prompt(load_ledger(path), "c1", variant=0)
