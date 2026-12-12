# PyInstaller build of the spec-ledger CLI and language server as one folder: dist/spec-ledger/.
# Run from the repository root: uv run --extra lsp --group binary pyinstaller packaging/spec-ledger.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

SOURCE = Path(SPECPATH).parent / "src"

analysis = Analysis(
    [str(SOURCE / "spec_ledger" / "__main__.py")],
    pathex=[str(SOURCE)],
    # docker_runner copies the Python kit (its kit.toml and adapter) into each run by path, so both ship as
    # source files. The adapter is a link to container_runner.py; the bundler copies the file it names.
    datas=[
        (str(SOURCE / "spec_ledger" / "runners" / "container_runner.py"), "spec_ledger/runners"),
        (str(SOURCE / "spec_ledger" / "kits" / "python" / "kit.toml"), "spec_ledger/kits/python"),
        (str(SOURCE / "spec_ledger" / "kits" / "python" / "adapter.py"), "spec_ledger/kits/python"),
        (str(SOURCE / "spec_ledger" / "kits" / "python" / "signatures.scm"), "spec_ledger/kits/python"),
        (str(SOURCE / "spec_ledger" / "kits" / "typescript" / "kit.toml"), "spec_ledger/kits/typescript"),
        (str(SOURCE / "spec_ledger" / "kits" / "typescript" / "adapter.ts"), "spec_ledger/kits/typescript"),
        (str(SOURCE / "spec_ledger" / "kits" / "typescript" / "signatures.scm"), "spec_ledger/kits/typescript"),
    ]
    # `spec-ledger --version` reads the installed package's metadata.
    + copy_metadata("spec-ledger"),
    # The language server and the commands are imported lazily by the CLI.
    # Drafting loads each kit's grammar by name, which PyInstaller cannot see from an import: bundle it here.
    hiddenimports=collect_submodules("spec_ledger")
    + collect_submodules("pygls")
    + collect_submodules("lsprotocol")
    + ["tree_sitter_python", "tree_sitter_typescript"],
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
