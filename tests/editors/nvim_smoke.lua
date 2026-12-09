-- Run by tests/test_editor_configs.py in headless Neovim, after editors/neovim/spec-ledger.lua and with a
-- spec open: waits for the server, edits the clause, and prints the diagnostics once the warning arrives.
local WAIT_MS = 30000
local CLAUSE_LINE = 2 -- "Gold members get 10% off.", from 0

local function fail(message)
  io.stderr:write(message .. "\n")
  vim.cmd("cquit 1")
end

local attached = vim.wait(WAIT_MS, function()
  return #vim.lsp.get_clients({ bufnr = 0, name = "spec_ledger" }) > 0
end, 100)
if not attached then
  fail("spec_ledger did not attach to " .. vim.api.nvim_buf_get_name(0))
end

vim.api.nvim_buf_set_lines(0, CLAUSE_LINE, CLAUSE_LINE + 1, false, { "Gold members get 15% off." })

local warned = vim.wait(WAIT_MS, function()
  for _, diagnostic in ipairs(vim.diagnostic.get(0)) do
    if diagnostic.message:find("re-accept", 1, true) then
      return true
    end
  end
  return false
end, 100)
if not warned then
  fail("no re-accepting warning arrived")
end

for _, diagnostic in ipairs(vim.diagnostic.get(0)) do
  io.stdout:write(string.format("%d: %s\n", diagnostic.lnum, diagnostic.message))
end
vim.cmd("qall!")
