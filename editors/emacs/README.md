# spec-ledger in Emacs

[`spec-ledger.el`](spec-ledger.el) tells eglot to start `spec-ledger lsp` for Markdown buffers
(`markdown-mode`, `gfm-mode` or `markdown-ts-mode`). It needs Emacs 29 or later, a Markdown mode, and
`spec-ledger` with the `lsp` extra on the `PATH` (`uv tool install --from . 'spec-ledger[lsp]'` in a clone of
the repository).

Load it with `(load "/path/to/spec-ledger.el")`, open a spec in the project with `spec-ledger.yaml`, and run
`M-x eglot`; add `(add-hook 'markdown-mode-hook #'eglot-ensure)` (which covers `gfm-mode` too) and
`(add-hook 'markdown-ts-mode-hook #'eglot-ensure)` to start it on its own. eglot's project root must be that
project (a git repository root, or the folder you open; our reading of the project.el manual).

What you get: failing, changed and orphaned clauses and the re-accepting warning through Flymake, and each
clause's status and open questions through ElDoc. The eglot manual lists no code lens support (our reading of
it), so expect no status line above each clause. `M-x eglot-code-actions` on a clause opens it on the review
page in Emacs 30 or later: eglot answers the server's `window/showDocument` request from Emacs 30.1
([eglot.el in 30.1](https://github.com/emacs-mirror/emacs/blob/emacs-30.1/lisp/progmodes/eglot.el)), not in 29.3 ([eglot.el in 29.3](https://github.com/emacs-mirror/emacs/blob/emacs-29.3/lisp/progmodes/eglot.el)). On Emacs 29, install
eglot from GNU ELPA for it.

CI loads this file in Emacs batch mode and checks that the re-accepting warning arrives:
[`tests/test_editor_configs.py`](../../tests/test_editor_configs.py).
