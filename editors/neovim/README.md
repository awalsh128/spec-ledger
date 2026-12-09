# spec-ledger in Neovim

[`spec-ledger.lua`](spec-ledger.lua) starts `spec-ledger lsp` for Markdown files in a project with a
`spec-ledger.yaml`. It needs Neovim 0.11 or later and `spec-ledger` with the `lsp` extra on the `PATH`
(`uv tool install --from . 'spec-ledger[lsp]'` in a clone of the repository).

Load it from `init.lua` with `dofile("/path/to/spec-ledger.lua")`, or copy its lines there.

What you get: each clause's status as a code lens (Neovim leaves code lenses off by default; see
`:help lsp-codelens` for how your version turns them on), failing, changed and orphaned clauses as diagnostics, open questions on hover (`K`), and a warning
while you type that an edit will need re-accepting. The code action on a clause opens it on the review page.

CI loads this file in headless Neovim (0.11 and the latest release) and checks that the re-accepting warning
arrives: [`tests/test_editor_configs.py`](../../tests/test_editor_configs.py).
