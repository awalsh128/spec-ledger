"""M3's done-when, in real containers, plus anchor matching and command line behavior."""

import pytest

from support import needs_docker

from spec_ledger.checks import binding_hash
from spec_ledger.cli import main
from spec_ledger.ledger import load_ledger
from spec_ledger.reader import anchor_states, read_spec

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
        "      call: maths:double\n      inputs: { n: { type: int } }\n      outputs: { out: { type: int } }\n"
        "CONFIRMED"
        "examples:\n  - { id: e1, clause: c1, given: { n: 21 }, expect: { out: 42 }, source: human }\n"
    )
    ledger.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(load_ledger(ledger).clauses[0].binding)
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


@pytest.mark.parametrize(
    ("now", "states"),
    [
        pytest.param("# A\n\nOne.\n\nTwo.\n", ["matched", "matched"], id="unchanged"),
        pytest.param("# B\n\nOne.\n\nTwo.\n", ["source_changed", "source_changed"], id="heading-renamed"),
        pytest.param("# A\n\nOne, edited.\n\nTwo.\n", ["source_changed", "matched"], id="one-edited"),
        pytest.param("# A\n\nUno.\n\nDos.\n", ["orphaned", "orphaned"], id="both-replaced"),
        pytest.param("# A\n\nTwo.\n", ["orphaned", "matched"], id="one-removed"),
    ],
)
def test_anchor_states_say_what_happened_to_each_clause(now, states):
    anchors = [(c.headings, c.hash) for c in read_spec("# A\n\nOne.\n\nTwo.\n").clauses]

    assert anchor_states(anchors, read_spec(now)) == states
