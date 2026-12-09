# spec-ledger in Sublime Text

[`LSP.sublime-settings`](LSP.sublime-settings) adds a `spec-ledger` client to the
[LSP](https://packagecontrol.io/packages/LSP) package for Markdown files. Merge its `clients` entry into
**Preferences > Package Settings > LSP > Settings**. It needs `spec-ledger` with the `lsp` extra on the `PATH`
(`uv tool install --from . 'spec-ledger[lsp]'` in a clone of the repository).

Open the project folder that holds `spec-ledger.yaml`, so the server reports on it.

What you get: each clause's status as a code lens ([LSP features](https://lsp.sublimetext.io/features/)), failing, changed and orphaned clauses and the
re-accepting warning as diagnostics, and open questions on hover.

Not tested in CI: check it by hand with **LSP: Troubleshoot Server**.
