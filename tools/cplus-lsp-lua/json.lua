-- Pure LuaJIT (Lua 5.1) JSON encoder/decoder.

local M = {}

local null_mt = {}
M.null = setmetatable({}, null_mt)

local array_mt = {}
function M.empty_array()
  return setmetatable({}, array_mt)
end

function M.is_array(t)
  if type(t) ~= "table" then return false end
  if getmetatable(t) == array_mt then return true end
  local n = #t
  if n == 0 then
    return next(t) == nil and false
  end
  local count = 0
  for k in pairs(t) do
    if type(k) ~= "number" or k < 1 or k > n or math.floor(k) ~= k then
      return false
    end
    count = count + 1
  end
  return count == n
end

local escape_map = {
  ['"']  = '\\"',
  ['\\'] = '\\\\',
  ['\b'] = '\\b',
  ['\f'] = '\\f',
  ['\n'] = '\\n',
  ['\r'] = '\\r',
  ['\t'] = '\\t',
}

local function encode_str(s)
  return '"' .. s:gsub('[%z\1-\31\\"]', function(c)
    return escape_map[c] or string.format("\\u%04x", c:byte())
  end) .. '"'
end

local function encode_val(v, buf)
  local tv = type(v)
  if v == nil or v == M.null then
    buf[#buf + 1] = "null"
  elseif tv == "boolean" then
    buf[#buf + 1] = v and "true" or "false"
  elseif tv == "number" then
    if v ~= v or v == math.huge or v == -math.huge then
      buf[#buf + 1] = "null"
    else
      buf[#buf + 1] = string.format("%.17g", v)
    end
  elseif tv == "string" then
    buf[#buf + 1] = encode_str(v)
  elseif tv == "table" then
    if M.is_array(v) then
      buf[#buf + 1] = "["
      local n = #v
      for i = 1, n do
        if i > 1 then buf[#buf + 1] = "," end
        encode_val(v[i], buf)
      end
      buf[#buf + 1] = "]"
    else
      buf[#buf + 1] = "{"
      local first = true
      for k, val in pairs(v) do
        if type(k) == "string" and val ~= nil then
          if not first then buf[#buf + 1] = "," end
          first = false
          buf[#buf + 1] = encode_str(k)
          buf[#buf + 1] = ":"
          encode_val(val, buf)
        end
      end
      buf[#buf + 1] = "}"
    end
  else
    error("unsupported JSON type: " .. tv)
  end
end

function M.encode(val)
  local buf = {}
  encode_val(val, buf)
  return table.concat(buf)
end

-- Decoder
local decode_val

local function skip_ws(s, i)
  local _, j = s:find("^[ \t\r\n]*", i)
  return (j or i - 1) + 1
end

local function utf8_from_codepoint(cp)
  if cp < 0x80 then
    return string.char(cp)
  elseif cp < 0x800 then
    return string.char(
      0xC0 + math.floor(cp / 64),
      0x80 + (cp % 64)
    )
  elseif cp < 0x10000 then
    return string.char(
      0xE0 + math.floor(cp / 4096),
      0x80 + (math.floor(cp / 64) % 64),
      0x80 + (cp % 64)
    )
  else
    return string.char(
      0xF0 + math.floor(cp / 262144),
      0x80 + (math.floor(cp / 4096) % 64),
      0x80 + (math.floor(cp / 64) % 64),
      0x80 + (cp % 64)
    )
  end
end

local unescape_map = {
  ['"']  = '"',
  ['\\'] = '\\',
  ['/']  = '/',
  ['b']  = '\b',
  ['f']  = '\f',
  ['n']  = '\n',
  ['r']  = '\r',
  ['t']  = '\t',
}

local function decode_str(s, i)
  i = i + 1 -- skip opening '"'
  local buf = {}
  local len = #s
  while i <= len do
    local c = s:sub(i, i)
    if c == '"' then
      return table.concat(buf), i + 1
    elseif c == '\\' then
      local esc = s:sub(i + 1, i + 1)
      if unescape_map[esc] then
        buf[#buf + 1] = unescape_map[esc]
        i = i + 2
      elseif esc == 'u' then
        local hex = s:sub(i + 2, i + 5)
        local cp = tonumber(hex, 16)
        if not cp then error("invalid \\u escape at " .. i) end
        i = i + 6
        if cp >= 0xD800 and cp <= 0xDBFF and s:sub(i, i + 1) == "\\u" then
          local hex2 = s:sub(i + 2, i + 5)
          local cp2 = tonumber(hex2, 16)
          if cp2 and cp2 >= 0xDC00 and cp2 <= 0xDFFF then
            cp = 0x10000 + ((cp - 0xD800) * 0x400) + (cp2 - 0xDC00)
            i = i + 6
          end
        end
        buf[#buf + 1] = utf8_from_codepoint(cp)
      else
        error("invalid escape \\" .. esc .. " at " .. i)
      end
    else
      local next_special = s:find('[\\"]', i)
      if not next_special then error("unterminated string") end
      buf[#buf + 1] = s:sub(i, next_special - 1)
      i = next_special
    end
  end
  error("unterminated string")
end

local function decode_num(s, i)
  local _, j, num_str = s:find("^(-?%d+%.?%d*[eE]?[+-]?%d*)", i)
  if not num_str then error("invalid number at " .. i) end
  local n = tonumber(num_str)
  if not n then error("invalid number '" .. num_str .. "' at " .. i) end
  return n, j + 1
end

local function decode_arr(s, i)
  i = skip_ws(s, i + 1)
  local arr = {}
  if s:sub(i, i) == ']' then
    return setmetatable(arr, array_mt), i + 1
  end
  local idx = 1
  while true do
    local val
    val, i = decode_val(s, i)
    arr[idx] = val
    idx = idx + 1
    i = skip_ws(s, i)
    local c = s:sub(i, i)
    if c == ']' then
      return arr, i + 1
    elseif c == ',' then
      i = skip_ws(s, i + 1)
    else
      error("expected ',' or ']' at " .. i)
    end
  end
end

local function decode_obj(s, i)
  i = skip_ws(s, i + 1)
  local obj = {}
  if s:sub(i, i) == '}' then
    return obj, i + 1
  end
  while true do
    if s:sub(i, i) ~= '"' then error("expected string key at " .. i) end
    local k
    k, i = decode_str(s, i)
    i = skip_ws(s, i)
    if s:sub(i, i) ~= ':' then error("expected ':' at " .. i) end
    i = skip_ws(s, i + 1)
    local val
    val, i = decode_val(s, i)
    obj[k] = val
    i = skip_ws(s, i)
    local c = s:sub(i, i)
    if c == '}' then
      return obj, i + 1
    elseif c == ',' then
      i = skip_ws(s, i + 1)
    else
      error("expected ',' or '}' at " .. i)
    end
  end
end

decode_val = function(s, i)
  i = skip_ws(s, i)
  local c = s:sub(i, i)
  if c == '"' then
    return decode_str(s, i)
  elseif c == '{' then
    return decode_obj(s, i)
  elseif c == '[' then
    return decode_arr(s, i)
  elseif c == 't' and s:sub(i, i + 3) == "true" then
    return true, i + 4
  elseif c == 'f' and s:sub(i, i + 4) == "false" then
    return false, i + 5
  elseif c == 'n' and s:sub(i, i + 3) == "null" then
    return M.null, i + 4
  elseif c == '-' or (c >= '0' and c <= '9') then
    return decode_num(s, i)
  else
    error("unexpected character '" .. c .. "' at " .. i)
  end
end

function M.decode(str)
  if type(str) ~= "string" then error("expected string") end
  local val, _ = decode_val(str, 1)
  return val
end

return M
