local M = {}

local ns = vim.api.nvim_create_namespace("cplus_diagnostics")

function M.setup(opts)
  opts = opts or {}
  local compiler = opts.compiler or "/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+"

  vim.filetype.add({
    extension = {
      ["c+"] = "cplus",
      ["h+"] = "cplus",
    },
  })

  vim.api.nvim_create_autocmd({ "BufEnter", "BufWritePost" }, {
    pattern = { "*.c+", "*.h+" },
    callback = function(ev)
      local file = vim.api.nvim_buf_get_name(ev.buf)
      if file == "" then return end
      vim.fn.jobstart({ compiler, "-fsyntax-only", file }, {
        stderr_buffered = true,
        on_stderr = function(_, data)
          if not data then return end
          local diags = {}
          for _, line in ipairs(data) do
            local lnum, col, kind, msg = line:match("^.-:(%d+):(%d+):%s+(%a+):%s+(.*)$")
            if lnum and col and msg then
              local sev = vim.diagnostic.severity.INFO
              if kind == "error" then
                sev = vim.diagnostic.severity.ERROR
              elseif kind == "warning" then
                sev = vim.diagnostic.severity.WARN
              end
              table.insert(diags, {
                lnum = tonumber(lnum) - 1,
                col = tonumber(col) - 1,
                severity = sev,
                message = msg,
                source = "clang+",
              })
            end
          end
          vim.schedule(function()
            if vim.api.nvim_buf_is_valid(ev.buf) then
              vim.diagnostic.set(ns, ev.buf, diags)
            end
          end)
        end,
      })
    end,
  })
end

return M
