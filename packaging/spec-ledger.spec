# PyInstaller build of the spec-ledger CLI and language server as one folder: dist/spec-ledger/.
# Run from the repository root: uv run --extra lsp --group binary pyinstaller packaging/spec-ledger.spec
from pathlib import Path

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

# PyInstaller injects SPECPATH, the spec's folder, into the spec's globals; it does not set __file__.
SOURCE = Path(SPECPATH).parent / "src"  # noqa: F821  # pyright: ignore[reportUndefinedVariable]
KITS = SOURCE / "spec_ledger" / "kits"
# Kit files that configure the editor and formatters, not a run.
KIT_TOOL_CONFIGS = {".clang-format", ".gersemirc", "tsconfig.json"}


def kit_datas() -> list[tuple[str, str]]:
    """Return every file a run copies from a kit folder, as (source, bundle folder) pairs.

    A linked file is bundled as the file it names, under the linking kit's folder: the Kotlin kit takes the
    Java kit's adapter, compile script and init script this way. Python modules are skipped, as are the
    editor and formatter configs.
    """
    datas = []
    for kit in sorted(path for path in KITS.iterdir() if path.is_dir() and path.name != "__pycache__"):
        for file in sorted(kit.iterdir()):
            if not file.is_file() or file.suffix == ".py" or file.name in KIT_TOOL_CONFIGS:
                continue
            datas.append((str(file.resolve()), f"spec_ledger/kits/{kit.name}"))
    return datas


analysis = Analysis(
    [str(SOURCE / "spec_ledger" / "__main__.py")],
    pathex=[str(SOURCE)],
    # docker_runner copies the Python kit's adapter into each run by path, so it ships as a source file. The
    # adapter is a link to container_runner.py: kept unresolved, so the bundle links it to the runner's copy.
    datas=[
        (str(SOURCE / "spec_ledger" / "runners" / "container_runner.py"), "spec_ledger/runners"),
        (str(KITS / "python" / "adapter.py"), "spec_ledger/kits/python"),
    ]
    + kit_datas()
    # `spec-ledger --version` reads the installed package's metadata.
    + copy_metadata("spec-ledger"),
    # The language server and the commands are imported lazily by the CLI.
    # Drafting loads each kit's grammar by name, which PyInstaller cannot see from an import: bundle it here.
    hiddenimports=collect_submodules("spec_ledger")
    + collect_submodules("pygls")
    + collect_submodules("lsprotocol")
    + [
        "tree_sitter_python",
        "tree_sitter_typescript",
        "tree_sitter_java",
        "tree_sitter_kotlin",
        "tree_sitter_cpp",
        "tree_sitter_go",
    ],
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
