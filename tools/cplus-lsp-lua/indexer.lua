-- indexer.lua: Regex/line-based C+ symbol indexer for cplus-lsp-lua.
-- LuaJIT / Lua 5.1 compatible.

local Indexer = {}
Indexer.__index = Indexer

function Indexer.new()
  return setmetatable({
    files = {},
    structs = {},
    enums = {},
    funcs = {},
    vars = {},
    macros = {},
    concepts = {},
  }, Indexer)
end

local function trim(s)
  return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end

local function split_lines(text)
  local lines = {}
  for line in (text .. "\n"):gmatch("([^\r\n]*)\r?\n") do
    table.insert(lines, line)
  end
  return lines
end

local function clean_doc_block(raw_lines)
  local out = {}
  for _, l in ipairs(raw_lines) do
    local s = trim(l)
    s = s:gsub("^/%*%*+", ""):gsub("%*/$", "")
    s = s:gsub("^%*%s?", "")
    s = s:gsub("^///%s?", "")
    s = trim(s)
    if s ~= "" then
      table.insert(out, s)
    end
  end
  return table.concat(out, "\n")
end

local function parse_params(param_str)
  local params = {}
  if not param_str then
    return params
  end
  local s = trim(param_str)
  if s == "" or s == "void" then
    return params
  end
  for part in s:gmatch("[^,]+") do
    local p = trim(part)
    -- Strip default value
    p = p:gsub("%s*=.*$", "")
    p = trim(p)
    local ptype, pname = p:match("^(.-)%s+([%a_][%w_]*)$")
    if ptype and pname then
      table.insert(params, { type = trim(ptype), name = pname })
    else
      table.insert(params, { type = p, name = "" })
    end
  end
  return params
end

local function count_braces(line)
  local open_c, close_c = 0, 0
  for _ in line:gmatch("{") do open_c = open_c + 1 end
  for _ in line:gmatch("}") do close_c = close_c + 1 end
  return open_c - close_c
end

