"""PR 5 (proposed): the JVM kits, Java and Kotlin, for drafting, suggestions and the adapter.

Two kits, `java` and `kotlin`, share one adapter: kits/kotlin/adapter.java links to kits/java/adapter.java.
A binding names the JVM class that holds the function and the method: `com.example.Pricing:price`. A Kotlin
top-level function is in the class of its file, `com.example.DiscountKt:discount`. Overloads are refused.

Drafting tests read sources only. Adapter tests run the shared adapter in the pinned `eclipse-temurin:21-jdk`
image with no network, as `check` does: the test compiles the fixture sources in the container first, the way
the build step would. Adapter tests are skipped without Docker; a skipped run is reported as not run.

Not yet approved: written for owner approval before code.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from spec_ledger.kits import kit_directory, load_kit
from spec_ledger.review.bindings import suggest_functions
from spec_ledger.signatures import functions_in

from spec_ledger.setup import draft_binding

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

JAVA_IMAGE_DIGEST = "eclipse-temurin@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d"

PRICING = """\
package com.example;

import java.math.BigDecimal;
import java.time.LocalDate;

public class Pricing {
    /** The price after a coupon. */
    public static int price(int subtotal, int coupon) {
        return subtotal - coupon;
    }

    /** The total with tax, when taxed. */
    public static BigDecimal total(BigDecimal subtotal, boolean taxed) {
        return taxed ? subtotal.multiply(new BigDecimal("1.20")) : subtotal;
    }

    public static LocalDate due(int days) {
        return LocalDate.of(2026, 12, 12).plusDays(days);
    }

    public static String greet(String name) {
        return "hi " + name;
    }

    public static int raises(int x) {
        throw new IllegalStateException("no coupon");
    }

    public static int spins(int x) {
        while (true) {
        }
    }

    public static Object opaque(int x) {
        return new Object();
    }

    public static String reach() {
        try {
            new java.net.URL("https://example.com").openConnection().connect();
            return "reached";
        } catch (Exception error) {
            return "blocked";
        }
    }

    static int hidden(int x) {
        return x;
    }

    private static int secret(int x) {
        return x;
    }

    public int instance(int x) {
        return x;
    }
}
"""

OVERLOADS = """\
package com.example;

public class Overloads {
    public static int size(int value) {
        return value;
    }

    public static int size(String value) {
        return value.length();
    }
}
"""

SHAPES = """\
package com.example;

import java.util.List;

public class Shapes {
    public record Pair(String a, String b) {}

    public static List<String> names(List<String> value) {
        return value;
    }

    public static List<Integer> counts(List<Integer> value) {
        return value;
    }

    public static Pair pair(Pair value) {
        return value;
    }

    public static List<Pair> pairs(List<Pair> value) {
        return value;
    }
}
"""

DISCOUNT = """\
package com.example

/** The discount for a number of days. */
fun discount(days: Int, member: Boolean): Int = if (member) days * 2 else days

private fun hidden(x: Int): Int = x

