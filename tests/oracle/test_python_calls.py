"""The Python kit calls methods and async functions as it calls a plain function.

A binding names a method as `module:Class.method`. A static or class method takes its own inputs. An instance
method also takes its constructor's inputs, under the constructor's own parameter names, and a new object is
built for every case. An async function or method is awaited, and what it returns or raises is judged.

A call the kit cannot make gives no result, with the reason: a guess here could verify the wrong code.

Needs Docker and the local `python:3.12-slim` image. Without Docker these are skipped, and a skipped run is
reported as not run, never as passed.

Approved by the owner. Changes need the owner's approval.
"""

import shutil
from dataclasses import dataclass

import pytest
from test_conformance import ALL_TYPES, EDGE, WRONG, declared, spec_text, with_confirmations

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.judge import binding_hash
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

SOURCE = '''\
import asyncio
import os
from dataclasses import dataclass


class Refused(Exception):
    pass


class Holder:
    def __init__(self, value):
        self.value = value

    def held(self):
        return self.value


async def echo(value):
    await asyncio.sleep(0)
    return value


class Price:
    def __init__(self, base: int, step: int = 1):
        if base < 0:
            raise Refused
        self.base = base
        self.step = step

    def plus(self, n: int) -> int:
        if n < 0:
            raise Refused
        return self.base + self.step * n

    async def plus_later(self, n: int) -> int:
        await asyncio.sleep(0)
        return self.plus(n)

    @classmethod
    def from_ten(cls, n: int) -> int:
        return cls(10).plus(n)

    @staticmethod
    def twice(n: int) -> int:
        return n * 2

    @staticmethod
    async def twice_later(n: int) -> int:
        return n * 2

    @property
    def shown(self) -> int:
        return self.base

    def clash(self, base: int) -> int:
        return base

    class Inner:
        @staticmethod
        def twice(n: int) -> int:
            return n * 2


class SalePrice(Price):
    """Takes its constructor and plus() from Price."""


@dataclass
class Rate:
    percent: int

    def of(self, n: int) -> int:
        return n * self.percent // 100


class Tally:
    """Keeps state, so a reused object would count earlier cases."""

    def __init__(self):
        self.total = 0

    def add(self, n: int) -> int:
        self.total += n
        return self.total


class AnyArguments:
    def __init__(self, *parts):
        self.parts = parts

    def twice(self, n: int) -> int:
        return n * 2


class AnyOptions:
    def __init__(self, **options):
        self.options = options

    def twice(self, n: int) -> int:
        return n * 2


async def refuse(n: int) -> int:
    raise Refused


async def never(n: int) -> int:
    await asyncio.sleep(60)
    return n


async def each(n: int):
    yield n
'''


@dataclass(frozen=True)
class Case:
    """One clause with one example. `inputs` are all ints unless `value_type` says otherwise."""

    id: str
    call: str
    given: dict
    expect: dict
    value_type: str = "int"


def out(value):
    return {"out": value}


# Every value type, through a constructor and out of a method, and through an async function.
VALUE_CASES = [
    Case(f"{form}-{value_type}-{ending}", call, {"value": given}, out(expected), value_type)
    for form, call in (("method", "calls:Holder.held"), ("async", "calls:echo"))
    for value_type in ALL_TYPES
    # WRONG differs from a type's first edge value, though for bool and enum not from its last.
    for ending, given, expected in (
        ("same", EDGE[value_type][-1], EDGE[value_type][-1]),
        ("wrong", EDGE[value_type][0], WRONG[value_type]),
    )
]

# Each form of call with its right answer. A wrong answer for each must fail.
FORMS = {
    "instance": ("calls:Price.plus", {"base": "10", "step": "3", "n": "2"}, "16"),
    "constructor-default": ("calls:Price.plus", {"base": "10", "n": "2"}, "12"),
    "inherited": ("calls:SalePrice.plus", {"base": "10", "n": "2"}, "12"),
    "dataclass": ("calls:Rate.of", {"percent": "10", "n": "200"}, "20"),
    "classmethod": ("calls:Price.from_ten", {"n": "2"}, "12"),
    "staticmethod": ("calls:Price.twice", {"n": "21"}, "42"),
    "async-function": ("calls:echo", {"value": "7"}, "7"),
    "async-method": ("calls:Price.plus_later", {"base": "10", "step": "3", "n": "2"}, "16"),
    "async-staticmethod": ("calls:Price.twice_later", {"n": "21"}, "42"),
}
FORM_CASES = [
    Case(f"{form}-{ending}", call, given, out(expected))
    for form, (call, given, right) in FORMS.items()
    for ending, expected in (("right", right), ("wrong", "999"))
]

# A listed error counts as the outcome wherever it was raised.
RAISING = {
    "method-raises": ("calls:Price.plus", {"base": "1", "n": "-1"}),
    "constructor-raises": ("calls:Price.plus", {"base": "-1", "n": "1"}),
    "async-raises": ("calls:refuse", {"n": "1"}),
}
RAISING_CASES = [Case(id_, call, given, {"raises": "Refused"}) for id_, (call, given) in RAISING.items()]

