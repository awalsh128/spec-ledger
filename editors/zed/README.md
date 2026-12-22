# spec-ledger for Zed

An extension that runs `spec-ledger lsp` for Markdown files. It finds `spec-ledger` on the `PATH`
(`uv tool install --from . 'spec-ledger[lsp]'` in a clone of the repository), or at the path you set in Zed's
settings. A binary from CI ([`packaging/`](../../packaging)) works there too. Nothing is downloaded.

```jsonc
{
  "lsp": {
    "spec-ledger": {
      "binary": { "path": "/path/to/spec-ledger" },
    },
  },
}
```

Open Zed in the project that holds `spec-ledger.yaml`, so the server reports on it.

What you get: failing, changed and orphaned clauses and the re-accepting warning as diagnostics, each clause's
status and open questions on hover, and a code action that opens the clause on the review page. Zed's
documentation lists no code lens support (our reading of it), so expect no status line above each clause.

It is not published to Zed's extension registry yet. To try it, install it from this folder with **zed:
install dev extension**; Zed builds it with your Rust toolchain from `rustup`. **zed: open log** shows its
errors.

CI runs `cargo test` (the choice of server command), Clippy and rustfmt, and builds the extension for
`wasm32-wasip2`. Its behaviour in Zed is checked by hand.
