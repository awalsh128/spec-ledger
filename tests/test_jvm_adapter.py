"""The JVM adapter's record handling that the oracle leaves open: which classes count as a record, and what
happens when one cannot be built. Runs the adapter in the kit's pinned JDK image; skipped without Docker."""

import json
import shutil
import subprocess

import pytest

from spec_ledger.kits import kit_directory, load_kit

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="Docker is not installed")

SHAPES = """\
package com.example;

import java.util.List;
import java.util.Map;

public class Shapes {
    record Hidden(String a) {}

    public record Order(List<String> items, Hidden buyer) {}

    public record Positive(int n) {
        public Positive {
            if (n <= 0) {
                throw new IllegalArgumentException("n");
            }
        }
    }

    /** The members Kotlin compiles `data class Point(val x: Int, val y: Int)` to. */
    public static final class Point {
        private final int x;
        private final int y;

        public Point(int x, int y) {
            this.x = x;
            this.y = y;
        }

        public int component1() { return x; }
        public int component2() { return y; }
    }

    public static Hidden hidden(Hidden value) { return value; }
    public static Order order(Order value) { return value; }
    public static Point point(Point value) { return value; }
    public static Positive positive(Positive value) { return value; }
    public static List<String> names(List<String> value) { return value; }
    public static Map<String, String> map(Map<String, String> value) { return value; }
    public static List raw(List value) { return value; }
}
"""


def tagged(kind, value):
    return {"type": kind, "value": value}


HIDDEN_X = tagged("dict", {"a": tagged("str", "x")})
STR = {"type": "str"}
INT = {"type": "int"}
HIDDEN = {"type": "record", "fields": {"a": STR}}


def call_shape(tmp_path, function, value, outputs):
    """The adapter's reply for one call to a function of Shapes."""
    root = tmp_path / "source"  # tmp_path itself is private to this user, and the container runs as another
    source = root / "com" / "example" / "Shapes.java"
    source.parent.mkdir(parents=True)
    source.write_text(SHAPES, encoding="utf-8")
    kit = kit_directory("java")
    settings = {"roots": ["/source"], "case_seconds": 5, "random_seed": 1, "source_modules": ["com"]}
    request = {
        "id": "1",
        "call": f"com.example.Shapes:{function}",
        "inputs": {"value": value},
        "outputs": outputs,
    }
    image = load_kit(kit).image
    assert image is not None
    done = subprocess.run(
        [
            "docker", "run", "--rm", "-i", "--pull", "never", "--network", "none", "--read-only",
            "--tmpfs", "/tmp", "--user", "65534:65534",
            "-v", f"{root}:/source:ro", "-v", f"{kit}:/kit:ro",
            image, "sh", "-c",
            "javac -nowarn -parameters -d /tmp/classes /source/com/example/Shapes.java "
            '&& exec java -cp /tmp/classes /kit/adapter.java "$0"',
            json.dumps(settings),
        ],
        input=json.dumps(request) + "\n", capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert len(replies) == 2, done.stderr
    return replies[1]


@pytest.mark.parametrize(
    ("function", "value", "declared"),
    [
        pytest.param("hidden", HIDDEN_X, HIDDEN, id="package-private-record"),
        pytest.param(
            "order",
            tagged("dict", {"items": tagged("list", [tagged("str", "pen")]), "buyer": HIDDEN_X}),
            {"type": "record", "fields": {"items": {"type": "list", "items": STR}, "buyer": HIDDEN}},
            id="nested-list-and-record",
        ),
        pytest.param(
            "point",
            tagged("dict", {"x": tagged("int", "1"), "y": tagged("int", "2")}),
            {"type": "record", "fields": {"x": INT, "y": INT}},
            id="kotlin-data-class-members",
        ),
        pytest.param(
            "names",
            tagged("list", [{"type": "none"}]),
            {"type": "list", "items": {"type": "optional", "of": STR}},
            id="optional-item-absent",
        ),
    ],
)
def test_adapter_record_or_list_shape_comes_back_unchanged(tmp_path, function, value, declared):
    reply = call_shape(tmp_path, function, value, {"result": declared})

    assert reply["outcome"] == "value" and reply["value"] == value


def test_adapter_several_outputs_are_read_from_the_fields_of_a_returned_record(tmp_path):
    value = tagged("dict", {"x": tagged("int", "1"), "y": tagged("int", "2")})

    reply = call_shape(tmp_path, "point", value, {"x": INT, "y": INT})

    assert reply["outcome"] == "value" and reply["value"] == value


@pytest.mark.parametrize(
    ("function", "value", "reason"),
    [
        pytest.param("map", HIDDEN_X, "Map is not a Java record or a Kotlin data class", id="map-parameter"),
        pytest.param("raw", tagged("list", []), "not a List with an item type", id="list-without-item-type"),
        pytest.param(
            "positive",
            tagged("dict", {"n": tagged("int", "0")}),
            "Positive threw IllegalArgumentException",
            id="constructor-throws",
        ),
    ],
)
def test_adapter_input_it_cannot_build_is_a_crash_with_the_reason(tmp_path, function, value, reason):
    reply = call_shape(tmp_path, function, value, {"result": STR})

    assert reply["outcome"] == "crash" and reason in reply["detail"]
