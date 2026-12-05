"""O3.1 to O3.3: what each evidence key covers, and what makes evidence out of date.

The code hash comes from the real runner's run copy. Making that copy needs no Docker.
"""

import pytest
from conftest import DEMO_BINDING, DEMO_EXAMPLE
from projects import CODE_2, SECOND_EXAMPLE, Project, right

from spec_ledger.judging import evidence
from spec_ledger.config import load_config
from spec_ledger.runners.docker_runner import DockerRunner
from spec_ledger.spec.ledger import load_ledger


@pytest.fixture
def project(tmp_path):
    project = Project(tmp_path / "project")
    (project.root / "src" / "helper.py").write_text("def round_up(x): return x\n", encoding="utf-8")
    (project.root / "requirements.txt").write_text("alpha==1\n", encoding="utf-8")
    return project


def code_hash(project):
    with DockerRunner(project.root, load_config(project.root)) as runner:
        return runner.code_hash


def write(project, name, text):
    path = project.root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "text"),
    [
        pytest.param("src/helper.py", "def round_up(x): return x + 1\n", id="helper"),
        pytest.param("src/pricing.py", "RATE = 11\n", id="constant"),
        pytest.param("src/new.py", "", id="new-file"),
        pytest.param("src/rates.csv", "gold,10\n", id="data-file"),
        pytest.param("requirements.txt", "alpha==2\n", id="requirements"),
        pytest.param("pyproject.toml", "[project]\n", id="pyproject"),
        pytest.param("uv.lock", "version = 1\n", id="uv-lock"),
        pytest.param("poetry.lock", "# 2\n", id="poetry-lock"),
        pytest.param("Pipfile.lock", "{}\n", id="pipfile-lock"),
    ],
)
def test_code_hash_changed_source_or_dependency_file_changes_it(project, name, text):
    before = code_hash(project)

    write(project, name, text)

    assert code_hash(project) != before  # O3.1


def test_code_hash_renamed_file_with_the_same_content_changes_it(project):
    before = code_hash(project)

    (project.root / "src" / "helper.py").rename(project.root / "src" / "helpers.py")

    assert code_hash(project) != before


@pytest.mark.parametrize(
    "name",
    [
        "src/pricing.ledger.yaml",
        "src/pricing.failures.yaml",
        "src/__pycache__/pricing.cpython-312.pyc",
        "src/.spec-ledger/evidence.yaml",
        "src/.git/HEAD",
        "pricing.md",
        "notes.txt",
    ],
)
def test_code_hash_records_caches_and_files_outside_the_roots_leave_it(project, name):
    before = code_hash(project)

    write(project, name, "changed\n")

    assert code_hash(project) == before  # O3.2


def test_code_hash_is_of_the_copy_that_runs(project):
    with DockerRunner(project.root, load_config(project.root)) as runner:
        at_start = runner.code_hash
        write(project, "src/pricing.py", "RATE = 11\n")

        assert runner.code_hash == at_start  # O3.3
    assert code_hash(project) != at_start


def check_hash(project):
    return evidence.check_hash(load_ledger(project.ledger), "c1")


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"examples": DEMO_EXAMPLE.replace("144.00", "145.00")}, id="example-value"),
        pytest.param({"examples": DEMO_EXAMPLE + SECOND_EXAMPLE}, id="example-added"),
        pytest.param({"binding": DEMO_BINDING.replace("max: 10000", "max: 20000")}, id="binding"),
        pytest.param({"more": "invariants:\n  - { id: i1, clause: c1, text: total >= 0 }\n"}, id="invariant"),
    ],
)
def test_check_hash_changed_records_change_it(project, change):
    before = check_hash(project)

    project.write(**change)

    assert check_hash(project) != before


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param("text: Gold members get 10% off.", "text: Gold members get 15% off.", id="clause-text"),
        pytest.param("headings: [Pricing]", "headings: [Prices]", id="anchor"),
    ],
)
def test_check_hash_changed_clause_changes_it(project, old, new):
    before = check_hash(project)

    project.ledger.write_text(project.ledger.read_text().replace(old, new), encoding="utf-8")

    assert check_hash(project) != before


def test_check_hash_generated_example_leaves_it(project):
    before = check_hash(project)

    project.write(examples=DEMO_EXAMPLE + SECOND_EXAMPLE.replace("source: human", "source: generated"))

    assert check_hash(project) == before


@pytest.mark.parametrize(
    "now",
    [
        pytest.param({"code": CODE_2}, id="code"),
        pytest.param({"environment": "image-2"}, id="image"),
    ],
)
def test_report_changed_code_or_image_reads_out_of_date(project, now):
    project.check(right())

    status = project.status(right(**now))

    assert status.headline == "unchecked"
    assert "out of date" in status.line


def test_report_changed_records_read_out_of_date(project):
    project.check(right())

    project.write(examples=DEMO_EXAMPLE.replace("144.00", "145.00"))

    status = project.status()
    assert status.headline == "unchecked"
    assert "out of date" in status.line


def test_report_new_oracle_version_reads_out_of_date(project, monkeypatch):
    project.check(right())

    monkeypatch.setattr(evidence, "ORACLE_VERSION", "next")

    assert project.status().headline == "unchecked"


def test_report_without_docker_shows_no_pass_as_current(project):
    project.check(right())

    status = project.status(right(environment=None))

    assert status.headline == "unchecked"
