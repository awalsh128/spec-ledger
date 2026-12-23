"""The command line, and the milestones' end-to-end scenarios."""

import subprocess
from importlib.metadata import version

import pytest

from spec_ledger import cli
from spec_ledger.ambiguity.grouping import ReadingGroup
from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.search import COMPLETED, Disagreement, SearchResult
from spec_ledger.cli import QUESTIONS_SHOWN, main, print_search
from spec_ledger.judging.checks import binding_hash
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec
from support import (
    BINDING,
    DEMO_EXAMPLE,
    INVARIANT,
    NeverStartsFirst,
    Project,
    double,
    first_binding,
    needs_docker,
    right,
)


def test_main_read_prints_clauses_and_skipped_blocks(tmp_path, capsys):
    spec = tmp_path / "pricing.md"
    spec.write_text("# Pricing\n\n- Coupons stack.\n\n```\ncode\n```\n", encoding="utf-8")

    exit_code = main(["read", str(spec)])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "line 3  Pricing\n    Coupons stack." in output
    assert "skipped line 5: code block" in output


def test_main_read_missing_file_reports_it_and_fails(tmp_path, capsys):
    exit_code = main(["read", str(tmp_path / "absent.md")])

    assert exit_code == 1
    assert "absent.md" in capsys.readouterr().err


def test_main_read_does_not_change_the_spec(tmp_path):
    spec = tmp_path / "pricing.md"
    spec.write_bytes(b"- Coupons stack.\r\n")

    main(["read", str(spec)])

    assert spec.read_bytes() == b"- Coupons stack.\r\n"


def test_main_read_prints_an_anchor_that_loads_in_a_ledger(tmp_path, capsys):
    spec = tmp_path / "pricing.md"
    spec.write_text("# Pricing: [gold]\n\n- Coupons stack.\n", encoding="utf-8")
    main(["read", str(spec)])
    output = capsys.readouterr().out
    anchor = next(line.strip() for line in output.splitlines() if line.strip().startswith("anchor:"))
    ledger_path = tmp_path / "pricing.ledger.yaml"
    ledger_path.write_text(f"version: 1\nclauses:\n  - id: c1\n    text: t\n    {anchor}\n", encoding="utf-8")

    loaded = load_ledger(ledger_path).clauses[0].anchor

    assert loaded.file == "pricing.md"
    assert loaded.headings == ("Pricing: [gold]",)
    assert loaded.hash == read_spec(spec.read_text(encoding="utf-8")).clauses[0].hash


def test_main_read_shows_a_clarification_the_spec_asks_for(tmp_path, capsys):
    spec = tmp_path / "retention.md"
    spec.write_text("- Data is kept for [NEEDS CLARIFICATION: how\n  long?].\n", encoding="utf-8")

    main(["read", str(spec)])

    assert "    needs clarification: how long?\n" in capsys.readouterr().out


def test_main_read_shows_the_rule_a_sub_item_belongs_to(tmp_path, capsys):
    spec = tmp_path / "refunds.md"
    spec.write_text("- Refuse when:\n  - it was used.\n", encoding="utf-8")

    main(["read", str(spec)])

    assert "    under: Refuse when:\n    it was used." in capsys.readouterr().out


@pytest.mark.parametrize(("arguments", "expected"), [([], 0), (["--strict"], 1)], ids=["default", "strict"])
def test_main_check_unchecked_clause_fails_only_when_strict(tmp_path, arguments, expected):
    (tmp_path / "src").mkdir()
    (tmp_path / "pricing.md").write_text("Rule.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [pricing.md]\nsource_roots: [src]\n", encoding="utf-8")

    exit_code = main(["check", str(tmp_path), *arguments])

    assert exit_code == expected