# Calls the kit does not make: no result, and the reason holds this text.
REFUSED = {
    "property": ("calls:Price.shown", {"base": "1"}, "property"),
    "name-in-both": ("calls:Price.clash", {"base": "1"}, "base"),
    "constructor-args": ("calls:AnyArguments.twice", {"n": "1"}, "*parts"),
    "constructor-kwargs": ("calls:AnyOptions.twice", {"n": "1"}, "**options"),
    "nested-class": ("calls:Price.Inner.twice", {"n": "1"}, "nested class"),
    "not-a-class": ("calls:os.getcwd", {"n": "1"}, "not a class"),
    "no-such-method": ("calls:Price.missing", {"n": "1"}, "Price.missing"),
    "no-such-class": ("calls:Missing.plus", {"n": "1"}, "Missing.plus"),
}
REFUSED_CASES = [Case(id_, call, given, out("2")) for id_, (call, given, _) in REFUSED.items()]

# Calls that start and end without an outcome to judge: an error, and the reason holds this text.
BROKEN = {
    "missing-constructor-input": ("calls:Price.plus", {"n": "1"}, "base"),
    "unknown-input": ("calls:Price.plus", {"base": "1", "n": "1", "extra": "1"}, "extra"),
    "async-over-the-time-limit": ("calls:never", {"n": "1"}, "timeout"),
    "async-generator": ("calls:each", {"n": "1"}, "async_generator"),
}
BROKEN_CASES = [Case(id_, call, given, out("1")) for id_, (call, given, _) in BROKEN.items()]

STATE = Case("state", "calls:Tally.add", {"n": "3"}, out("3"))

CASES = [*VALUE_CASES, *FORM_CASES, *RAISING_CASES, *REFUSED_CASES, *BROKEN_CASES, STATE]


def clause_text(case: Case) -> str:
    inputs = ", ".join(f"{name}: {declared(case.value_type)}" for name in case.given)
    return (
        f"  - id: {case.id}\n    text: {case.id}.\n"
        "    anchor: { file: spec.md, headings: [], hash: abc }\n"
        f"    binding:\n      call: {case.call}\n      inputs: {{ {inputs} }}\n"
        "      errors: [Refused]\n"
        f"      outputs: {{ out: {declared(case.value_type)} }}\n"
    )


def example_text(case: Case) -> str:
    given = ", ".join(f"{name}: {spec_text(case.value_type, value)}" for name, value in case.given.items())
    if "raises" in case.expect:
        expect = "raises: Refused"
    else:
        expect = f"out: {spec_text(case.value_type, case.expect['out'])}"
    return (
        f"  - {{ id: {case.id}-example, clause: {case.id}, given: {{ {given} }}, "
        f"expect: {{ {expect} }}, source: human }}\n"
    )


@pytest.fixture(scope="module")
def checks(tmp_path_factory):
    """The check of every case's clause, by clause id. One project, checked once."""
    root = tmp_path_factory.mktemp("calls")
    (root / "src").mkdir()
    (root / "src" / "calls.py").write_text(SOURCE, encoding="utf-8")
    (root / "spec.md").write_text("Calls.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text(
        "specs: [spec.md]\nsource_roots: [src]\nlimits: { case_seconds: 2 }\n", encoding="utf-8"
    )
    text = (
        "version: 1\nclauses:\n"
        + "".join(clause_text(case) for case in CASES)
        + "examples:\n"
        + "".join(example_text(case) for case in CASES)
        + "invariants:\n  - { id: state-invariant, clause: state, text: out == n }\n"
    )
    ledger = root / "spec.ledger.yaml"
    ledger.write_text(text, encoding="utf-8")
    confirmed = {clause.id: binding_hash(clause.binding) for clause in load_ledger(ledger).clauses}
    ledger.write_text(with_confirmations(text, confirmed), encoding="utf-8")
    return {check.clause: check for check in check_project(root)}


@pytest.mark.parametrize("value_type", ALL_TYPES)
@pytest.mark.parametrize("form", ["method", "async"])
def test_check_project_value_through_a_method_or_async_function_comes_back_unchanged(
    checks, form, value_type
):
    check = checks[f"{form}-{value_type}-same"]

    assert check.result == "pass", check.reason


@pytest.mark.parametrize("value_type", ALL_TYPES)
@pytest.mark.parametrize("form", ["method", "async"])
def test_check_project_wrong_value_from_a_method_or_async_function_fails(checks, form, value_type):
    check = checks[f"{form}-{value_type}-wrong"]

    assert check.result == "fail", check.reason


@pytest.mark.parametrize("form", FORMS)
def test_check_project_right_answer_passes_for_each_form_of_call(checks, form):
    check = checks[f"{form}-right"]

    assert check.result == "pass", check.reason


@pytest.mark.parametrize("form", FORMS)
def test_check_project_wrong_answer_fails_for_each_form_of_call(checks, form):
    check = checks[f"{form}-wrong"]

    assert check.result == "fail", check.reason


@pytest.mark.parametrize("raising", RAISING)
def test_check_project_listed_error_from_a_method_constructor_or_coroutine_is_the_outcome(checks, raising):
    check = checks[raising]

    assert check.result == "pass", check.reason


@pytest.mark.parametrize("refused", REFUSED)
def test_check_project_call_the_kit_does_not_make_gives_no_result_and_says_why(checks, refused):
    check = checks[refused]

    assert check.result is None
    assert REFUSED[refused][-1] in check.reason


@pytest.mark.parametrize("broken", BROKEN)
def test_check_project_call_without_an_outcome_is_an_error_and_says_why(checks, broken):
    check = checks[broken]

    assert check.result == "error"
    assert BROKEN[broken][-1] in check.reason


def test_check_project_builds_a_new_object_for_every_case(checks):
    # The invariant's cases share one process, so a reused Tally would return a running total.
    properties = checks["state"].properties

    assert properties.result == "pass", properties.reason
