# spec-ledger in Helix

[`languages.toml`](languages.toml) adds `spec-ledger lsp` to Helix's Markdown language, beside marksman.
Merge it into `~/.config/helix/languages.toml`, or into `.helix/languages.toml` in your project. It needs
`spec-ledger` with the `lsp` extra on the `PATH` (`uv tool install --from . 'spec-ledger[lsp]'` in a clone of
the repository).

Helix uses the workspace root (the git repository, or the folder you open) as the server's root, so open
Helix in the project that holds `spec-ledger.yaml`.

What you get: failing, changed and orphaned clauses and the re-accepting warning as diagnostics, and each
clause's status and open questions on hover. Helix's documentation lists no code lens support (our reading of
it), so expect no status line above each clause.

Not tested in CI: check it by hand with `hx --health markdown`, which should list `spec-ledger`.
