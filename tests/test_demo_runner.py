"""The scripts that run the demos: they fail when a README is wrong, and touch only a demo's own copy.

CI's `demo` job runs the demos themselves. The commands here are plain shell, so these tests need no Docker.
"""

import shutil

import pytest

import press
from demo_copy import DEMOS, demo_of, new_copy
from run import DemoFailed, Step, copy_command, run_step, steps_of
from spec_ledger.config import CONFIG_NAME

README = """\
1. Say hello:
   ```sh
   echo hello
   ```
   ```
   hello
   ```
2. Say nothing about the output:
   ```sh
   true
   ```

   Some prose.

   ```yaml
   not: output
   ```
"""


@pytest.fixture
def shipping_copy():
    root = new_copy("shipping")
    yield root
    shutil.rmtree(root)


def test_steps_of_takes_as_output_only_the_block_right_after_a_command():
    assert steps_of(README) == [Step("echo hello\n", "hello\n"), Step("true\n", None)]


@pytest.mark.parametrize("name", DEMOS)
def test_steps_of_each_demo_starts_by_copying_that_demo(name):
    steps = steps_of(DEMOS[name].readme.read_text(encoding="utf-8"))

    assert steps[0].command == copy_command(name)


@pytest.mark.parametrize(
    ("command", "printed"),
    [
        pytest.param("echo one; echo two", "one\ntwo\n", id="exact"),
        pytest.param("echo one; echo two; echo three", "one\n...\nthree\n", id="lines-left-out"),
        pytest.param('basename "$D"', "copy\n", id="copy-in-D"),
        pytest.param("echo problem >&2", "problem\n", id="errors-included"),
        pytest.param("echo anything", None, id="output-not-stated"),
    ],
)
def test_run_step_that_prints_what_the_readme_says_passes(tmp_path, command, printed):
    run_step(Step(command, printed), tmp_path / "copy")


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        pytest.param(Step("echo five", "four\n"), "says it prints:\nfour", id="other-output"),
        pytest.param(Step("echo one; echo two", "one\n"), "says it prints:\none", id="more-output"),
        pytest.param(Step("exit 3", None), "exited 3", id="command-fails"),
        pytest.param(Step("false; true", None), "exited 1", id="earlier-command-fails"),
    ],
)
def test_run_step_that_differs_from_the_readme_fails(tmp_path, step, reason):
    with pytest.raises(DemoFailed, match=reason):
        run_step(step, tmp_path)


def test_press_folder_that_is_not_a_demo_copy_is_refused_and_left_alone(tmp_path, capsys):
    shutil.copytree(DEMOS["shipping"].project, tmp_path, dirs_exist_ok=True)
    ledger = tmp_path / "shipping.ledger.yaml"
    before = ledger.read_bytes()

    exit_code = press.main([str(tmp_path), "Confirm binding"])

    assert exit_code == 1
    assert "not a copy made by demo/run.py" in capsys.readouterr().err
    assert ledger.read_bytes() == before


def test_press_confirm_binding_writes_the_confirmation(shipping_copy):
    exit_code = press.main([str(shipping_copy), "Confirm binding"])

    assert exit_code == 0
    assert "confirmed:" in (shipping_copy / "shipping.ledger.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        pytest.param(["No such button"], "0 forms have the button", id="no-such-button"),
        pytest.param(["Confirm binding", "colour=red"], "no field colour", id="no-such-field"),
    ],
)
def test_press_what_the_page_does_not_offer_is_refused(shipping_copy, capsys, arguments, reason):
    exit_code = press.main([str(shipping_copy), *arguments])

    assert exit_code == 1
    assert reason in capsys.readouterr().err


def test_press_button_that_several_forms_have_needs_the_text_near_it(shipping_copy, capsys):
    with (shipping_copy / "shipping.md").open("a", encoding="utf-8") as spec:
        spec.write("\nEvery other order pays 5.\n\nThe shop team keeps this page.\n")

    without = press.main([str(shipping_copy), "Accept"])
    near = press.main([str(shipping_copy), "Accept", "--near", "Every other order", "text=Others pay 5."])

    assert (without, near) == (1, 0)
    assert "2 forms have the button" in capsys.readouterr().err
    ledger = (shipping_copy / "shipping.ledger.yaml").read_text(encoding="utf-8")
    assert "Others pay 5." in ledger
    assert "shop team" not in ledger


def test_review_page_form_holds_what_a_browser_would_send():
    page = press.ReviewPage("""
        <form action="/a">
        <input type="hidden" name="hash" value="1"><input type="hidden" name="hash" value="2">
        <input type="checkbox" name="keep" value="d1">
        <input type="checkbox" name="clause" value="c1" checked>
        <select name="for"><option>c1</option><option selected>c2</option></select>
        <button>Go</button>
        </form>
    """)

    (form,) = page.forms
    assert form.button == "Go"
    assert form.fields == [("hash", "1"), ("hash", "2"), ("clause", "c1"), ("for", "c2")]


def test_review_page_form_is_near_its_clause_and_its_own_suggestion():
    page = press.ReviewPage("""
        <section>A label has five digits.
        <details>tour/label:label <form action="/a"><button>Save</button></form></details>
        <details>label:label <form action="/a"><button>Save</button></form></details>
        </section>
    """)

    header, source = page.forms
    assert [text.split() for text in header.near] == [
        ["tour/label:label", "Save"],
        ["A", "label", "has", "five", "digits."],
    ]
    assert [text.split() for text in source.near] == [
        ["label:label", "Save"],
        ["A", "label", "has", "five", "digits."],
    ]


def test_new_copy_is_a_committed_repository_that_knows_its_demo(shipping_copy):
    assert demo_of(shipping_copy) == "shipping"
    assert (shipping_copy / "shipping.md").is_file()


@pytest.mark.parametrize("name", DEMOS)
def test_demo_project_holds_a_configuration_so_this_repository_does_not_claim_its_ledger(name):
    assert (DEMOS[name].project / CONFIG_NAME).is_file()