class Inner {
    fun method(x: Int): Int = x
}
"""


def write_java_project(root: Path) -> Path:
    """A project whose sources are a Java and a Kotlin file, under the source root `src/main`."""
    sources = root / "src" / "main"
    (sources / "java" / "com" / "example").mkdir(parents=True)
    (sources / "kotlin" / "com" / "example").mkdir(parents=True)
    (sources / "java" / "com" / "example" / "Pricing.java").write_text(PRICING, encoding="utf-8")
    (sources / "java" / "com" / "example" / "Overloads.java").write_text(OVERLOADS, encoding="utf-8")
    (sources / "kotlin" / "com" / "example" / "Discount.kt").write_text(DISCOUNT, encoding="utf-8")
    (root / "spec.md").write_text("Pricing.\n", encoding="utf-8")
    (root / "spec-ledger.yaml").write_text(
        "specs: [spec.md]\nsource_roots: [src/main/java, src/main/kotlin]\n", encoding="utf-8"
    )
    return root


# --- the kits -----------------------------------------------------------------------------------------------


def test_java_kit_names_its_grammar_extension_and_query():
    kit = load_kit(kit_directory("java"))

    assert (kit.name, kit.extensions) == ("java", (".java",))
    assert kit.grammar == "tree_sitter_java"
    assert kit.signatures == "signatures.scm"


def test_kotlin_kit_names_its_grammar_extension_and_query():
    kit = load_kit(kit_directory("kotlin"))

    assert (kit.name, kit.extensions) == ("kotlin", (".kt",))
    assert kit.grammar == "tree_sitter_kotlin"


def test_kotlin_kit_shares_the_java_adapter():
    # The adapter is one file: the Kotlin kit's adapter is a link to the Java kit's.
    assert (kit_directory("kotlin") / "adapter.java").resolve() == (
        kit_directory("java") / "adapter.java"
    ).resolve()


def test_kotlin_and_java_kits_both_pin_the_same_jdk_image():
    assert load_kit(kit_directory("java")).image == JAVA_IMAGE_DIGEST
    assert load_kit(kit_directory("kotlin")).image == JAVA_IMAGE_DIGEST


# --- drafting -----------------------------------------------------------------------------------------------


def test_java_functions_in_reads_only_public_static_methods():
    # Arrange
    kit = load_kit(kit_directory("java"))

    # Act
    found = functions_in(PRICING.encode(), kit)

    # Assert: instance, package-private and private methods need an object or are not reachable.
    assert [each.name for each in found] == [
        "price",
        "total",
        "due",
        "greet",
        "raises",
        "spins",
        "opaque",
        "reach",
    ]


def test_java_draft_binding_writes_the_class_and_method_as_the_call(tmp_path):
    # Arrange
    root = write_java_project(tmp_path)

    # Act
    draft = draft_binding(root, "com.example.Pricing:price")

    # Assert
    assert "call: com.example.Pricing:price\n" in draft
    assert "    subtotal: { type: int }\n" in draft
    assert "    coupon: { type: int }\n" in draft


def test_java_draft_binding_refuses_an_overloaded_function(tmp_path):
    # Arrange
    root = write_java_project(tmp_path)

    # Act / Assert
    with pytest.raises(ValueError, match="overload"):
        draft_binding(root, "com.example.Overloads:size")


def test_kotlin_top_level_function_is_drafted_from_its_file_class(tmp_path):
    # Arrange
    root = write_java_project(tmp_path)

    # Act
    draft = draft_binding(root, "com.example.DiscountKt:discount")

    # Assert: the call names the file class, and the Kotlin types are written as the kit's types.
    assert "call: com.example.DiscountKt:discount\n" in draft
    assert "    days: { type: int }\n" in draft
    assert "    member: { type: bool }\n" in draft


def test_kotlin_private_function_and_class_method_are_not_drafted():
    kit = load_kit(kit_directory("kotlin"))

    found = [each.name for each in functions_in(DISCOUNT.encode(), kit)]

    assert found == ["discount"]


def test_suggestions_find_java_and_kotlin_functions_by_their_docstrings(tmp_path):
    # Arrange
    root = write_java_project(tmp_path)

    # Act
    calls = [
        candidate.call for candidate in suggest_functions(root, "the price after a coupon, and the discount")
    ]

    # Assert
    assert "com.example.Pricing:price" in calls
    assert "com.example.DiscountKt:discount" in calls


# --- the adapter, in the pinned JDK image ------------------------------------------------------

SETTINGS = {
    "roots": ["/run/spec-ledger/source/0"],
    "case_seconds": 1,
    "random_seed": 1,
    "source_modules": ["com"],
}


def run_adapter(tmp_path, requests, settings=None):
    """Compile the fixture sources in the image, then send the request lines to the adapter. Returns the reply
    objects after its start line. The source is mounted read-only where the run copy would sit."""
    source = tmp_path / "source"
    (source / "com" / "example").mkdir(parents=True, exist_ok=True)
    (source / "com" / "example" / "Pricing.java").write_text(PRICING, encoding="utf-8")
    (source / "com" / "example" / "Overloads.java").write_text(OVERLOADS, encoding="utf-8")
    (source / "com" / "example" / "Shapes.java").write_text(SHAPES, encoding="utf-8")
    adapter = kit_directory("java")
    image = load_kit(adapter).image
    settings = json.dumps(settings or SETTINGS)
    command = [
        "docker", "run", "--rm", "-i", "--pull", "never", "--network", "none", "--read-only",
        "--tmpfs", "/tmp", "--user", "65534:65534",
        "-v", f"{source}:/run/spec-ledger/source/0:ro",
        "-v", f"{adapter}:/run/spec-ledger/kit:ro",
        image, "sh", "-c",
        'javac -parameters -d /tmp/classes $(find /run/spec-ledger/source -name "*.java") '
        '&& exec java -cp /tmp/classes /run/spec-ledger/kit/adapter.java "$0"',
        settings,
    ]  # fmt: skip
    lines = "".join(json.dumps(request) + "\n" for request in requests)
    done = subprocess.run(command, input=lines, capture_output=True, text=True, timeout=300)
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert replies[0] == {"started": True}, done.stderr
    return replies[1:]


def case(case_id, call, inputs, outputs=None):
    request = {"id": case_id, "call": call, "inputs": inputs}
    if outputs is not None:
        request["outputs"] = outputs
    return request


def tagged(kind, value):
    return {"type": kind, "value": value}


@pytest.mark.parametrize(
    ("inputs", "expected"),
    [
        pytest.param(
            {"subtotal": tagged("int", "10"), "coupon": tagged("int", "3")}, tagged("int", "7"), id="ints"
        ),
        pytest.param(
            {"subtotal": tagged("int", "2147483647"), "coupon": tagged("int", "0")},
            tagged("int", "2147483647"),
            id="largest-int",
        ),  # fmt: skip
    ],
)
def test_adapter_passes_int_inputs_and_returns_an_int(tmp_path, inputs, expected):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:price", inputs)])

    assert reply["outcome"] == "value" and reply["value"] == expected
    assert reply["modules"] == {"com.example.Pricing": "/run/spec-ledger/source/0/com/example/Pricing.java"}


def test_adapter_passes_a_decimal_input_and_returns_the_declared_decimal(tmp_path):
    request = case(
        "1",
        "com.example.Pricing:total",
        {"subtotal": tagged("decimal", "100.00"), "taxed": tagged("bool", True)},
        outputs={"result": {"type": "decimal"}},
    )

    (reply,) = run_adapter(tmp_path, [request])

    assert reply["value"] == tagged("decimal", "120.0000")


def test_adapter_returns_a_declared_date(tmp_path):
    request = case(
        "1", "com.example.Pricing:due", {"days": tagged("int", "1")}, outputs={"result": {"type": "date"}}
    )

    (reply,) = run_adapter(tmp_path, [request])

    assert reply["value"] == tagged("date", "2026-12-13")


def test_adapter_refuses_a_date_it_was_not_told_to_tag(tmp_path):
    # Without a declared type a LocalDate has no wire form: unserializable, not a guessed string.
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:due", {"days": tagged("int", "1")})])

    assert reply["outcome"] == "unserializable"


def test_adapter_passes_a_string_through(tmp_path):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:greet", {"name": tagged("str", "ana")})])

    assert reply["value"] == tagged("str", "hi ana")


STR = {"type": "str"}
PAIR = {"type": "record", "fields": {"a": STR, "b": STR}}
PAIR_XY = tagged("dict", {"a": tagged("str", "x"), "b": tagged("str", "y")})


@pytest.mark.parametrize(
    ("function", "value", "declared"),
    [
        pytest.param("names", tagged("list", []), {"type": "list", "items": STR}, id="empty-list"),
        pytest.param(
            "names",
            tagged("list", [tagged("str", "b"), tagged("str", "a")]),
            {"type": "list", "items": STR},
            id="list-of-str-in-order",
        ),
        pytest.param(
            "counts",
            tagged("list", [tagged("int", "1")]),
            {"type": "list", "items": {"type": "int"}},
            id="list-of-int",
        ),
        pytest.param("pair", PAIR_XY, PAIR, id="record"),
        pytest.param(
            "pairs", tagged("list", [PAIR_XY]), {"type": "list", "items": PAIR}, id="list-of-records"
        ),
    ],
)
def test_adapter_returns_a_list_or_record_input_unchanged(tmp_path, function, value, declared):
    request = case("1", f"com.example.Shapes:{function}", {"value": value}, outputs={"result": declared})

    (reply,) = run_adapter(tmp_path, [request])

    assert reply["outcome"] == "value" and reply["value"] == value


@pytest.mark.parametrize(
    ("function", "value"),
    [
        # Java erases List<String> at run time, so the adapter must check each item itself.
        pytest.param("names", tagged("list", [tagged("int", "1")]), id="item-of-another-type"),
        pytest.param("counts", tagged("list", [tagged("int", "2147483648")]), id="item-past-32-bits"),
        pytest.param("names", PAIR_XY, id="record-for-a-list"),
        pytest.param("pair", tagged("list", []), id="list-for-a-record"),
        pytest.param("pair", tagged("dict", {"a": tagged("str", "x")}), id="missing-field"),
        pytest.param(
            "pair",
            tagged("dict", {"a": tagged("str", "x"), "b": tagged("str", "y"), "c": tagged("str", "z")}),
            id="extra-field",
        ),
        pytest.param(
            "pair",
            tagged("dict", {"a": tagged("str", "x"), "b": tagged("int", "1")}),
            id="field-of-another-type",
        ),
    ],
)
def test_adapter_refuses_a_list_or_record_that_does_not_fit_the_parameter_as_a_crash(
    tmp_path, function, value
):
    (reply,) = run_adapter(tmp_path, [case("1", f"com.example.Shapes:{function}", {"value": value})])

    assert reply["outcome"] == "crash" and reply["detail"]


def test_adapter_refuses_an_unknown_request_field_as_a_crash(tmp_path):
    (reply,) = run_adapter(tmp_path, [{**case("1", "com.example.Pricing:price", {}), "extra": 1}])

    assert reply["outcome"] == "crash"


def test_adapter_refuses_an_unknown_value_tag_as_a_crash(tmp_path):
    inputs = {"subtotal": tagged("money", "1"), "coupon": tagged("int", "0")}

    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:price", inputs)])

    assert reply["outcome"] == "crash"


def test_adapter_refuses_an_int_beyond_a_32_bit_parameter_as_a_crash(tmp_path):
    # A Java int parameter must not take 2147483648: the value would wrap to a negative number.
    inputs = {"subtotal": tagged("int", "2147483648"), "coupon": tagged("int", "0")}

    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:price", inputs)])

    assert reply["outcome"] == "crash"


def test_adapter_refuses_an_int_that_does_not_fit_a_long_as_a_crash(tmp_path):
    inputs = {"subtotal": tagged("int", "9223372036854775808"), "coupon": tagged("int", "0")}

    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:price", inputs)])

    assert reply["outcome"] == "crash"


def test_adapter_names_a_thrown_exception_by_its_class(tmp_path):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:raises", {"x": tagged("int", "1")})])

    assert reply["outcome"] == "error" and reply["error"] == "IllegalStateException"


def test_adapter_reports_a_case_past_its_limit_as_a_timeout(tmp_path):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:spins", {"x": tagged("int", "1")})])

    assert reply["outcome"] == "timeout"


def test_adapter_reports_an_object_it_cannot_send_as_unserializable(tmp_path):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:opaque", {"x": tagged("int", "1")})])

    assert reply["outcome"] == "unserializable"


def test_adapter_reports_a_missing_class_as_cannot_start(tmp_path):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Missing:price", {})])

    assert reply == {"cannot_start": "function not found: no module com.example.Missing"}


def test_adapter_reports_a_missing_method_as_cannot_start(tmp_path):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Pricing:discount", {})])

    assert "cannot_start" in reply


def test_adapter_refuses_an_overloaded_method_as_cannot_start(tmp_path):
    (reply,) = run_adapter(tmp_path, [case("1", "com.example.Overloads:size", {"value": tagged("int", "1")})])

    assert "cannot_start" in reply and "overload" in reply["cannot_start"]


def test_adapter_runs_with_no_network(tmp_path):
    # The container has no network, so the connection fails and the function says so.
    (reply,) = run_adapter(
        tmp_path, [case("1", "com.example.Pricing:reach", {}, outputs={"result": {"type": "str"}})]
    )

    assert reply["value"] == tagged("str", "blocked")
