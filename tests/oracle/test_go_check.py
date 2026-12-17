"""`check` runs bindings to Go functions through the Go kit.

The same end-to-end shape as test_cpp_check.py: a real module, the pinned `golang` image, one result per
clause. The image build downloads the modules go.mod names, with the network. Compiling and running have none.
Each case runs in a process of its own, so a panic, an exit or a timeout is an error for that case alone.

Needs Docker, the pinned image already pulled locally, and network access for the image build. Without Docker
these are skipped, and a skipped run is reported as not run, never as passed.

Approved by the owner. Changes need the owner's approval.
"""

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from spec_ledger.judging.checks import check_project
from spec_ledger.judging.evidence import load_evidence
from spec_ledger.judging.judge import binding_hash
from spec_ledger.spec.ledger import load_ledger

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

GO_MOD = """\
module example.com/shop

go 1.24

require github.com/shopspring/decimal v1.4.0
"""

GO_SUM = """\
github.com/shopspring/decimal v1.4.0 h1:bxl37RwXBklmTi0C79JfXCEBD1cqqHt0bbgBAGFp81k=
github.com/shopspring/decimal v1.4.0/go.mod h1:gawqmDU56v4yIKSwfBSFip1HdCCXN8/+DMd9qYNcwME=
"""

VERSION_GO = """\
package shop

func Next(x int) int { return x + 1 }
"""

RATES_GO = """\
package rates

func Doubled(amount int) int { return 2 * amount }
"""

# Importable only from inside deep/, so no program at the top of the module can call it.
BURIED_GO = """\
package buried

func Same(x int) int { return x }
"""

# One function with a file for each system, as Go projects write it.
LIMIT_LINUX_GO = "package pricing\n\nfunc Limit(x int) int { return x }\n"
LIMIT_WINDOWS_GO = "package pricing\n\nfunc Limit(x int) int { return -x }\n"

PRICING_GO = """\
package pricing

import (
	"errors"
	"fmt"
	"math/big"
	"net"
	"os"
	"time"

	"example.com/shop/internal/rates"
	"github.com/shopspring/decimal"
)

// Output written while the package loads must not reach the protocol.
func init() { fmt.Println("loading") }

var ErrExpired = errors.New("the coupon has expired")

type LimitError struct{ Max int }

func (e *LimitError) Error() string { return fmt.Sprintf("over %d", e.Max) }

type Level int

const (
	Low Level = iota
	High
)

type Cart struct{}

type Line struct {
	SKU   string `json:"sku"`
	Count int
}

func Price(subtotal, coupon int) int {
	fmt.Println("pricing")
	return subtotal - coupon
}

func Twice(amount int) int { return rates.Doubled(amount) }

func Redeem(days int) (int, error) {
	switch {
	case days > 30:
		return 0, fmt.Errorf("redeem: %w", ErrExpired)
	case days > 20:
		return 0, &LimitError{Max: 20}
	case days < 0:
		return 0, errors.New("days is negative")
	}
	return days, nil
}

func Panics(x int) int {
	if x == 0 {
		panic("no items")
	}
	return x
}

func PanicsElsewhere(x int) int {
	if x == 0 {
		go func() { panic("lost worker") }()
		time.Sleep(time.Second)
	}
	return x
}

func Exits(x int) int {
	if x == 0 {
		os.Exit(0)
	}
	return x
}

func Spins(x int) int {
	for x == 0 {
	}
	return x
}

func Reach() string {
	connection, err := net.DialTimeout("tcp", "example.com:80", time.Second)
	if err != nil {
		return "blocked"
	}
	connection.Close()
	return "reached"
}

func (c Cart) Size(x int) int { return x }

func Same[T any](x T) T { return x }

func hidden(x int) int { return x }

func Tax(net *big.Rat) *big.Rat { return new(big.Rat).Mul(net, big.NewRat(6, 5)) }

func Third(net *big.Rat) *big.Rat { return new(big.Rat).Quo(net, big.NewRat(3, 1)) }

func Vat(net decimal.Decimal) decimal.Decimal { return net.Mul(decimal.RequireFromString("1.2")) }

func Half(x float64) float64 { return x / 2 }

func NextDay(day time.Time) time.Time { return day.AddDate(0, 0, 1) }

func NextHour(at time.Time) time.Time { return at.Add(time.Hour) }

func Nanosecond(at time.Time) time.Time { return at.Add(time.Nanosecond) }

func Small(x int8) int8 { return x }

func Unsigned(x uint) uint { return x }

func Narrow(x float32) float32 { return x }

func Count(stock map[string]int) int { return len(stock) }

func Raise(level Level) Level { return High }

func Nothing(x int) []string { return nil }

func Joined(parts ...string) int { return len(parts) }

func Reorder(line Line) Line { return Line{SKU: line.SKU, Count: line.Count + 1} }

func Missing(x int) *big.Rat { return nil }

func Garbled(x int) string { return "\\xff" }
"""

