# spec-ledger for VS Code

Shows what [spec-ledger](https://github.com/awalsh128/spec-ledger) knows about each clause of a Markdown spec,
in the editor: a status line above each clause naming its status and the code hash, failing, changed and
orphaned clauses as problems, open questions on hover, and a warning while you type that an edit will need
re-accepting. Clicking a status opens the clause on the review page, where accepting and answering stay
yours.

It starts `spec-ledger lsp` in the first workspace folder that holds a `spec-ledger.yaml`; in a workspace
with several, a notice names the folders it skipped, which you can open in their own windows. The server only reads:
it never runs a check or writes a spec or record.

## Gutter icons and status bar

Each clause gets a gutter icon for its status; hover it for the status line, which names the evidence and the
code hash. No icon is a checkmark: a status always says what it rests on.

| Icon           | Status                                  |
| -------------- | --------------------------------------- |
| filled circle  | example-verified                        |
| filled diamond | property-checked                        |
| hollow circle  | human-confirmed                         |
| dotted circle  | unchecked                               |
| red cross      | failing                                 |
| warning        | source changed, or orphaned             |
| question mark  | ambiguous: a search left open questions |

The status bar counts the open spec's clauses by status, those needing attention first, and names the code hash
they were checked against; clicking it opens the review page (**spec-ledger: Open Review Page**).

## Requirements

- Linux or macOS. On Windows, open the project in [WSL](https://code.visualstudio.com/docs/remote/wsl), with
  `spec-ledger` installed there.
- `spec-ledger` with the `lsp` extra, on the `PATH` or set in `specLedger.server.path`:
  `uv tool install --from . 'spec-ledger[lsp]'` in a clone of the repository.
- Docker, for statuses that say whether stored evidence is current.

## Settings

| Setting                  | Default | Does                                                                   |
| ------------------------ | ------- | ---------------------------------------------------------------------- |
| `specLedger.server.path` | empty   | The `spec-ledger` command to run; empty finds `spec-ledger` on `PATH`. |

The log is in the **spec-ledger** output channel (**spec-ledger: Show Output**); set its level with
**Developer: Set Log Level...**.
