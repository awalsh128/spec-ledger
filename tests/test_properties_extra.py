"""M4 behavior beyond the owner-approved oracle tests: containers, shrinking and the command line."""


import pytest

from support import needs_docker

from spec_ledger.checks import binding_hash
from spec_ledger.cli import main
from spec_ledger.generator import generate_cases, list_domain
from spec_ledger.ledger import load_ledger
from spec_ledger.reader import read_spec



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
        f"      call: maths:double\n      inputs: {{ n: {input_type} }}\n      outputs: {{ out: {{ type: int }} }}\n"
        f"CONFIRMEDinvariants:\n  - {{ id: i1, clause: c1, text: '{invariant}' }}\n"
    )
    ledger.write_text(text.replace("CONFIRMED", ""), encoding="utf-8")
    digest = binding_hash(load_ledger(ledger).clauses[0].binding)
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


@pytest.mark.parametrize(
    "input_type",
    [
        "{ type: bool }",
        "{ type: decimal, places: 2, min: -1.5, max: 1.5 }",
        "{ type: float, places: 3, max: 0 }",
        "{ type: date, min: 2026-01-01, max: 2026-12-31 }",
        "{ type: datetime }",
        "{ type: str }",
        "{ type: list, items: { type: int, min: 5 } }",
        "{ type: record, fields: { a: { type: bool }, b: { type: optional, of: { type: str } } } }",
        "{ type: optional, of: { type: enum, values: [x, y] } }",
    ],
)
def test_generate_cases_stay_in_the_domain_and_read_back_from_their_written_form(tmp_path, input_type):
    from spec_ledger.generator import to_written
    from spec_ledger.values import parse_value

    root = write_project(tmp_path / "p", "", invariant="True", input_type=input_type)
    binding = load_ledger(root / "maths.ledger.yaml").clauses[0].binding

    cases = generate_cases(binding, seed=3, count=60)

    value_type = binding.inputs["n"]
    assert cases
    for case in cases:
        assert parse_value(value_type, to_written(case["n"])) == case["n"]
        if value_type.min is not None:
            assert case["n"] >= parse_value(value_type, value_type.min)
        if value_type.max is not None:
            assert case["n"] <= parse_value(value_type, value_type.max)


@pytest.mark.parametrize(
    ("input_type", "size"),
    [("{ type: int, min: 1, max: 99 }", 99), ("{ type: int, min: 1, max: 100 }", None), ("{ type: str }", None)],
)
def test_list_domain_lists_only_domains_smaller_than_a_hundred(tmp_path, input_type, size):
    root = write_project(tmp_path / "p", "", invariant="True", input_type=input_type)

    domain = list_domain(load_ledger(root / "maths.ledger.yaml").clauses[0].binding)

    assert (None if domain is None else len(domain)) == size