SOURCES = {
    "go.mod": GO_MOD,
    "go.sum": GO_SUM,
    "version.go": VERSION_GO,
    "internal/rates/rates.go": RATES_GO,
    "deep/internal/buried/buried.go": BURIED_GO,
    "pricing/pricing.go": PRICING_GO,
    "pricing/limit_linux.go": LIMIT_LINUX_GO,
    "pricing/limit_windows.go": LIMIT_WINDOWS_GO,
}

INT = {"type": "int"}
STR = {"type": "str"}
DECIMAL = {"type": "decimal"}
DATE = {"type": "date"}
DATETIME = {"type": "datetime"}
LINE = {"type": "record", "fields": {"sku": STR, "Count": INT}}


@dataclass(frozen=True)
class Case:
    """One clause: its binding, its examples as (given, expect) pairs, and the result `check` must give. Values
    are written as text, as the ledger holds them. `reason` is text the clause's reason must contain."""

    clause: str
    call: str
    inputs: dict
    output: dict
    examples: list[tuple[dict, dict]]
    result: str | None
    reason: str = ""
    errors: list[str] = field(default_factory=list)


def given_x(value: str, expected: str) -> tuple[dict, dict]:
    return ({"x": value}, {"out": expected})


X = {"x": INT}
DAYS = {"days": INT}
REDEEM_ERRORS = ["ErrExpired", "LimitError"]

