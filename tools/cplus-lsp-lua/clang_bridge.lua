-- clang_bridge.lua: Invokes clang+ and clang-format for C+ LSP.
-- LuaJIT / Lua 5.1 compatible.

local M = {}

local include_cache = {}

local function shell_quote(s)
  return "'" .. tostring(s):gsub("'", "'\\''") .. "'"
end

local function write_temp_file(text)
  local tmp = os.tmpname()
  local f, err = io.open(tmp, "wb")
  if not f then
    return nil, err
  end
  f:write(text or "")
  f:close()
  return tmp
end

local function build_include_flags(file_path, include_paths)
  local flags = {}
  if file_path and file_path ~= "" then
    local dir = file_path:match("^(.*)/[^/]+$")
    if dir and dir ~= "" then
      table.insert(flags, "-I" .. shell_quote(dir))
    end
  end
  if include_paths then
    for _, p in ipairs(include_paths) do
      if p and p ~= "" then
        table.insert(flags, "-I" .. shell_quote(p))
      end
    end
  end
  return table.concat(flags, " ")
end

local function run_cmd(cmd)
  local p = io.popen(cmd .. " 2>&1", "r")
  if not p then
    return ""
  end
  local out = p:read("*a") or ""
  p:close()
  return out
end

function M.run_diagnostics(compiler_path, file_path, text, include_paths)
  local diags = {}
  if not compiler_path or compiler_path == "" then
    return diags
  end
  local tmp = write_temp_file(text)
  if not tmp then
    return diags
  end

  local inc_flags = build_include_flags(file_path, include_paths)
  local cmd = string.format(
    "%s -fsyntax-only -fno-color-diagnostics -x c+ %s %s",
    shell_quote(compiler_path),
    inc_flags,
    shell_quote(tmp)
  )
  local out = run_cmd(cmd)
  os.remove(tmp)

  for line in out:gmatch("[^\r\n]+") do
    local fpath, lnum, col, sev_str, msg =
      line:match("^([^:]+):(%d+):(%d+):%s*(%w+):%s*(.+)$")
    if fpath and lnum and col and sev_str and msg then
      -- Only report diagnostics for the active buffer (temp file) or matching file_path
      if fpath == tmp or fpath == file_path then
        local sev = 1
        if sev_str == "warning" then
          sev = 2
        elseif sev_str == "note" then
          sev = 3
        end
        local l0 = math.max(0, tonumber(lnum) - 1)
        local c0 = math.max(0, tonumber(col) - 1)
        table.insert(diags, {
          range = {
            start = { line = l0, character = c0 },
            ["end"] = { line = l0, character = c0 + 1 },
          },
          severity = sev,
          source = "clang+",
          message = msg,
        })
      end
    end
  end

  return diags
end

function M.resolve_includes(compiler_path, file_path, text, include_paths)
  if not compiler_path or compiler_path == "" then
    return {}
  end
  local inc_lines = {}
  for ln in (text or ""):gmatch("[^\r\n]+") do
    if ln:match("^%s*#%s*include") then
      inc_lines[#inc_lines + 1] = ln
    end
  end
  if #inc_lines == 0 then
    return {}
  end
  local cache_key = (file_path or "") .. "\0" .. table.concat(inc_lines, "\n")
  if include_cache[cache_key] then
    return include_cache[cache_key]
  end

  local tmp = write_temp_file(text)
  if not tmp then
    return {}
  end

  local inc_flags = build_include_flags(file_path, include_paths)
  local cmd = string.format(
    "%s -E -H -x c+ %s %s -o /dev/null",
    shell_quote(compiler_path),
    inc_flags,
    shell_quote(tmp)
  )
  local out = run_cmd(cmd)
  os.remove(tmp)

  local seen = {}
  local result = {}
  for line in out:gmatch("[^\r\n]+") do
    local hpath = line:match("^%.+%s+(.+)$")
    if hpath and not seen[hpath] then
      seen[hpath] = true
      table.insert(result, hpath)
    end
  end

  include_cache[cache_key] = result
  return result
end

function M.run_code_completion(compiler_path, file_path, text, line_1based, col_1based, include_paths)
  local items = {}
  if not compiler_path or compiler_path == "" then
    return items
  end
  local tmp = write_temp_file(text)
  if not tmp then
    return items
  end

  local inc_flags = build_include_flags(file_path, include_paths)
  local loc = string.format("%s:%d:%d", tmp, tonumber(line_1based) or 1, tonumber(col_1based) or 1)
  local cmd = string.format(
    "%s -fsyntax-only -fno-color-diagnostics -x c+ %s -Xclang -code-completion-at=%s %s",
    shell_quote(compiler_path),
    inc_flags,
    shell_quote(loc),
    shell_quote(tmp)
  )
  local out = run_cmd(cmd)
  os.remove(tmp)

  local seen = {}
  for line in out:gmatch("[^\r\n]+") do
    local label, sig = line:match("^COMPLETION:%s*([^%s:]+)%s*:%s*(.+)$")
    if not label then
      label = line:match("^COMPLETION:%s*(.+)$")
      sig = ""
    end
    if label and label ~= "Pattern" and not seen[label] then
      seen[label] = true
      table.insert(items, {
        label = label,
        signature = sig or "",
      })
    end
  end

  return items
end

function M.get_system_include_dirs(compiler_path)
  local candidates = { "/usr/include", "/usr/local/include" }
  local existing = {}
  for _, dir in ipairs(candidates) do
    local ok = os.execute("test -d " .. shell_quote(dir))
    if ok == 0 or ok == true then
      table.insert(existing, dir)
    end
  end
  return existing
end

function M.run_clang_format(text)
  local tmp = write_temp_file(text)
  if not tmp then
    return nil
  end
  local cmd = "clang-format " .. shell_quote(tmp)
  local p = io.popen(cmd .. " 2>/dev/null", "r")
  if not p then
    os.remove(tmp)
    return nil
  end
  local out = p:read("*a")
  local ok = p:close()
  os.remove(tmp)
  if (ok == true or ok == 0) and out and out ~= "" then
    return out
  end
  return nil
end

return M
