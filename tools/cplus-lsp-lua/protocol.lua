-- LSP JSON-RPC 2.0 protocol layer for cplus-lsp.

local json = require("json")
local indexer_mod = require("indexer")
local clang_bridge = require("clang_bridge")
local features = require("features")

local M = {}

local LspServer = {}
LspServer.__index = LspServer

function M.new_server()
  local self = setmetatable({}, LspServer)
  self.docs = {}
  self.compiler_path = "/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+"
  self.include_paths = {}
  self.workspace_roots = {}
  self.indexer = indexer_mod.new()
  self.shutdown_requested = false
  return self
end

function LspServer:uri_to_path(uri)
  if not uri then return nil end
  local path = uri:match("^file://(.*)$")
  if not path then return uri end
  path = path:gsub("%%(%x%x)", function(hex)
    return string.char(tonumber(hex, 16))
  end)
  return path
end

function LspServer:path_to_uri(path)
  if not path then return nil end
  if path:match("^file://") then return path end
  local encoded = path:gsub("([^%w%-%._~/])", function(c)
    return string.format("%%%02X", c:byte())
  end)
  return "file://" .. encoded
end

local function write_message(msg)
  local body = json.encode(msg)
  io.stdout:write("Content-Length: " .. tostring(#body) .. "\r\n\r\n" .. body)
  io.stdout:flush()
end

local function read_message()
  local content_length = nil
  while true do
    local line = io.stdin:read("*l")
    if not line then return nil end
    line = line:gsub("\r$", "")
    if line == "" then break end
    local len = line:match("^[Cc]ontent%-[Ll]ength:%s*(%d+)$")
    if len then
      content_length = tonumber(len)
    end
  end
  if not content_length or content_length <= 0 then return nil end
  local body = io.stdin:read(content_length)
  if not body or #body < content_length then return nil end
  local ok, msg = pcall(json.decode, body)
  if not ok then return nil end
  return msg
end

function LspServer:send_response(id, result)
  write_message({
    jsonrpc = "2.0",
    id = id,
    result = result ~= nil and result or json.null,
  })
end

function LspServer:send_error(id, code, message)
  write_message({
    jsonrpc = "2.0",
    id = id,
    error = { code = code, message = message },
  })
end

function LspServer:send_notification(method, params)
  write_message({
    jsonrpc = "2.0",
    method = method,
    params = params or {},
  })
end

function LspServer:index_and_diagnose(uri, text)
  local fpath = self:uri_to_path(uri)
  if not fpath then return end

  self.indexer:update_document(fpath, text)

  local includes = clang_bridge.resolve_includes(self.compiler_path, fpath, text, self.include_paths)
  if includes then
    for _, inc_path in ipairs(includes) do
      if not self.indexer.files[inc_path] then
        local f = io.open(inc_path, "r")
        if f then
          local inc_text = f:read("*a")
          f:close()
          self.indexer:update_document(inc_path, inc_text)
        end
      end
    end
  end

  local diags = clang_bridge.run_diagnostics(self.compiler_path, fpath, text, self.include_paths)
  self:send_notification("textDocument/publishDiagnostics", {
    uri = uri,
    diagnostics = diags or json.empty_array(),
  })
end

function LspServer:handle_initialize(params)
  if params then
    if params.rootUri then
      local p = self:uri_to_path(params.rootUri)
      if p then self.workspace_roots[#self.workspace_roots + 1] = p end
    elseif params.rootPath then
      self.workspace_roots[#self.workspace_roots + 1] = params.rootPath
    end
    if params.workspaceFolders and type(params.workspaceFolders) == "table" then
      for _, wf in ipairs(params.workspaceFolders) do
        if wf.uri then
          local p = self:uri_to_path(wf.uri)
          if p then self.workspace_roots[#self.workspace_roots + 1] = p end
        end
      end
    end
    local init_opts = params.initializationOptions
    if type(init_opts) == "table" then
      if type(init_opts.compilerPath) == "string" and init_opts.compilerPath ~= "" then
        self.compiler_path = init_opts.compilerPath
      end
      if type(init_opts.includePaths) == "table" then
        self.include_paths = init_opts.includePaths
      end
    end
  end

  return {
    capabilities = {
      textDocumentSync = 1,
      completionProvider = {
        triggerCharacters = { ".", ">", ":", "@", "#", "\"", "/" },
      },
      hoverProvider = true,
      signatureHelpProvider = {
        triggerCharacters = { "(", "," },
      },
      definitionProvider = true,
      declarationProvider = true,
      typeDefinitionProvider = true,
      referencesProvider = true,
      documentHighlightProvider = true,
      documentSymbolProvider = true,
      workspaceSymbolProvider = true,
      renameProvider = {
        prepareProvider = true,
      },
      foldingRangeProvider = true,
      codeActionProvider = true,
      typeHierarchyProvider = true,
      inlayHintProvider = true,
      documentFormattingProvider = true,
      semanticTokensProvider = {
        legend = {
          tokenTypes = {
            "namespace", "type", "struct", "enum", "enumMember",
            "function", "parameter", "variable", "property",
            "macro", "keyword", "operator", "typeParameter",
          },
          tokenModifiers = {
            "declaration", "definition", "readonly", "static",
          },
        },
        full = true,
      },
    },
    serverInfo = {
      name = "cplus-lsp-lua",
      version = "0.1.0",
    },
  }
end

function LspServer:handle_message(msg)
  local method = msg.method
  local id = msg.id
  local params = msg.params

  if not method then return end

  if method == "initialize" then
    self:send_response(id, self:handle_initialize(params))
  elseif method == "initialized" then
    -- no-op
  elseif method == "shutdown" then
    self.shutdown_requested = true
    self:send_response(id, json.null)
  elseif method == "exit" then
    os.exit(self.shutdown_requested and 0 or 1)
  elseif method == "workspace/didChangeConfiguration" then
    if params and type(params.settings) == "table" then
      local s = params.settings.cplus or params.settings
      if type(s) == "table" then
        if type(s.compilerPath) == "string" and s.compilerPath ~= "" then
          self.compiler_path = s.compilerPath
        end
        if type(s.includePaths) == "table" then
          self.include_paths = s.includePaths
        end
      end
    end
  elseif method == "textDocument/didOpen" then
    local td = params and params.textDocument
    if td and td.uri then
      self.docs[td.uri] = {
        text = td.text or "",
        version = td.version or 0,
        languageId = td.languageId or "cplus",
      }
      self:index_and_diagnose(td.uri, td.text or "")
    end
  elseif method == "textDocument/didChange" then
    local td = params and params.textDocument
    local changes = params and params.contentChanges
    if td and td.uri and changes and changes[1] then
      local doc = self.docs[td.uri] or { version = 0, languageId = "cplus" }
      doc.text = changes[#changes].text or ""
      doc.version = td.version or doc.version
      self.docs[td.uri] = doc
      self:index_and_diagnose(td.uri, doc.text)
    end
  elseif method == "textDocument/didSave" then
    local td = params and params.textDocument
    if td and td.uri then
      local doc = self.docs[td.uri]
      local text = (params.text) or (doc and doc.text)
      if not text then
        local fpath = self:uri_to_path(td.uri)
        local f = fpath and io.open(fpath, "r")
        if f then
          text = f:read("*a")
          f:close()
        end
      end
      if text then
        self:index_and_diagnose(td.uri, text)
      end
    end
  elseif method == "textDocument/didClose" then
    local td = params and params.textDocument
    if td and td.uri then
      self.docs[td.uri] = nil
      self:send_notification("textDocument/publishDiagnostics", {
        uri = td.uri,
        diagnostics = json.empty_array(),
      })
    end
  elseif method:match("^textDocument/") or method == "workspace/symbol" or method:match("^typeHierarchy/") then
    local ok, res = pcall(features.handle_request, self, method, params)
    if id ~= nil then
      if ok then
        self:send_response(id, res)
      else
        self:send_error(id, -32603, tostring(res))
      end
    end
  else
    if id ~= nil then
      self:send_error(id, -32601, "Method not found: " .. tostring(method))
    end
  end
end

function M.run_server()
  local server = M.new_server()
  while true do
    local msg = read_message()
    if not msg then break end
    server:handle_message(msg)
  end
end

return M