def test_main_check_names_an_unread_lock_even_beside_uv_lock(tmp_path, capsys):
    (tmp_path / "src").mkdir()
    (tmp_path / "pricing.md").write_text("Rule.\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text("specs: [pricing.md]\nsource_roots: [src]\n", encoding="utf-8")
    for name in ("uv.lock", "poetry.lock"):
        (tmp_path / name).write_text("", encoding="utf-8")

    main(["check", str(tmp_path)])

    assert "Not used: poetry.lock" in capsys.readouterr().out


# The questions shown, at three points around QUESTIONS_SHOWN.
@pytest.mark.parametrize(("open_questions", "shown"), [(2, 2), (3, 3), (4, 3)], ids=["below", "at", "above"])
def test_print_search_shows_at_most_the_first_questions(capsys, open_questions, shown):
    found = tuple(
        Disagreement({"n": str(n)}, (ReadingGroup("a", {}, 1), ReadingGroup("b", {}, 1)), 1)
        for n in range(open_questions)
    )
    assert QUESTIONS_SHOWN == 3

    print_search(SearchResult("a.md", "c1", COMPLETED, usable=2, probes=4, disagreements=found), "off")

    printed = capsys.readouterr().out
    assert f"{open_questions} open question(s), showing {shown}" in printed
    assert printed.count("probes]") == shown


def write_ledger(root, output="{ type: int }", expect="42", more="", n="21", input_type="{ type: int }"):
    path = root / "maths.ledger.yaml"
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        "    anchor: { file: maths.md, headings: [], hash: abc }\n    binding:\n"
        f"      call: maths:double\n      inputs: {{ n: {input_type} }}\n"
        f"      outputs: {{ out: {output} }}\n      errors: [TypeError]\n"
        "CONFIRMED"
        "examples:\n"
        f"  - {{ id: e1, clause: c1, given: {{ n: {n} }}, expect: {{ out: {expect} }}, source: human }}\n"
        f"{more}"
    )
    path.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(path))
    path.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return load_ledger(path)


@pytest.fixture
def project(tmp_path):
    def make(source, **ledger):
        root = tmp_path / "project"
        (root / "src").mkdir(parents=True)
        (root / "src" / "maths.py").write_text(source, encoding="utf-8")
        (root / "maths.md").write_text("Doubling doubles.\n", encoding="utf-8")
        (root / "spec-ledger.yaml").write_text(
            "specs: [maths.md]\nsource_roots: [src]\nlimits: { case_seconds: 1 }\n", encoding="utf-8"
        )
        write_ledger(root, **ledger)
        return root

    return make


@pytest.mark.parametrize(("arguments", "expected"), [([], 0), (["--strict"], 1)], ids=["default", "strict"])
def test_main_check_pass_with_an_unchecked_field_fails_only_when_strict(tmp_path, arguments, expected):
    project = Project(tmp_path / "project")
    project.write(examples=DEMO_EXAMPLE.replace(", discount: 56.00", ""))

    exit_code = cli.main(["check", str(project.root), *arguments], runner=right())

    assert exit_code == expected


def write_project(root, source, invariant="out == n * 2", input_type="{ type: int, min: 0, max: 1000000 }"):
    (root / "src").mkdir(parents=True)
    (root / "src" / "maths.py").write_text(source, encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [maths.md]\nsource_roots: [src]\n", encoding="utf-8")
    (root / "maths.md").write_text("Doubling doubles.\n", encoding="utf-8")
    anchor = read_spec("Doubling doubles.\n").clauses[0].hash
    ledger = root / "maths.ledger.yaml"
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        f"    anchor: {{ file: maths.md, headings: [], hash: {anchor} }}\n    binding:\n"
        "      call: maths:double\n"
        f"      inputs: {{ n: {input_type} }}\n      outputs: {{ out: {{ type: int }} }}\n"
        f"CONFIRMEDinvariants:\n  - {{ id: i1, clause: c1, text: '{invariant}' }}\n"
    )
    ledger.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(ledger))
    ledger.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return root


@needs_docker
# An end-to-end scenario by design: milestone M4's done-when, so it acts several times.
def test_check_property_failure_in_a_container_is_shrunk_replayed_and_cleared(tmp_path, capsys):
    root = write_project(tmp_path / "demo", "def double(n):\n    return n * 2 + (n > 10)\n")

    assert main(["check", "--strict", str(root)]) == 1
    shown = capsys.readouterr().out
    (root / "src" / "maths.py").write_text("def double(n):\n    return n * 2\n", encoding="utf-8")
    fixed = main(["check", "--strict", str(root)])
    main(["report", str(root)])

    assert "invariants: fail" in shown
    assert fixed == 0
    assert "property-checked" in capsys.readouterr().out
    assert "failures: []" in (root / "maths.failures.yaml").read_text()


