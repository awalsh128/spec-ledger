"""Merging, ranking and shrinking over fixed candidate behaviour."""

import pytest

from spec_ledger.ambiguity.grouping import SHRINK_ROUNDS, Split, merge, simpler_values
from spec_ledger.spec.ledger import Binding
from spec_ledger.spec.values import ValueType

BINDING = Binding(
    call="m:f",
    inputs={"n": ValueType("int", min="0", max="1000")},
    outputs={"fee": ValueType("int")},
    errors=(),
    confirmed=None,
)


def split(n, *fees):
    shown = tuple(None if fee is None else f"fee={fee}" for fee in fees)
    return Split({"n": n}, shown, tuple(None if fee is None else {"fee": fee} for fee in fees))


def test_merge_same_grouping_and_fields_become_one_with_the_shortest_witness():
    (merged,) = merge([split(500, 0, 5), split(7, 0, 5), split(3, 1, 1)])

    assert (merged.witness.inputs, merged.probes) == ({"n": 7}, 2)


def test_merge_ranks_by_probe_share_then_by_even_split():
    lone = [split(1, 0, 0, 0, 5)]
    even = [split(2, 0, 0, 5, 5)]
    common = [split(3, 0, 5, 0, 0), split(4, 0, 5, 0, 0)]

    ranked = merge(lone + even + common)

    assert [m.witness.inputs["n"] for m in ranked] == [3, 2, 1]
    assert merge(common + even + lone) == ranked


def test_shrink_finds_a_simpler_input_that_divides_the_candidates_the_same_way():
    def split_all(inputs):
        def split_one(i):
            n = i["n"]
            assert isinstance(n, int)
            return split(n, 0, 5 if n >= 100 else 0)

        return [split_one(i) for i in inputs]

    small = split(873, 0, 5).shrink(BINDING, [{"n": 50}], split_all)

    n = small.inputs["n"]
    assert isinstance(n, int)
    assert 100 <= n < 873
    assert small.groups == split(873, 0, 5).groups


def test_shrink_keeps_the_original_when_nothing_simpler_divides_them():
    original = split(873, 0, 5)

    assert original.shrink(BINDING, [], lambda inputs: [split(i["n"], 0, 0) for i in inputs]) == original


@pytest.mark.parametrize("value", [0, 1, 7, 1000])
def test_simpler_values_stay_in_the_domain_and_never_return_the_value(value):
    found = simpler_values(BINDING.inputs["n"], value, [2000])

    assert all(0 <= each <= 1000 and each != value for each in found)


def test_simpler_values_of_a_whole_number_are_round_ones_first_unless_only_halves_are_asked_for():
    value_type = BINDING.inputs["n"]

    assert simpler_values(value_type, 873, []) == [0, 1, 10, 100, 1000, 436, 872]
    assert simpler_values(value_type, 873, [], halve_ints=True) == [0, 436]


@pytest.mark.parametrize(
    "smaller",
    [pytest.param((0, 5, None), id="a-crash-in-place-of-a-reading"), pytest.param((0, 5, 5), id="merged")],
)
def test_shrink_rejects_an_input_that_loses_a_reading(smaller):
    original = split(873, 0, 5, 10)

    found = original.shrink(BINDING, [], lambda inputs: [split(i["n"], *smaller) for i in inputs])

    assert found == original


def test_shrink_rejects_an_input_where_other_fields_differ():
    def other_field(inputs):
        shown = ("tax=0", "tax=5")
        return [Split(i, shown, ({"tax": 0}, {"tax": 5})) for i in inputs]

    original = split(873, 0, 5)

    assert original.shrink(BINDING, [], other_field) == original


# The round cap at three points; one step per round, and two rounds are needed to reach 0 from 2.
@pytest.mark.parametrize(("rounds", "reached"), [(1, 1), (2, 0), (3, 0)], ids=["below", "at", "above"])
def test_shrink_goes_no_further_than_the_rounds_allowed(rounds, reached):
    binding = Binding("m:f", {"n": ValueType("int")}, {"out": ValueType("int")}, (), None)
    witness = Split({"n": 2}, ("1", "2"), ({"out": "1"}, {"out": "2"}))
    best = [2]

    def one_step_down(inputs):
        for each in inputs:
            if each["n"] == best[0] - 1:
                best[0] -= 1
                return [Split(each, witness.shown, witness.outputs)]
        return []

    found = witness.shrink(binding, [], one_step_down, rounds=rounds)

    assert found.inputs == {"n": reached}


def test_shrink_rounds_shipped_value():
    assert SHRINK_ROUNDS == 20
