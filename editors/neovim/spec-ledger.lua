-- spec-ledger's language server for Neovim 0.11 or later. Add this file to your config, for example with
-- `dofile(vim.fn.expand("~/path/to/spec-ledger.lua"))` in init.lua, or copy its lines there.
vim.lsp.config("spec_ledger", {
  cmd = { "spec-ledger", "lsp" },
  filetypes = { "markdown" },
  -- The server reports on the project whose spec-ledger.yaml is nearest above the open file.
  root_markers = { "spec-ledger.yaml" },
})
vim.lsp.enable("spec_ledger")