@pytest.mark.parametrize(("arguments", "expected"), [([], 0), (["--strict"], 1)], ids=["default", "strict"])
def test_main_check_strict_fails_when_accepted_examples_did_not_run(tmp_path, arguments, expected):
    project = Project(tmp_path / "project")
    example = "  - { id: e1, clause: c1, given: { n: 1 }, expect: { out: 2 }, source: human }\n"
    project.write(examples=example, binding=BINDING, more=INVARIANT)

    exit_code = cli.main(["check", str(project.root), *arguments], runner=NeverStartsFirst(double))

    assert exit_code == expected


RIGHT = "from helper import factor\n\ndef double(n):\n    return n * factor()\n"


@pytest.fixture
def demo(tmp_path):
    root = tmp_path / "demo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "maths.py").write_text(RIGHT, encoding="utf-8")
    (root / "src" / "helper.py").write_text("def factor():\n    return 2\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [maths.md]\nsource_roots: [src]\n", encoding="utf-8")
    (root / "maths.md").write_text("Doubling doubles.\n", encoding="utf-8")
    anchor = read_spec("Doubling doubles.\n").clauses[0].hash
    ledger = root / "maths.ledger.yaml"
    text = (
        "version: 1\nclauses:\n  - id: c1\n    text: Doubling doubles.\n"
        f"    anchor: {{ file: maths.md, headings: [], hash: {anchor} }}\n    binding:\n"
        "      call: maths:double\n"
        "      inputs: { n: { type: int } }\n      outputs: { out: { type: int } }\n"
        "CONFIRMED"
        "examples:\n  - { id: e1, clause: c1, given: { n: 21 }, expect: { out: 42 }, source: human }\n"
    )
    ledger.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(ledger))
    ledger.write_text(text.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return root


@needs_docker
# An end-to-end scenario by design: milestone M3's done-when, so it acts several times.
def test_report_demo_goes_verified_out_of_date_failing_and_stays_failing(demo, capsys):
    def output_of(*command):
        exit_code = main([*command, str(demo)])
        return exit_code, capsys.readouterr().out

    output_of("check")
    assert "c1: example-verified: 1 of 1" in output_of("report")[1]

    (demo / "src" / "helper.py").write_text("def factor():\n    return 2  # same\n", encoding="utf-8")
    assert "out of date, changed: code" in output_of("report")[1]

    (demo / "src" / "helper.py").write_text("def factor():\n    return 3\n", encoding="utf-8")
    assert output_of("check")[0] == 1
    assert output_of("report")[1].startswith("maths.md c1: failing")

    (demo / "src" / "helper.py").write_text("def factor():\n    return 3  # still\n", encoding="utf-8")
    exit_code, out = output_of("report")
    assert (exit_code, out.startswith("maths.md c1: failing")) == (1, True)


@needs_docker
def test_report_without_changes_after_a_second_check_stays_verified(demo, capsys):
    main(["check", str(demo)])
    main(["check", str(demo)])

    exit_code = main(["report", str(demo), "--fresh"])

    assert exit_code == 0
    assert "example-verified" in capsys.readouterr().out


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


INCLUSIVE = "def fee(total):\n    return 0 if total >= 100 else 5\n"


@pytest.fixture
def shop(tmp_path):
    root = tmp_path / "shop"
    root.mkdir()
    (root / "shipping.md").write_text("Orders of 100 or more ship free.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text("specs: [shipping.md]\nsource_roots: [src]\n", encoding="utf-8")
    ledger = root / "shipping.ledger.yaml"
    anchor = read_spec("Orders of 100 or more ship free.\n").clauses[0].hash
    written = LEDGER.replace("HASH", anchor)
    ledger.write_text(written.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(first_binding(ledger))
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


@pytest.mark.parametrize(("agent", "times"), [("copilot", 1), ("codex", 1), ("claude", 0)])
def test_main_search_says_once_that_an_agent_is_untried(shop, capsys, monkeypatch, agent, times):
    monkeypatch.setattr("spec_ledger.cli.AgentSampler", lambda choice: FakeSampler(INCLUSIVE))
    monkeypatch.setattr("builtins.input", lambda _: "n")

    main(["search", str(shop), "--agent", agent, "--model", "m"])

    assert capsys.readouterr().out.count("not yet tried with a real account") == times


def test_main_places_that_offer_an_agent_say_which_is_untried(tmp_path, capsys):
    (tmp_path / "src").mkdir()
    (tmp_path / "a.md").write_text("Gold members get 10% off.\n", encoding="utf-8")

    main(["init", str(tmp_path), "--spec", "a.md", "--source", "src"])
    init_text = capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["search", "--help"])
    help_text = " ".join(capsys.readouterr().out.split())

    for text in (init_text, help_text):
        for label in ("GitHub Copilot CLI", "Codex CLI"):
            assert f"{label} is not yet tried with a real account." in text


def test_main_search_without_yes_shows_the_session_count_and_stops(shop, capsys, monkeypatch):
    sampler = FakeSampler(INCLUSIVE)
    monkeypatch.setattr("spec_ledger.cli.AgentSampler", lambda choice: sampler)
    monkeypatch.setattr("builtins.input", lambda prompt: "n")

    exit_code = main(["search", str(shop)])

    assert (exit_code, sampler.prompts) == (1, [])
    assert "8 sessions" in capsys.readouterr().out


def test_main_report_unreadable_spec_prints_an_error_line_not_a_record_error(tmp_path, capsys):
    project = Project(tmp_path / "project")
    project.spec.write_bytes(b"\xff\xfe")

    code = main(["report", str(project.root)], runner=right())

    assert code != 0
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.startswith(f"error: {project.spec}: cannot be read")] != []
    assert not any(line.startswith("record error") for line in lines)


def test_main_check_docker_cannot_start_prints_why_and_exits_non_zero(tmp_path, capsys):
    class NoDocker(type(right())):
        def environment_hash(self):
            raise cli.CannotStart("Docker is not available")

    project = Project(tmp_path / "project")
    runner = NoDocker(*right().replies)

    exit_code = cli.main(["check", str(project.root)], runner=runner)

    assert exit_code == 1
    assert "error: cannot run checks: Docker is not available" in capsys.readouterr().out


def test_main_version_prints_only_the_package_version(capsys):
    with pytest.raises(SystemExit) as exited:
        main(["--version"])

    assert exited.value.code == 0
    assert capsys.readouterr().out == f"{version('spec-ledger')}\n"


@pytest.fixture
def after_the_setup_page(shop, monkeypatch):
    """`start` as it goes on once the person closes the Set up page and says yes to signing in, then no to the
    search. Returns the project and the processes started."""
    commands = []

    def fake_run(command, **options):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, b"", b"")

    class ClosedPage:
        url = "http://127.0.0.1/?token=t"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def serve_forever(self):
            raise KeyboardInterrupt

    answers = iter(["y", "n"])
    monkeypatch.setattr("spec_ledger.cli.run_doctor", lambda *_: [])
    monkeypatch.setattr("spec_ledger.cli.make_server", lambda *_, **__: ClosedPage())
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(subprocess, "run", fake_run)
    return shop, commands


def test_main_start_builds_the_agent_image_before_the_sign_in_that_needs_it(after_the_setup_page):
    project, commands = after_the_setup_page

    main(["start", str(project)])

    docker = [command[:2] for command in commands if command[0] == "docker"]
    assert docker == [["docker", "build"], ["docker", "run"]]


def test_main_sign_in_without_a_flag_uses_the_configured_agent(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.md").write_text("x\n", encoding="utf-8")
    (tmp_path / "spec-ledger.yaml").write_text(
        "specs: [a.md]\nsource_roots: [src]\nsampler: { agent: nobody }\n", encoding="utf-8"
    )
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: pytest.fail("a process was started"))

    exit_code = main(["sign-in", str(tmp_path)])

    assert exit_code == 1
    assert "unknown agent nobody" in capsys.readouterr().err
