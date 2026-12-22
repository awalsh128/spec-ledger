"""The inputs a search tries."""

from decimal import Decimal

import pytest

from spec_ledger.ambiguity.probes import make_probes
from spec_ledger.judging.checks import binding_hash
from spec_ledger.spec.ledger import load_ledger
from spec_ledger.spec.reader import read_spec
from support import first_binding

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
    digest = binding_hash(first_binding(ledger))
    ledger.write_text(written.replace("CONFIRMED", f"      confirmed: {digest}\n"), encoding="utf-8")
    return root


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


def test_make_probes_many_examples_do_not_crowd_out_the_clause_thresholds(project):
    path = project / "shipping.ledger.yaml"
    more = "".join(
        f"  - {{ id: x{n}, clause: c1, given: {{ total: {n} }}, expect: {{ fee: 5 }}, source: human }}\n"
        for n in range(200, 240)
    )
    path.write_text(path.read_text() + more)

    totals = [probe.inputs["total"] for probe in make_probes(load_ledger(path), "c1", seed=1, budget=100)]

    assert {99, 100, 101} <= set(totals)


def test_make_probes_decision_with_a_malformed_witness_is_ignored(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(
        path.read_text()
        + "decisions:\n  - { id: d1, clause: c1, outcome: either, witness: { given: [total] } }\n"
    )

    assert make_probes(load_ledger(path), "c1", seed=1, budget=20)


def test_make_probes_keeps_the_input_a_stale_pick_answered(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(
        path.read_text()
        + "  - { id: e2, clause: c1, given: { total: 537 }, expect: { fee: 0 }, source: 'decision:d1' }\n"
        + "decisions:\n  - { id: d1, clause: c1, outcome: picked, witness: e2, stale: 'true' }\n"
    )

    probes = make_probes(load_ledger(path), "c1", seed=1, budget=60)

    assert 537 in [probe.inputs["total"] for probe in probes]


def test_make_probes_leaves_out_a_stale_input_outside_the_domain(project):
    path = project / "shipping.ledger.yaml"
    path.write_text(
        path.read_text()
        + "  - { id: e2, clause: c1, given: { total: 5000 }, expect: { fee: 0 }, source: 'decision:d1' }\n"
        + "decisions:\n  - { id: d1, clause: c1, outcome: picked, witness: e2, stale: 'true' }\n"
    )

    probes = make_probes(load_ledger(path), "c1", seed=1, budget=60)

    assert max(probe.inputs["total"] for probe in probes) <= 1000


def test_make_probes_leaves_out_a_stale_input_with_too_many_decimal_places(project):
    # Regression: PR 26 re-review. Only min and max were applied.
    path = project / "shipping.ledger.yaml"
    path.write_text(
        path.read_text().replace(
            "total: { type: int, min: 0, max: 1000 }", "total: { type: decimal, places: 2, min: 0, max: 10 }"
        )
        + "  - { id: e2, clause: c1, given: { total: 1.23456 }, expect: { fee: 0 }, source: 'decision:d1' }\n"
        + "decisions:\n  - { id: d1, clause: c1, outcome: picked, witness: e2, stale: 'true' }\n"
    )
    path.write_text(path.read_text().replace("total: 50 }", "total: 5 }"))

    probes = make_probes(load_ledger(path), "c1", seed=1, budget=60)

    assert Decimal("1.23456") not in [probe.inputs["total"] for probe in probes]


@pytest.mark.parametrize(
    ("declared", "places"),
    [
        ("{ type: decimal, places: 2, min: 0, max: 10 }", 2),
        ("{ type: decimal, places: 0, min: 0, max: 10 }", 0),
        ("{ type: optional, of: { type: decimal, places: 2, min: 0, max: 10 } }", 2),
        ("{ type: list, items: { type: decimal, places: 2, min: 0, max: 10 } }", 2),
    ],
)
def test_make_probes_stays_within_the_declared_places(project, declared, places):
    # Q-193: no pick can record an input with more places than declared.
    path = project / "shipping.ledger.yaml"
    text = path.read_text().split("examples:")[0].replace("{ type: int, min: 0, max: 1000 }", declared)
    path.write_text(text.replace("Orders of 100 or more", "Orders of 5.12345 or more"))

    probes = make_probes(load_ledger(path), "c1", seed=1, budget=200)

    values = [probe.inputs["total"] for probe in probes]
    numbers = [n for v in values for n in (v if isinstance(v, list) else [v]) if n is not None]
    assert numbers
    assert all(n == round(n, places) for n in numbers)


def test_make_probes_tries_both_sides_of_a_threshold_finer_than_the_declared_places(project):
    path = project / "shipping.ledger.yaml"
    text = path.read_text().split("examples:")[0]
    text = text.replace("{ type: int, min: 0, max: 1000 }", "{ type: decimal, places: 0, min: 0, max: 1000 }")
    path.write_text(text.replace("Orders of 100 or more", "Orders above 512.5"))

    probes = make_probes(load_ledger(path), "c1", seed=1, budget=60)

    assert {512, 513} <= {probe.inputs["total"] for probe in probes if probe.source == "clause"}


def test_make_probes_bound_finer_than_the_places_does_not_empty_the_other_fields(project):
    path = project / "shipping.ledger.yaml"
    text = (
        path.read_text()
        .split("examples:")[0]
        .replace(
            "total: { type: int, min: 0, max: 1000 }\n",
            "total: { type: decimal, places: 2, min: 1.001, max: 100 }\n"
            "        weight: { type: int, min: 0, max: 1000 }\n",
        )
    )
    path.write_text(text)

    probes = make_probes(load_ledger(path), "c1", seed=1, budget=60)

    assert {99, 100, 101} <= {probe.inputs["weight"] for probe in probes if probe.source == "clause"}
