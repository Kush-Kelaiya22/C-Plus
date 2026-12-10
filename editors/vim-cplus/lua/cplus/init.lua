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
      if file == "" then return   vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end
      vim.fn.jobstart({ compiler, "-fsyntax-only", file }, {
        stderr_buffered = true,
        on_stderr = function(_, data)
          if not data then return   vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end
          local diags = {}
          for _, line in ipairs(data) do
            local lnum, col, kind, msg = line:match("^.-:(%d+):(%d+):%s+(%a+):%s+(.*)$")
            if lnum and col and msg then
              local sev = vim.diagnostic.severity.INFO
              if kind == "error" then
                sev = vim.diagnostic.severity.ERROR
              elseif kind == "warning" then
                sev = vim.diagnostic.severity.WARN
                vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end
              table.insert(diags, {
                lnum = tonumber(lnum) - 1,
                col = tonumber(col) - 1,
                severity = sev,
                message = msg,
                source = "clang+",
              })
              vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end
            vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end
          vim.schedule(function()
            if vim.api.nvim_buf_is_valid(ev.buf) then
              vim.diagnostic.set(ns, ev.buf, diags)
              vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end
            vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end)
          vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end,
      })
      vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end,
  })
  vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(ev)
      vim.keymap.set("n", "gd", function()
        vim.cmd("normal! gd")
      end, { buffer = ev.buf, desc = "C+ Go to Definition" })
      vim.keymap.set("n", "K", function()
        local word = vim.fn.expand("<cword>")
        local docs = {
          ["@embed"] = "@embed Base; — offset-0 struct composition + field promotion + upcasting",
          ["__CPLUS__"] = "__CPLUS__ == 202612L",
          ["consteval"] = "consteval — immediate compile-time function",
          ["constinit"] = "constinit — static/thread-local constant initialization",
          ["concept"] = "concept — compile-time template constraint",
          ["requires"] = "requires — template constraint clause",
        }
        if docs[word] then
          vim.notify(docs[word], vim.log.levels.INFO, { title = "C+" })
        else
          vim.cmd("normal! K")
        end
      end, { buffer = ev.buf, desc = "C+ Hover Docs" })
    end,
  })
end

return M
