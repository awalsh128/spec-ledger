;;; emacs_smoke.el --- run by tests/test_editor_configs.py in Emacs batch mode  -*- lexical-binding: t; -*-

;; After editors/emacs/spec-ledger.el: opens the spec, starts eglot, edits the clause, and prints the
;; Flymake diagnostics once the re-accepting warning arrives.

;;; Code:

(require 'eglot)
(require 'flymake)

(defconst spec-ledger-smoke-wait 30 "Seconds to wait for each step.")

;; Batch Emacs has no Markdown package; this stands in for it, as the config names markdown-mode.
(unless (fboundp 'markdown-mode)
  (define-derived-mode markdown-mode text-mode "Markdown"))

(defun spec-ledger-smoke--wait (what done)
  "Wait until DONE returns non-nil, or exit with an error naming WHAT."
  (let ((deadline (+ (float-time) spec-ledger-smoke-wait)))
    (while (not (funcall done))
      (when (> (float-time) deadline)
        (message "timed out waiting for %s" what)
        (kill-emacs 1))
      (accept-process-output nil 0.1))))

(defun spec-ledger-smoke--warnings ()
  (seq-filter (lambda (diagnostic) (string-search "re-accept" (flymake-diagnostic-text diagnostic)))
              (flymake-diagnostics)))

(defun spec-ledger-smoke (spec)
  "Open SPEC, start eglot from `eglot-server-programs', edit the clause and print the warnings."
  (find-file spec)
  (markdown-mode)
  (call-interactively #'eglot)
  (spec-ledger-smoke--wait "eglot to connect" #'eglot-current-server)
  (goto-char (point-min))
  (search-forward "10%")
  (replace-match "15%")
  ;; eglot sends the change from an idle timer, and batch Emacs is never idle.
  (eglot--signal-textDocument/didChange)
  (spec-ledger-smoke--wait "the re-accepting warning"
                           (lambda () (flymake-start) (spec-ledger-smoke--warnings)))
  (dolist (diagnostic (spec-ledger-smoke--warnings))
    (princ (format "%d: %s\n"
                   (1- (line-number-at-pos (flymake-diagnostic-beg diagnostic)))
                   (flymake-diagnostic-text diagnostic))))
  (kill-emacs 0))

;;; emacs_smoke.el ends here
