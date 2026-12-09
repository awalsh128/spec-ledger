# PyInstaller build of the spec-ledger CLI and language server as one folder: dist/spec-ledger/.
# Run from the repository root: uv run --extra lsp --group binary pyinstaller packaging/spec-ledger.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

SOURCE = Path(SPECPATH).parent / "src"

analysis = Analysis(
    [str(SOURCE / "spec_ledger" / "__main__.py")],
    pathex=[str(SOURCE)],
    # docker_runner copies this script into each run by path, so it ships as a source file.
    datas=[(str(SOURCE / "spec_ledger" / "runners" / "container_runner.py"), "spec_ledger/runners")]
    # `spec-ledger --version` reads the installed package's metadata.
    + copy_metadata("spec-ledger"),
    # The language server and the commands are imported lazily by the CLI.
    hiddenimports=collect_submodules("spec_ledger") + collect_submodules("pygls") + collect_submodules("lsprotocol"),
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    exclude_binaries=True,
    name="spec-ledger",
    console=True,
    strip=False,
    upx=False,
)
COLLECT(executable, analysis.binaries, analysis.datas, name="spec-ledger", strip=False, upx=False)
