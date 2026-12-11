-- Pure-LuaJIT C+ formatter with brace indentation, access-label alignment,
-- Doxygen block comment alignment, and consecutive assignment/field alignment.
local M = {}

local function trim(s)
  return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end

local function make_indent(level, tab_size, insert_spaces)
  if level <= 0 then return "" end
  if insert_spaces then
    return string.rep(" ", level * tab_size)
  end
  return string.rep("\t", level)
end

-- Count net brace delta outside strings and comments on a single line.
local function brace_delta(line, in_block_comment)
  local opens, closes = 0, 0
  local i = 1
  local n = #line
  local in_str, in_chr = false, false
  while i <= n do
    local c = line:sub(i, i)
    local c2 = line:sub(i, i + 1)
    if in_block_comment then
      if c2 == "*/" then
        in_block_comment = false
        i = i + 2
      else
        i = i + 1
      end
    elseif in_str then
      if c == "\\" then
        i = i + 2
      elseif c == '"' then
        in_str = false
        i = i + 1
      else
        i = i + 1
      end
    elseif in_chr then
      if c == "\\" then
        i = i + 2
      elseif c == "'" then
        in_chr = false
        i = i + 1
      else
        i = i + 1
      end
    else
      if c2 == "//" then
        break
      elseif c2 == "/*" then
        in_block_comment = true
        i = i + 2
      elseif c == '"' then
        in_str = true
        i = i + 1
      elseif c == "'" then
        in_chr = true
        i = i + 1
      elseif c == "{" then
        opens = opens + 1
        i = i + 1
      elseif c == "}" then
        closes = closes + 1
        i = i + 1
      else
        i = i + 1
      end
    end
  end
  return opens, closes, in_block_comment
end

-- Align consecutive single-line `=` assignments in a slice of already-indented lines.
local function align_assignments(lines)
  local out = {}
  local i = 1
  while i <= #lines do
    local s = lines[i]
    local indent, lhs, op, rhs = s:match("^(%s*)([^=\n]-)%s*(`?=)%s*([^=\n]+)$")
    -- Avoid aligning ==, !=, <=, >=, for/if/while headers, or lines with { }
    if indent and lhs ~= "" and not lhs:match("[!<>]$")
       and not s:match("^%s*#")
       and not s:match("^%s*//")
       and not s:match("^%s*%*")
       and not s:match("[{}]")
       and not lhs:match("^%s*(if|while|for|return)%f[%W]") then
      local group = { { indent = indent, lhs = trim(lhs), op = op, rhs = trim(rhs) } }
      local j = i + 1
      while j <= #lines do
        local sj = lines[j]
        local ind2, l2, op2, r2 = sj:match("^(%s*)([^=\n]-)%s*(`?=)%s*([^=\n]+)$")
        if ind2 and ind2 == indent and l2 ~= "" and not l2:match("[!<>]$")
           and not sj:match("^%s*#") and not sj:match("^%s*//")
           and not sj:match("[{}]") then
          group[#group + 1] = { indent = ind2, lhs = trim(l2), op = op2, rhs = trim(r2) }
          j = j + 1
        else
          break
        end
      end
      if #group >= 2 then
        local max_lhs = 0
        for _, g in ipairs(group) do
          if #g.lhs > max_lhs then max_lhs = #g.lhs end
        end
        for _, g in ipairs(group) do
          local pad = string.rep(" ", max_lhs - #g.lhs)
          out[#out + 1] = g.indent .. g.lhs .. pad .. " " .. g.op .. " " .. g.rhs
        end
        i = j
      else
        out[#out + 1] = s
        i = i + 1
      end
    else
      out[#out + 1] = s
      i = i + 1
    end
  end
  return out
end

function M.format(text, opts)
  opts = opts or {}
  local tab_size = tonumber(opts.tabSize) or 4
  local insert_spaces = true
  if opts.insertSpaces == false then insert_spaces = false end

  local raw_lines = {}
  local norm = (text or ""):gsub("\r\n", "\n"):gsub("\r", "\n")
  for line in (norm .. "\n"):gmatch("(.-)\n") do
    raw_lines[#raw_lines + 1] = line
  end
  if #raw_lines > 0 and raw_lines[#raw_lines] == "" then
    raw_lines[#raw_lines] = nil
  end

  local formatted = {}
  local indent_level = 0
  local in_block_comment = false
  local blank_run = 0

  for _, raw in ipairs(raw_lines) do
    local t = trim(raw)
    if t == "" then
      blank_run = blank_run + 1
      if blank_run <= 1 then
        formatted[#formatted + 1] = ""
      end
    else
      blank_run = 0
      if in_block_comment then
        local _, closes, next_bc = brace_delta(t, true)
        in_block_comment = next_bc
        local ind = make_indent(indent_level, tab_size, insert_spaces)
        if t:sub(1, 1) == "*" then
          formatted[#formatted + 1] = ind .. " " .. t
        else
          formatted[#formatted + 1] = ind .. t
        end
        if closes > 0 then
          -- closing comment line doesn't change brace indent
        end
      elseif t:sub(1, 1) == "#" then
        -- Preprocessor directives always at column 0
        formatted[#formatted + 1] = t
      else
        local opens, closes, next_bc = brace_delta(t, false)
        local leading_closes = 0
        if t:sub(1, 1) == "}" then
          leading_closes = 1
        end
        local line_indent = math.max(0, indent_level - leading_closes)
        if t:match("^public:$") or t:match("^protected:$") or t:match("^private:$") then
          line_indent = math.max(0, line_indent - 1)
        end
        local ind = make_indent(line_indent, tab_size, insert_spaces)
        formatted[#formatted + 1] = ind .. t
        indent_level = math.max(0, indent_level + opens - closes)
        in_block_comment = next_bc
      end
    end
  end

  formatted = align_assignments(formatted)

  -- Trim trailing blank lines and ensure single trailing newline
  while #formatted > 0 and formatted[#formatted] == "" do
    formatted[#formatted] = nil
  end
  if #formatted == 0 then
    return ""
  end
  return table.concat(formatted, "\n") .. "\n"
end

return M