function Indexer:update_document(path, text)
  if not path or not text then
    return
  end

  local file_rec = {
    path = path,
    lines = split_lines(text),
    refs = {},
    defs = {},
    funcs = {},
    vars = {},
  }
  self.files[path] = file_rec

  local pending_doc = {}
  local pending_template = nil
  local brace_depth = 0
  local current_ns = {}
  local ns_depths = {}
  local current_struct = nil
  local struct_depth = 0
  local current_access = "public"
  local current_func = nil
  local func_depth = 0
  local in_block_comment = false

  for lnum, raw_line in ipairs(file_rec.lines) do
    local line = trim(raw_line)

    -- Collect identifier references
    for ident in raw_line:gmatch("[%a_][%w_]*") do
      if not file_rec.refs[ident] then
        file_rec.refs[ident] = {}
      end
      table.insert(file_rec.refs[ident], lnum)
    end

    -- Handle block comments / Doxygen
    if in_block_comment then
      table.insert(pending_doc, line)
      if line:find("%*/") then
        in_block_comment = false
      end
    elseif line:match("^/%*%*") then
      pending_doc = { line }
      if not line:find("%*/") then
        in_block_comment = true
      end
    elseif line:match("^///") then
      table.insert(pending_doc, line)
    elseif line == "" then
      -- keep pending_doc across blank lines? reset if not template
    else
      local doc = #pending_doc > 0 and clean_doc_block(pending_doc) or ""
      if not line:match("^template%s*<") then
        pending_doc = {}
      end

      -- #define macro
      local mname, mrest = line:match("^#%s*define%s+([%a_][%w_]*)(.*)$")
      if mname then
        self.macros[mname] = {
          name = mname,
          kind = "macro",
          signature = "#define " .. mname .. (mrest or ""),
          doc = doc,
          file = path,
          line = lnum,
        }
        table.insert(file_rec.defs, { name = mname, line = lnum, kind = "macro" })
      end

      -- template<...>
      local tpl = line:match("^template%s*(%b<>)(.*)$")
      if tpl then
        pending_template = tpl
        line = trim(line:sub(#("template") + #tpl + 1))
      end

      -- namespace
      local ns_name = line:match("^namespace%s+([%a_][%w_]*)%s*{?")
      if ns_name then
        table.insert(current_ns, ns_name)
        table.insert(ns_depths, brace_depth + 1)
      end

      -- concept
      local cname, cexpr = line:match("^concept%s+([%a_][%w_]*)%s*=%s*(.-);?$")
      if cname then
        self.concepts[cname] = {
          name = cname,
          kind = "concept",
          signature = "concept " .. cname .. " = " .. (cexpr or ""),
          doc = doc,
          template_params = pending_template,
          file = path,
          line = lnum,
        }
        table.insert(file_rec.defs, { name = cname, line = lnum, kind = "concept" })
        pending_template = nil
      end

      -- enum struct / enum class
      local ename, ebase = line:match("^enum%s+[sc][tl][ra][us][cs]t?%s+([%a_][%w_]*)%s*:?%s*([%a_][%w_:]*)")
      if not ename then
        ename = line:match("^enum%s+struct%s+([%a_][%w_]*)") or line:match("^enum%s+class%s+([%a_][%w_]*)")
      end
      if ename then
        self.enums[ename] = {
          name = ename,
          kind = "enum",
          signature = line:gsub("{.*$", ""),
          underlying = ebase or "int",
          doc = doc,
          file = path,
          line = lnum,
        }
        table.insert(file_rec.defs, { name = ename, line = lnum, kind = "enum" })
        pending_template = nil
      end

      -- struct definition
      local sname = line:match("^struct%s+([%a_][%w_]*)%s*{") or line:match("^struct%s+([%a_][%w_]*)%s*$")
      if sname and not line:find(";") then
        local st = {
          name = sname,
          kind = "struct",
          signature = (pending_template and ("template" .. pending_template .. " ") or "") .. "struct " .. sname,
          doc = doc,
          template_params = pending_template,
          file = path,
          line = lnum,
          members = {},
          embeds = {},
          friends = {},
        }
        self.structs[sname] = st
        table.insert(file_rec.defs, { name = sname, line = lnum, kind = "struct" })
        current_struct = st
        struct_depth = brace_depth + 1
        current_access = "public"
        pending_template = nil
      elseif current_struct then
        -- Inside struct
        local acc = line:match("^(public|protected|private)%s*:")
        if acc then
          current_access = acc
        elseif line:match("^@embed%s+") then
          local etype = line:match("^@embed%s+([%a_][%w_:<>%s%*]+);") or line:match("^@embed%s+([%a_][%w_]+)")
          if etype then
            etype = trim(etype):gsub("<.*$", "")
            table.insert(current_struct.embeds, { name = etype, access = current_access })
          end
        elseif line:match("^friend%s+") then
          local fname = line:match("^friend%s+.-([%a_][%w_]*)%s*%(")
          if fname then
            current_struct.friends[fname] = true
          end
        else
          local ftype, fname = line:match("^([%a_][%w_:%*%s<>]-)%s+([%a_][%w_]*)%s*;")
          if ftype and fname then
            table.insert(current_struct.members, {
              name = fname,
              type_str = trim(ftype),
              access = current_access,
              origin_struct = current_struct.name,
              via_embed = false,
              doc = doc,
            })
          end
        end
      end

      -- Function declaration / definition (including extern "C" / extern)
      if not current_struct then
        local clean_fn = line:gsub("^extern%s+\"C\"%s+", ""):gsub("^extern%s+", "")
        local ret_and_name, param_str = clean_fn:match("^([%a_][%w_:%*%s<>~]-)%s*([%b()])")
        local kw_skip = { ["if"] = true, ["while"] = true, ["for"] = true, ["switch"] = true, ["return"] = true, ["sizeof"] = true }
        if ret_and_name and param_str then
          local rtype, fname = ret_and_name:match("^(.-)%s+([%a_][%w_:~]*)$")
          if rtype and fname and fname ~= "" and not kw_skip[fname] and not kw_skip[trim(rtype)] and not clean_fn:match("^typedef%s+") then
            local full_name = fname
            if #current_ns > 0 and not fname:find("::") then
              full_name = table.concat(current_ns, "::") .. "::" .. fname
            end
            local params = parse_params(param_str:sub(2, -2))
            local f_rec = {
              name = full_name,
              short_name = fname,
              kind = "function",
              signature = trim(clean_fn:gsub("{.*$", ""):gsub(";%s*$", "")),
              return_type = trim(rtype),
              params = params,
              doc = doc,
              template_params = pending_template,
              file = path,
              line = lnum,
              end_line = lnum,
            }
            self.funcs[full_name] = f_rec
            if full_name ~= fname and not self.funcs[fname] then
              self.funcs[fname] = f_rec
            end
            table.insert(file_rec.defs, { name = full_name, line = lnum, kind = "function" })
            table.insert(file_rec.funcs, f_rec)
            if line:find("{") and not line:find("}") then
              current_func = f_rec
              func_depth = brace_depth + 1
            end
            pending_template = nil
          end
        else
          -- Variable declaration
          local vtype, vname = line:match("^([%a_][%w_:%*%s<>]-)%s+([%a_][%w_]*)%s*[=;]")
          if vtype and vname and not line:match("^return%s+") and not line:match("^typedef%s+") then
            local v_rec = {
              name = vname,
              kind = "variable",
              type_str = trim(vtype),
              signature = trim(line:gsub(";%s*$", "")),
              doc = doc,
              file = path,
              line = lnum,
              scope_func = current_func and current_func.name or nil,
            }
            self.vars[vname] = v_rec
            table.insert(file_rec.vars, v_rec)
            table.insert(file_rec.defs, { name = vname, line = lnum, kind = "variable" })
          end
        end
      end
    end

    brace_depth = brace_depth + count_braces(raw_line)
    if current_struct and brace_depth < struct_depth then
      current_struct = nil
    end
    if current_func and brace_depth < func_depth then
      current_func.end_line = lnum
      current_func = nil
    end
    while #ns_depths > 0 and brace_depth < ns_depths[#ns_depths] do
      table.remove(ns_depths)
      table.remove(current_ns)
    end
  end
end

function Indexer:lookup_symbol(name, uri, line, col)
  if not name or name == "" then
    return nil
  end
  local sym = self.funcs[name]
    or self.structs[name]
    or self.enums[name]
    or self.concepts[name]
    or self.macros[name]
    or self.vars[name]
  if not sym then
    return nil
  end
  return {
    name = sym.name,
    kind = sym.kind,
    signature = sym.signature,
    doc = sym.doc,
    template_params = sym.template_params,
    params = sym.params,
    file = sym.file,
  }
end

function Indexer:get_visible_members(struct_name, enclosing_func)
  local result = {}
  local visited = {}

  local function collect(sname, via_embed, outer_struct)
    if visited[sname] then
      return
    end
    visited[sname] = true
    local st = self.structs[sname]
    if not st then
      return
    end
    local is_friend = enclosing_func and (
      (st.friends and st.friends[enclosing_func])
      or (outer_struct and outer_struct.friends and outer_struct.friends[enclosing_func])
    )
    for _, m in ipairs(st.members) do
      local visible = false
      if m.access == "public" then
        visible = true
      elseif m.access == "protected" and (is_friend or via_embed) then
        visible = true
      elseif m.access == "private" and not via_embed and st.friends and st.friends[enclosing_func] then
        visible = true
      end
      if visible then
        table.insert(result, {
          name = m.name,
          type_str = m.type_str,
          access = m.access,
          origin_struct = st.name,
          via_embed = via_embed,
          doc = m.doc,
        })
      end
    end
    for _, emb in ipairs(st.embeds) do
      collect(emb.name, true, outer_struct or st)
    end
  end

  collect(struct_name, false, nil)
  return result
end

function Indexer:get_all_symbols()
  local list = {}
  local function add_map(m)
    for name, rec in pairs(m) do
      table.insert(list, { name = name, kind = rec.kind })
    end
  end
  add_map(self.structs)
  add_map(self.enums)
  add_map(self.funcs)
  add_map(self.vars)
  add_map(self.macros)
  add_map(self.concepts)
  return list
end

function Indexer:find_enclosing_function(path, line)
  local frec = self.files[path]
  if not frec then
    return nil
  end
  for _, fn in ipairs(frec.funcs) do
    if line >= fn.line and line <= fn.end_line then
      return fn.name
    end
  end
  return nil
end

function Indexer:resolve_var_type(path, line, var_name)
  local frec = self.files[path]
  if frec then
    for i = #frec.vars, 1, -1 do
      local v = frec.vars[i]
      if v.name == var_name and v.line <= line then
        return v.type_str
      end
    end
  end
  if self.vars[var_name] then
    return self.vars[var_name].type_str
  end
  return nil
end

function Indexer:find_definitions(name)
  local defs = {}
  for path, frec in pairs(self.files) do
    for _, d in ipairs(frec.defs) do
      if d.name == name then
        table.insert(defs, { file = path, line = d.line, kind = d.kind })
      end
    end
  end
  return defs
end

function Indexer:find_references(name)
  local refs = {}
  for path, frec in pairs(self.files) do
    local lines = frec.refs[name]
    if lines then
      for _, lnum in ipairs(lines) do
        table.insert(refs, { file = path, line = lnum })
      end
    end
  end
  return refs
end

function Indexer:get_type_supertypes(name)
  local st = self.structs[name]
  if not st then
    return {}
  end
  local out = {}
  for _, emb in ipairs(st.embeds) do
    table.insert(out, emb.name)
  end
  return out
end

function Indexer:get_type_subtypes(name)
  local out = {}
  for sname, st in pairs(self.structs) do
    for _, emb in ipairs(st.embeds) do
      if emb.name == name then
        table.insert(out, sname)
        break
      end
    end
  end
  return out
end

return Indexer
