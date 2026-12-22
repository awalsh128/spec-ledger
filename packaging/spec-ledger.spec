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
        (
            str(SOURCE / "spec_ledger" / "kits" / "typescript" / "signatures.scm"),
            "spec_ledger/kits/typescript",
        ),
        # The Kotlin kit shares the Java kit's adapter, compile script and init script. The kit's directory
        # links to them, so the bundle takes the Java files under the Kotlin kit's name.
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "kit.toml"), "spec_ledger/kits/java"),
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "adapter.java"), "spec_ledger/kits/java"),
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "compile.sh"), "spec_ledger/kits/java"),
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "export.gradle"), "spec_ledger/kits/java"),
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "signatures.scm"), "spec_ledger/kits/java"),
        (str(SOURCE / "spec_ledger" / "kits" / "kotlin" / "kit.toml"), "spec_ledger/kits/kotlin"),
        (str(SOURCE / "spec_ledger" / "kits" / "kotlin" / "signatures.scm"), "spec_ledger/kits/kotlin"),
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "adapter.java"), "spec_ledger/kits/kotlin"),
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "compile.sh"), "spec_ledger/kits/kotlin"),
        (str(SOURCE / "spec_ledger" / "kits" / "java" / "export.gradle"), "spec_ledger/kits/kotlin"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "kit.toml"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "adapter.cpp"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "codec.h"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "compile.sh"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "install-cmake.sh"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "fetch.sh"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "cmake-error.sh"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "spec-ledger.cmake"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "cpp" / "signatures.scm"), "spec_ledger/kits/cpp"),
        (str(SOURCE / "spec_ledger" / "kits" / "go" / "kit.toml"), "spec_ledger/kits/go"),
        (str(SOURCE / "spec_ledger" / "kits" / "go" / "adapter.go"), "spec_ledger/kits/go"),
        (str(SOURCE / "spec_ledger" / "kits" / "go" / "cases.go"), "spec_ledger/kits/go"),
        (str(SOURCE / "spec_ledger" / "kits" / "go" / "compile.sh"), "spec_ledger/kits/go"),
        (str(SOURCE / "spec_ledger" / "kits" / "go" / "signatures.scm"), "spec_ledger/kits/go"),
    ]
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
