"""The oracle's tests are exactly the files the owner approved.

`APPROVED.sha256` holds one `<sha256>  <path>` line for each file here. Only the owner changes it,
by approving a change to these tests (Q-36, Q-135). This catches changes to the files; it cannot catch
someone who changes a file and the manifest together, which only review of the diff does.

Run the oracle with its own config, so no outer conftest or pytest option applies:
`PYTHONPYCACHEPREFIX="$(mktemp -d)" uv run pytest -c tests/oracle/pytest.ini tests/oracle`
"""

import hashlib
from pathlib import Path

import pytest

ORACLE_DIR = Path(__file__).parent
MANIFEST_NAME = "APPROVED.sha256"


def differences_from_approval(oracle_dir: Path) -> list[str]:
    approved = {}
    for line in (oracle_dir / MANIFEST_NAME).read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        approved[name] = digest

    present = {}
    for path in oracle_dir.rglob("*"):
        name = path.relative_to(oracle_dir).as_posix()
        if path.is_symlink():
            # A link's target can sit outside the protected directory.
            present[name] = "symlink"
            continue
        if not path.is_file() or "__pycache__" in path.parts or path.name == MANIFEST_NAME:
            continue
        present[name] = hashlib.sha256(path.read_bytes()).hexdigest()

    differences = []
    for name in sorted(approved.keys() | present.keys()):
        if name not in present:
            differences.append(f"missing: {name}")
        elif name not in approved:
            differences.append(f"not approved: {name}")
        elif approved[name] != present[name]:
            differences.append(f"changed: {name}")
    return differences


def test_oracle_directory_matches_the_approved_manifest():
    assert differences_from_approval(ORACLE_DIR) == []


APPROVED_CONTENT = b"assert True\n"


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        pytest.param({"test_a.py": APPROVED_CONTENT}, [], id="unchanged"),
        pytest.param({"test_a.py": b"pass\n"}, ["changed: test_a.py"], id="edited"),
        pytest.param({}, ["missing: test_a.py"], id="deleted"),
        pytest.param(
            {"test_a.py": APPROVED_CONTENT, "conftest.py": b""}, ["not approved: conftest.py"], id="added"
        ),
    ],
)
def test_differences_from_approval_reports_each_kind_of_change(tmp_path, files, expected):
    digest = hashlib.sha256(APPROVED_CONTENT).hexdigest()
    (tmp_path / MANIFEST_NAME).write_text(f"{digest}  test_a.py\n", encoding="utf-8")
    for name, content in files.items():
        (tmp_path / name).write_bytes(content)

    differences = differences_from_approval(tmp_path)

    assert differences == expected


def test_differences_from_approval_symlink_is_reported_even_with_approved_content(tmp_path):
    digest = hashlib.sha256(APPROVED_CONTENT).hexdigest()
    oracle_dir = tmp_path / "oracle"
    oracle_dir.mkdir()
    (oracle_dir / MANIFEST_NAME).write_text(f"{digest}  test_a.py\n", encoding="utf-8")
    (tmp_path / "elsewhere.py").write_bytes(APPROVED_CONTENT)
    (oracle_dir / "test_a.py").symlink_to(tmp_path / "elsewhere.py")

    differences = differences_from_approval(oracle_dir)

    assert differences == ["changed: test_a.py"]
