# Binaries

[`spec-ledger.spec`](spec-ledger.spec) freezes the CLI and the language server with PyInstaller into one
folder, `dist/spec-ledger/`, holding the `spec-ledger` executable and its `_internal/` files. The folder runs
without Python or uv installed. Docker, git and the agent CLI stay outside it, as they do for any install.

Build it from the repository root for the machine you are on (PyInstaller builds for the platform it runs on:
[its docs](https://pyinstaller.org/en/stable/usage.html#supporting-multiple-operating-systems)):

```sh
uv sync --extra lsp --group binary
uv run --extra lsp --group binary pyinstaller --noconfirm --clean packaging/spec-ledger.spec
SPEC_LEDGER_BINARY=dist/spec-ledger/spec-ledger uv run pytest tests/test_binary.py
```

CI builds and tests it on Linux x64 and arm64 and macOS arm64 and x64, and keeps each as a workflow artifact
(`spec-ledger-<target>.tar.gz`) for 14 days. Nothing is released or signed. macOS's Gatekeeper checks
software downloaded from outside the App Store for a signature and notarization
([Apple Platform Security](https://support.apple.com/guide/security/gatekeeper-and-runtime-protection-sec5599b66df/web)),
so it holds back an unsigned binary downloaded through a browser. Clearing its quarantine attribute lets it
run (our judgment): `xattr -dr com.apple.quarantine spec-ledger`.
There is no Windows build; on Windows, use the Linux binary in WSL.

To try one in VS Code, unpack it and set the `specLedger.server.path` setting to the
`spec-ledger` executable inside.
