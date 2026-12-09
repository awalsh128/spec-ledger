;;; spec-ledger.el --- spec-ledger's language server for Emacs with eglot  -*- lexical-binding: t; -*-

;; Emacs 29 or later, which includes eglot. Load this file from your init file, for example
;; (load "/path/to/spec-ledger.el"), then run M-x eglot in a spec.

;;; Code:

(require 'eglot)

(add-to-list 'eglot-server-programs
             '((markdown-mode gfm-mode markdown-ts-mode) . ("spec-ledger" "lsp")))

(provide 'spec-ledger)
;;; spec-ledger.el ends here