CASES = [
    # Calls: a package in a folder, under internal/, and at the top of the module.
    Case(
        "right",
        "pricing:Price",
        {"subtotal": INT, "coupon": INT},
        INT,
        [({"subtotal": "10", "coupon": "3"}, {"out": "7"})],
        "pass",
    ),
    Case(
        "wrong",
        "pricing:Price",
        {"subtotal": INT, "coupon": INT},
        INT,
        [({"subtotal": "10", "coupon": "3"}, {"out": "8"})],
        "fail",
    ),
    Case(
        "internal",
        "internal/rates:Doubled",
        {"amount": INT},
        INT,
        [({"amount": "4"}, {"out": "8"})],
        "pass",
    ),
    Case("top", ".:Next", X, INT, [given_x("1", "2")], "pass"),
    Case("imports", "pricing:Twice", {"amount": INT}, INT, [({"amount": "4"}, {"out": "8"})], "pass"),
    Case("per-system", "pricing:Limit", X, INT, [given_x("1", "1")], "pass"),
    Case("no-network", "pricing:Reach", {}, STR, [({}, {"out": "blocked"})], "pass"),
    # What cannot be called does not start, and the reason says so. The other clauses still run.
    Case("method", "pricing:Cart.Size", X, INT, [given_x("1", "1")], None, "method"),
    Case("generic", "pricing:Same", X, INT, [given_x("1", "1")], None, "generic"),
    Case("unexported", "pricing:hidden", X, INT, [given_x("1", "1")], None, "not exported"),
    Case("buried", "deep/internal/buried:Same", X, INT, [given_x("1", "1")], None, "internal"),
    Case("other-names", "pricing:Panics", {"y": INT}, INT, [({"y": "1"}, {"out": "1"})], None, "(y)"),
    # Errors: a listed package variable by its name, a listed type by its name, and the value when nil.
    Case(
        "errors",
        "pricing:Redeem",
        DAYS,
        INT,
        [
            ({"days": "5"}, {"out": "5"}),
            ({"days": "31"}, {"raises": "ErrExpired"}),
            ({"days": "25"}, {"raises": "LimitError"}),
        ],
        "pass",
        errors=REDEEM_ERRORS,
    ),
    Case(
        "wrong-error",
        "pricing:Redeem",
        DAYS,
        INT,
        [({"days": "31"}, {"raises": "LimitError"})],
        "fail",
        "ErrExpired",
        errors=REDEEM_ERRORS,
    ),
    Case(
        "unlisted-error",
        "pricing:Redeem",
        DAYS,
        INT,
        [({"days": "-1"}, {"out": "0"})],
        "error",
        "days is negative",
        errors=REDEEM_ERRORS,
    ),
    # Each case has its own process, so the example after a bad one still runs.
    Case("panic", "pricing:Panics", X, INT, [given_x("0", "0"), given_x("5", "5")], "error", "no items"),
    Case(
        "lost-panic",
        "pricing:PanicsElsewhere",
        X,
        INT,
        [given_x("0", "0"), given_x("5", "5")],
        "error",
        "lost worker",
    ),
    Case("exit", "pricing:Exits", X, INT, [given_x("0", "0"), given_x("5", "5")], "error"),
    Case("spin", "pricing:Spins", X, INT, [given_x("0", "0"), given_x("5", "5")], "error", "timeout"),
    # Decimals: math/big.Rat, and a type that reads and writes itself as text.
    Case("rat", "pricing:Tax", {"net": DECIMAL}, DECIMAL, [({"net": "10.05"}, {"out": "12.06"})], "pass"),
    Case(
        "rat-no-end",
        "pricing:Third",
        {"net": DECIMAL},
        DECIMAL,
        [({"net": "1"}, {"out": "0.33"})],
        "error",
        "decimal",
    ),
    Case(
        "library-decimal",
        "pricing:Vat",
        {"net": DECIMAL},
        DECIMAL,
        [({"net": "10.05"}, {"out": "12.06"})],
        "pass",
    ),
    Case("float", "pricing:Half", {"x": {"type": "float"}}, {"type": "float"}, [given_x("0.5", "0.25")], "pass"),
    # Dates and times are both time.Time, so the binding's type decides what is allowed.
    Case(
        "date",
        "pricing:NextDay",
        {"day": DATE},
        DATE,
        [({"day": "2024-02-28"}, {"out": "2024-02-29"})],
        "pass",
    ),
    Case(
        "date-with-time",
        "pricing:NextHour",
        {"at": DATE},
        DATE,
        [({"at": "2024-02-28"}, {"out": "2024-02-28"})],
        "error",
        "date",
    ),
    Case(
        "datetime",
        "pricing:NextHour",
        {"at": DATETIME},
        DATETIME,
        [({"at": "2026-12-12T17:16:05.123+05:30"}, {"out": "2026-12-12T18:16:05.123+05:30"})],
        "pass",
    ),
    Case(
        "datetime-too-fine",
        "pricing:Nanosecond",
        {"at": DATETIME},
        DATETIME,
        [({"at": "2026-12-12T17:16:05+00:00"}, {"out": "2026-12-12T17:16:05+00:00"})],
        "error",
        "microsecond",
    ),
    # Values that do not fit, and types the kit does not take, are refused rather than changed.
    Case("small-fits", "pricing:Small", X, INT, [given_x("-128", "-128")], "pass"),
    Case("small-too-big", "pricing:Small", X, INT, [given_x("128", "128")], "error", "int8"),
    Case("unsigned", "pricing:Unsigned", X, INT, [given_x("-1", "-1")], "error", "uint"),
    Case(
        "narrow-float",
        "pricing:Narrow",
        {"x": {"type": "float"}},
        {"type": "float"},
        [given_x("0.5", "0.5")],
        "error",
        "float32",
    ),
    Case(
        "map",
        "pricing:Count",
        {"stock": {"type": "record", "fields": {"a": INT}}},
        INT,
        [({"stock": {"a": "1"}}, {"out": "1"})],
        "error",
        "map",
    ),
    Case(
        "number-enum",
        "pricing:Raise",
        {"level": {"type": "enum", "values": ["Low", "High"]}},
        {"type": "enum", "values": ["Low", "High"]},
        [({"level": "Low"}, {"out": "High"})],
        "error",
        "enum",
    ),
    Case("nil-slice", "pricing:Nothing", X, {"type": "list", "items": STR}, [given_x("1", [])], "pass"),
    Case(
        "variadic",
        "pricing:Joined",
        {"parts": {"type": "list", "items": STR}},
        INT,
        [({"parts": ["a", "b"]}, {"out": "2"})],
        "pass",
    ),
    Case(
        "record",
        "pricing:Reorder",
        {"line": LINE},
        LINE,
        [({"line": {"sku": "a", "Count": "1"}}, {"out": {"sku": "a", "Count": "2"}})],
        "pass",
    ),
    Case("nil-value", "pricing:Missing", X, DECIMAL, [given_x("1", "1")], "error", "nil"),
    Case("not-text", "pricing:Garbled", X, STR, [given_x("1", "x")], "error", "UTF-8"),
]


def write_project(root: Path, sources: dict[str, str], cases: list[Case]) -> None:
    """A Go module at `root`, with a ledger that has a confirmed clause for each case."""
    for relative, text in sources.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "spec.md").write_text("Pricing.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text(
        "specs: [spec.md]\nsource_roots: [.]\nlimits:\n  case_seconds: 2\n  process_seconds: 600\n",
        encoding="utf-8",
    )
    # JSON is YAML, so the ledger is written as data. The first write has no confirmations: they are hashes of
    # the bindings as loaded.
    path = root / "spec.ledger.yaml"
    path.write_text(ledger_text(cases, {}), encoding="utf-8")
    confirmed = {clause.id: binding_hash(clause.binding) for clause in load_ledger(path).clauses}
    path.write_text(ledger_text(cases, confirmed), encoding="utf-8")


