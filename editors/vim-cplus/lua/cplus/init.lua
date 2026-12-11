-- Neovim C+ LSP integration using the bundled cplus-lsp server
local M = {}

local function find_server_cmd()
  local source = debug.getinfo(1, "S").source:sub(2)
  local plugin_root = vim.fn.fnamemodify(source, ":h:h:h")
  local bundled = plugin_root .. "/server/cplus-lsp"
  if vim.fn.executable(bundled) == 1 then
    return { "python3", bundled }
  end
  if vim.fn.executable("cplus-lsp") == 1 then
    return { "cplus-lsp" }
  end
  return nil
end

function M.setup(opts)
  opts = opts or {}
  local compiler = opts.compiler or "clang+"
  local include_paths = opts.include_paths or {}

  vim.api.nvim_create_autocmd("FileType", {
    pattern = "cplus",
    callback = function(args)
      local cmd = opts.cmd or find_server_cmd()
      if not cmd then
        vim.notify("cplus-lsp not found", vim.log.levels.WARN)
        return
      end
      local root_dir = vim.fs.dirname(
        vim.fs.find({ ".git", "Makefile", "CMakeLists.txt", "sdkconfig" }, {
          upward = true,
          path = vim.api.nvim_buf_get_name(args.buf),
        })[1] or vim.api.nvim_buf_get_name(args.buf)
      )
      vim.lsp.start({
        name = "cplus-lsp",
        cmd = cmd,
        root_dir = root_dir,
        init_options = {
          compilerPath = compiler,
          includePaths = include_paths,
        },
      })
    end,
  })
end

return M