def ledger_text(cases: list[Case], confirmed: dict[str, str]) -> str:
    clauses, examples = [], []
    for case in cases:
        binding = {"call": case.call, "inputs": case.inputs, "outputs": {"out": case.output}, "errors": case.errors}
        if case.clause in confirmed:
            binding["confirmed"] = confirmed[case.clause]
        clauses.append(
            {
                "id": case.clause,
                "text": f"{case.clause}.",
                "anchor": {"file": "spec.md", "headings": [], "hash": "abc"},
                "binding": binding,
            }
        )
        for number, (given, expect) in enumerate(case.examples, start=1):
            examples.append(
                {
                    "id": f"{case.clause}-{number}",
                    "clause": case.clause,
                    "given": given,
                    "expect": expect,
                    "source": "human",
                }
            )
    return json.dumps({"version": 1, "clauses": clauses, "examples": examples}, indent=1)


@pytest.fixture(scope="module")
def checks(tmp_path_factory):
    """Every case's check by clause, from one `check` of one project."""
    root = tmp_path_factory.mktemp("go")
    write_project(root, SOURCES, CASES)
    return {check.clause: check for check in check_project(root)}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.clause)
def test_check_gives_each_go_binding_its_result_and_reason(checks, case):
    check = checks[case.clause]

    assert check.result == case.result, check.reason
    assert case.reason in (check.reason or "")


@pytest.mark.parametrize("clause", ["panic", "lost-panic", "exit", "spin"])
def test_the_example_after_a_bad_case_still_runs(checks, clause):
    reason = checks[clause].reason

    assert f"{clause}-1" in reason
    assert f"{clause}-2" not in reason


# --- projects that cannot start -----------------------------------------------------------------------------

RIGHT = [case for case in CASES if case.clause == "top"]


def only_check(root: Path, sources: dict[str, str]):
    write_project(root, sources, RIGHT)
    (check,) = check_project(root)
    return check


def test_code_that_does_not_compile_does_not_start_and_the_reason_names_the_line(tmp_path):
    broken = "package shop\n\nfunc Next(x int) int { return y }\n"

    check = only_check(tmp_path, {"go.mod": "module example.com/shop\n\ngo 1.24\n", "version.go": broken})

    assert check.result is None
    assert "version.go:3" in check.reason and "undefined: y" in check.reason


def test_a_project_without_a_go_mod_does_not_start_and_the_reason_says_so(tmp_path):
    check = only_check(tmp_path, {"version.go": VERSION_GO})

    assert check.result is None
    assert "go.mod" in check.reason


def test_a_module_for_a_newer_go_does_not_start_and_the_reason_names_the_version(tmp_path):
    check = only_check(tmp_path, {"go.mod": "module example.com/shop\n\ngo 1.99\n", "version.go": VERSION_GO})

    assert check.result is None
    assert "1.99" in check.reason


def test_vendored_modules_are_used_without_a_download(tmp_path):
    # Arrange: example.invalid can never be downloaded, so only vendor/ can provide it.
    sources = {
        "go.mod": "module example.com/shop\n\ngo 1.24\n\nrequire example.invalid/step v1.0.0\n",
        "vendor/modules.txt": "# example.invalid/step v1.0.0\n## explicit\nexample.invalid/step\n",
        "vendor/example.invalid/step/step.go": "package step\n\nconst Size = 1\n",
        "version.go": (
            'package shop\n\nimport "example.invalid/step"\n\nfunc Next(x int) int { return x + step.Size }\n'
        ),
    }

    # Act
    check = only_check(tmp_path, sources)

    # Assert
    assert check.result == "pass", check.reason


# --- the build's hash ---------------------------------------------------------------------------------------


def keys_after_check(root: Path):
    check_project(root)
    ((_, evidence),) = load_evidence(root).items()
    return evidence.keys


def test_a_comment_only_edit_changes_the_source_but_not_the_build(tmp_path):
    # Arrange
    write_project(tmp_path, {"go.mod": "module example.com/shop\n\ngo 1.24\n", "version.go": VERSION_GO}, RIGHT)
    first = keys_after_check(tmp_path)
    source = tmp_path / "version.go"
    source.write_text(source.read_text(encoding="utf-8") + "// a comment\n", encoding="utf-8")

    # Act
    second = keys_after_check(tmp_path)

    # Assert
    assert len(first.build_hash) == 64
    assert second.code_hash != first.code_hash
    assert second.build_hash == first.build_hash
