local M = {}
local formatter = require("formatter")

local unpack_fn = table.unpack or unpack

local CPLUS_KEYWORDS = {
    "auto", "break", "case", "char", "const", "consteval", "constexpr", "constinit",
    "continue", "default", "do", "double", "else", "enum", "extern", "false",
    "float", "for", "friend", "goto", "if", "inline", "int", "long",
    "namespace", "private", "protected", "public", "register", "requires", "restrict",
    "return", "short", "signed", "sizeof", "static", "static_assert", "struct",
    "switch", "template", "true", "typedef", "typename", "union", "unsigned",
    "using", "void", "volatile", "while", "concept", "class",
}

local DOXYGEN_TAGS = {
    { label = "@param", detail = "Document a function parameter" },
    { label = "@return", detail = "Document the return value" },
    { label = "@brief", detail = "Short summary description" },
    { label = "@tparam", detail = "Document a template parameter" },
    { label = "@note", detail = "Add a note" },
    { label = "@warning", detail = "Add a warning" },
    { label = "@deprecated", detail = "Mark as deprecated" },
    { label = "@see", detail = "Cross-reference another symbol" },
    { label = "@file", detail = "Document a file" },
    { label = "@code", detail = "Start a code block" },
    { label = "@endcode", detail = "End a code block" },
}

local PP_DIRECTIVES = {
    "include", "define", "undef", "ifdef", "ifndef", "if",
    "elif", "else", "endif", "pragma", "error", "warning", "line",
}

local SEMANTIC_TOKEN_TYPES = {
    namespace = 0,
    type = 1,
    struct = 2,
    enum = 3,
    enumMember = 4,
    ["function"] = 5,
    parameter = 6,
    variable = 7,
    property = 8,
    macro = 9,
    keyword = 10,
    operator = 11,
    typeParameter = 12,
}

local KEYWORD_SET = {}
for _, kw in ipairs(CPLUS_KEYWORDS) do
    KEYWORD_SET[kw] = true
end

local function uri_to_path(uri)
    if not uri then return nil end
    local path = uri:gsub("^file://", "")
    path = path:gsub("%%(%x%x)", function(h)
        return string.char(tonumber(h, 16))
    end)
    return path
end

local function path_to_uri(path)
    if not path then return nil end
    if path:match("^file://") then return path end
    return "file://" .. path
end

local function split_lines(text)
    local lines = {}
    if not text then return lines end
    local pos = 1
    while true do
        local s, e = text:find("\r?\n", pos)
        if not s then
            lines[#lines + 1] = text:sub(pos)
            break
        end
        lines[#lines + 1] = text:sub(pos, s - 1)
        pos = e + 1
    end
    return lines
end

local function get_doc_text(server, uri)
    if server.documents and server.documents[uri] then
        local doc = server.documents[uri]
        if type(doc) == "table" then
            return doc.text or doc.content or ""
        end
        return doc
    end
    if server.get_document_text then
        return server:get_document_text(uri) or ""
    end
    local path = uri_to_path(uri)
    if path then
        local f = io.open(path, "r")
        if f then
            local content = f:read("*a")
            f:close()
            return content or ""
        end
    end
    return ""
end

local function get_line_at(text, line_idx)
    local lines = split_lines(text)
    return lines[line_idx + 1] or "", lines
end

local function is_ident_char(ch)
    return ch:match("[%w_]") ~= nil
end

local function word_at_position(line, char_idx)
    if not line or #line == 0 then return "", 0, 0 end
    local col = math.min(math.max(char_idx + 1, 1), #line + 1)
    local s = col
    while s > 1 and is_ident_char(line:sub(s - 1, s - 1)) do
        s = s - 1
    end
    local e = col - 1
    while e < #line and is_ident_char(line:sub(e + 1, e + 1)) do
        e = e + 1
    end
    if e < s then return "", char_idx, char_idx end
    return line:sub(s, e), s - 1, e
end

local function is_in_comment(lines, line_idx, char_idx)
    local in_block = false
    for i = 1, line_idx + 1 do
        local line = lines[i] or ""
        local limit = (i == line_idx + 1) and math.min(char_idx, #line) or #line
        local j = 1
        local in_str = false
        local str_ch = nil
        while j <= limit do
            local ch = line:sub(j, j)
            local two = line:sub(j, j + 1)
            if in_block then
                if two == "*/" then
                    in_block = false
                    j = j + 2
                else
                    j = j + 1
                end
            elseif in_str then
                if ch == "\\" then
                    j = j + 2
                elseif ch == str_ch then
                    in_str = false
                    j = j + 1
                else
                    j = j + 1
                end
            else
                if two == "//" then
                    if i == line_idx + 1 then
                        return true
                    end
                    break
                elseif two == "/*" then
                    in_block = true
                    j = j + 2
                elseif ch == '"' or ch == "'" then
                    in_str = true
                    str_ch = ch
                    j = j + 1
                else
                    j = j + 1
                end
            end
        end
    end
    return in_block
end

local function format_doxygen(doc)
    if not doc or doc == "" then return nil end
    local lines = split_lines(doc)
    local out = {}
    for _, l in ipairs(lines) do
        local clean = l:gsub("^%s*/?%*+%s?", ""):gsub("%s*%*/%s*$", "")
        clean = clean:gsub("^%s*///?%s?", "")
        clean = clean:gsub("@brief%s+", "")
        clean = clean:gsub("@param%s+(%S+)%s*", "**param** `%1`: ")
        clean = clean:gsub("@tparam%s+(%S+)%s*", "**tparam** `%1`: ")
        clean = clean:gsub("@return%s*", "**return**: ")
        clean = clean:gsub("@note%s*", "**note**: ")
        clean = clean:gsub("@warning%s*", "**warning**: ")
        if clean ~= "" then
            out[#out + 1] = clean
        end
    end
    if #out == 0 then return nil end
    return table.concat(out, "\n\n")
end

local function make_completion_item(label, kind, detail, doc)
    local item = {
        label = label,
        kind = kind or 1,
        insertText = label,
        insertTextFormat = 1,
    }
    if detail and detail ~= "" then
        item.detail = detail
    end
    local md = format_doxygen(doc)
    if md then
        item.documentation = { kind = "markdown", value = md }
    end
    return item
end

local function list_headers_in_dir(dir, prefix, results, seen, is_workspace)
    local cmd = string.format('ls -1 "%s" 2>/dev/null', dir)
    local p = io.popen(cmd)
    if not p then return end
    for entry in p:lines() do
        if entry:match("%.h$") or entry:match("%.h%+$") or entry:match("%.hp$") or entry:match("%.hpp$") then
            local rel = prefix ~= "" and (prefix .. "/" .. entry) or entry
            if not seen[rel] then
                seen[rel] = true
                results[#results + 1] = make_completion_item(
                    rel,
                    17,
                    is_workspace and "workspace header" or "system header"
                )
            end
        end
    end
    p:close()
end

local function handle_completion(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local pos = params.position or { line = 0, character = 0 }
    local text = get_doc_text(server, uri)
    local line, lines = get_line_at(text, pos.line)
    local before = line:sub(1, pos.character)

    -- 1. Inside comments: ONLY Doxygen @-tags
    if is_in_comment(lines, pos.line, pos.character) then
        local items = {}
        for _, tag in ipairs(DOXYGEN_TAGS) do
            items[#items + 1] = make_completion_item(tag.label, 14, tag.detail)
        end
        return { isIncomplete = false, items = items }
    end

    -- 2. #include <...> or #include "..."
    local inc_sys = before:match("^%s*#%s*include%s*<([^>]*)$")
    if inc_sys ~= nil then
        local items = {}
        local seen = {}
        if server.clang_bridge and server.clang_bridge.get_system_include_dirs then
            local dirs = server.clang_bridge.get_system_include_dirs(server.clang_path) or {}
            for _, d in ipairs(dirs) do
                list_headers_in_dir(d, "", items, seen, false)
            end
        end
        return { isIncomplete = false, items = items }
    end

    local inc_ws = before:match('^%s*#%s*include%s*"([^"]*)$')
    if inc_ws ~= nil then
        local items = {}
        local seen = {}
        local root = server.root_path or "."
        list_headers_in_dir(root, "", items, seen, true)
        return { isIncomplete = false, items = items }
    end

    -- 3. #directive at start of line
    local pp_prefix = before:match("^%s*#([%a_]*)$")
    if pp_prefix ~= nil then
        local items = {}
        for _, dir in ipairs(PP_DIRECTIVES) do
            if dir:sub(1, #pp_prefix) == pp_prefix then
                items[#items + 1] = make_completion_item(dir, 14, "preprocessor directive")
            end
        end
        return { isIncomplete = false, items = items }
    end

    local items = {}
    local seen = {}
    local function add_unique(item)
        if item and item.label and not seen[item.label] then
            seen[item.label] = true
            items[#items + 1] = item
        end
    end

    -- 4. Member access (. or ->)
    local obj_name = before:match("([%w_]+)%s*%.%s*[%w_]*$") or before:match("([%w_]+)%s*%->%s*[%w_]*$")
    if obj_name and server.indexer then
        local var_type = server.indexer.resolve_var_type and server.indexer:resolve_var_type(uri, pos.line, obj_name)
        if var_type and server.indexer.get_visible_members then
            local members = server.indexer:get_visible_members(var_type, uri, pos.line) or {}
            for _, m in ipairs(members) do
                add_unique(make_completion_item(m.name, m.kind or 5, m.type or m.signature, m.doc))
            end
        end
    end

    -- 5. Scope access (::)
    local scope_name = before:match("([%w_:]+)::[%w_]*$")
    if scope_name and server.indexer and server.indexer.get_scope_members then
        local members = server.indexer:get_scope_members(scope_name) or {}
        for _, m in ipairs(members) do
            add_unique(make_completion_item(m.name, m.kind or 6, m.signature or m.type, m.doc))
        end
    end

    -- Merge clang_bridge.run_code_completion
    if server.clang_bridge and server.clang_bridge.run_code_completion then
        local path = uri_to_path(uri)
        local ok, cc_items = pcall(server.clang_bridge.run_code_completion, path, pos.line + 1, pos.character + 1, text)
        if ok and type(cc_items) == "table" then
            for _, ci in ipairs(cc_items) do
                add_unique(make_completion_item(ci.label or ci.name, ci.kind or 6, ci.detail, ci.doc))
            end
        end
    end

    -- 6. General >=1-char identifier completion
    local ident = before:match("([%w_]+)$")
    if not obj_name and not scope_name and ident and #ident >= 1 then
        if server.indexer and server.indexer.search_symbols then
            local syms = server.indexer:search_symbols(ident) or {}
            for _, s in ipairs(syms) do
                add_unique(make_completion_item(s.name, s.kind or 6, s.signature or s.detail, s.doc))
            end
        end
        for _, kw in ipairs(CPLUS_KEYWORDS) do
            if kw:sub(1, #ident) == ident then
                add_unique(make_completion_item(kw, 14, "keyword"))
            end
        end
    end

    return { isIncomplete = false, items = items }
end

local function handle_hover(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local pos = params.position or { line = 0, character = 0 }
    local text = get_doc_text(server, uri)
    local line = get_line_at(text, pos.line)
    local word = word_at_position(line, pos.character)
    if word == "" or not server.indexer or not server.indexer.lookup_symbol then
        return nil
    end

    local sym = server.indexer:lookup_symbol(word, uri, pos.line)
    if not sym then return nil end

    local parts = {}
    local sig = sym.signature or sym.type or sym.name
    parts[#parts + 1] = "```cplus\n" .. sig .. "\n```"
    local md = format_doxygen(sym.doc)
    if md then
        parts[#parts + 1] = md
    end
    return {
        contents = {
            kind = "markdown",
            value = table.concat(parts, "\n\n"),
        },
    }
end

local function handle_signature_help(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local pos = params.position or { line = 0, character = 0 }
    local text = get_doc_text(server, uri)
    local line = get_line_at(text, pos.line)
    local before = line:sub(1, pos.character)

    local depth = 0
    local comma_count = 0
    local open_idx = nil
    for i = #before, 1, -1 do
        local ch = before:sub(i, i)
        if ch == ")" then
            depth = depth + 1
        elseif ch == "(" then
            if depth == 0 then
                open_idx = i
                break
            else
                depth = depth - 1
            end
        elseif ch == "," and depth == 0 then
            comma_count = comma_count + 1
        end
    end

    if not open_idx then return nil end
    local fn_name = before:sub(1, open_idx - 1):match("([%w_]+)%s*$")
    if not fn_name or not server.indexer or not server.indexer.lookup_symbol then
        return nil
    end

    local sym = server.indexer:lookup_symbol(fn_name, uri, pos.line)
    if not sym then return nil end

    local sig_params = {}
    if type(sym.params) == "table" then
        for _, p in ipairs(sym.params) do
            sig_params[#sig_params + 1] = { label = p.label or p.name or "" }
        end
    end

    return {
        signatures = {
            {
                label = sym.signature or (fn_name .. "()"),
                documentation = format_doxygen(sym.doc),
                parameters = sig_params,
            },
        },
        activeSignature = 0,
        activeParameter = comma_count,
    }
end

local function make_location(uri, line, col, end_col)
    return {
        uri = path_to_uri(uri),
        range = {
            start = { line = line or 0, character = col or 0 },
            ["end"] = { line = line or 0, character = end_col or (col or 0) },
        },
    }
end

local function handle_goto(server, params, method)
    local uri = params.textDocument and params.textDocument.uri
    local pos = params.position or { line = 0, character = 0 }
    local text = get_doc_text(server, uri)
    local line = get_line_at(text, pos.line)
    local word = word_at_position(line, pos.character)
    if word == "" or not server.indexer or not server.indexer.lookup_symbol then
        return nil
    end

    local sym = server.indexer:lookup_symbol(word, uri, pos.line)
    if not sym then return nil end

    if method == "textDocument/typeDefinition" and sym.type and server.indexer.lookup_symbol then
        local tsym = server.indexer:lookup_symbol(sym.type, uri, pos.line)
        if tsym and tsym.uri then
            return make_location(tsym.uri, tsym.line, tsym.col, (tsym.col or 0) + #sym.type)
        end
    end

    if sym.uri then
        return make_location(sym.uri, sym.line, sym.col, (sym.col or 0) + #word)
    end
    return nil
end

local function handle_references(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local pos = params.position or { line = 0, character = 0 }
    local text = get_doc_text(server, uri)
    local line = get_line_at(text, pos.line)
    local word = word_at_position(line, pos.character)
    if word == "" then return {} end

    if server.indexer and server.indexer.find_references then
        return server.indexer:find_references(word, uri, pos.line) or {}
    end

    local locs = {}
    local lines = split_lines(text)
    for idx, l in ipairs(lines) do
        local s = 1
        while true do
            local a, b = l:find("%f[%w_]" .. word:gsub("(%W)", "%%%1") .. "%f[^%w_]", s)
            if not a then break end
            locs[#locs + 1] = make_location(uri, idx - 1, a - 1, b)
            s = b + 1
        end
    end
    return locs
end

local function handle_document_highlight(server, params)
    local locs = handle_references(server, params)
    local highlights = {}
    for _, loc in ipairs(locs) do
        highlights[#highlights + 1] = { range = loc.range, kind = 1 }
    end
    return highlights
end

local function handle_prepare_rename(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local pos = params.position or { line = 0, character = 0 }
    local text = get_doc_text(server, uri)
    local line = get_line_at(text, pos.line)
    local word, s_col, e_col = word_at_position(line, pos.character)
    if word == "" or KEYWORD_SET[word] then return nil end
    return {
        range = {
            start = { line = pos.line, character = s_col },
            ["end"] = { line = pos.line, character = e_col },
        },
        placeholder = word,
    }
end

local function handle_rename(server, params)
    local new_name = params.newName
    if not new_name or new_name == "" then return nil end
    local locs = handle_references(server, params)
    local changes = {}
    for _, loc in ipairs(locs) do
        local u = loc.uri
        if not changes[u] then changes[u] = {} end
        changes[u][#changes[u] + 1] = {
            range = loc.range,
            newText = new_name,
        }
    end
    return { changes = changes }
end

local function handle_document_symbol(server, params)
    local uri = params.textDocument and params.textDocument.uri
    if server.indexer and server.indexer.get_document_symbols then
        return server.indexer:get_document_symbols(uri) or {}
    end
    return {}
end

local function handle_workspace_symbol(server, params)
    local query = params.query or ""
    if server.indexer and server.indexer.search_symbols then
        local syms = server.indexer:search_symbols(query) or {}
        local out = {}
        for _, s in ipairs(syms) do
            out[#out + 1] = {
                name = s.name,
                kind = s.kind or 6,
                location = make_location(s.uri or "", s.line or 0, s.col or 0, (s.col or 0) + #s.name),
            }
        end
        return out
    end
    return {}
end

local function handle_semantic_tokens(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local text = get_doc_text(server, uri)
    local lines = split_lines(text)
    local data = {}
    local prev_line = 0
    local prev_col = 0

    local function push_token(line_idx, col_idx, len, token_type)
        local d_line = line_idx - prev_line
        local d_col = (d_line == 0) and (col_idx - prev_col) or col_idx
        data[#data + 1] = d_line
        data[#data + 1] = d_col
        data[#data + 1] = len
        data[#data + 1] = token_type
        data[#data + 1] = 0
        prev_line = line_idx
        prev_col = col_idx
    end

    for idx, line in ipairs(lines) do
        local i = 1
        local n = #line
        while i <= n do
            local ch = line:sub(i, i)
            if line:sub(i, i + 1) == "//" then
                break
            elseif ch == "#" and line:sub(1, i - 1):match("^%s*$") then
                local m = line:match("^#[%a_]+", i)
                if m then
                    push_token(idx - 1, i - 1, #m, SEMANTIC_TOKEN_TYPES.macro)
                    i = i + #m
                else
                    i = i + 1
                end
            elseif ch == "`" then
                push_token(idx - 1, i - 1, 1, SEMANTIC_TOKEN_TYPES.operator)
                i = i + 1
            elseif ch:match("[%a_]") then
                local word = line:match("^[%a_][%w_]*", i)
                if KEYWORD_SET[word] then
                    push_token(idx - 1, i - 1, #word, SEMANTIC_TOKEN_TYPES.keyword)
                end
                i = i + #word
            else
                i = i + 1
            end
        end
    end

    return { data = data }
end

local function handle_folding_range(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local text = get_doc_text(server, uri)
    local lines = split_lines(text)
    local stack = {}
    local ranges = {}

    for idx, line in ipairs(lines) do
        for i = 1, #line do
            local ch = line:sub(i, i)
            if ch == "{" then
                stack[#stack + 1] = idx - 1
            elseif ch == "}" and #stack > 0 then
                local start_line = table.remove(stack)
                if idx - 1 > start_line then
                    ranges[#ranges + 1] = {
                        startLine = start_line,
                        endLine = idx - 1,
                        kind = "region",
                    }
                end
            end
        end
    end
    return ranges
end

local function handle_formatting(server, params)
    local uri = params.textDocument and params.textDocument.uri
    local text = get_doc_text(server, uri)
    local lines = split_lines(text)
    local formatted = formatter.format(text, params.options)
    return {
        {
            range = {
                start = { line = 0, character = 0 },
                ["end"] = { line = #lines, character = 0 },
            },
            newText = formatted,
        }
    }
end

local function handle_type_hierarchy(server, params, direction)
    local uri = params.textDocument and params.textDocument.uri
    if not server.indexer then return {} end
    if direction == "prepare" then
        local pos = params.position or { line = 0, character = 0 }
        local text = get_doc_text(server, uri)
        local line = get_line_at(text, pos.line)
        local word, s_col, e_col = word_at_position(line, pos.character)
        if word == "" then return {} end
        return {
            {
                name = word,
                kind = 23,
                uri = uri,
                range = { start = { line = pos.line, character = s_col }, ["end"] = { line = pos.line, character = e_col } },
                selectionRange = { start = { line = pos.line, character = s_col }, ["end"] = { line = pos.line, character = e_col } },
            },
        }
    end
    return {}
end

function M.handle_request(server, method, params)
    params = params or {}
    if method == "textDocument/completion" then
        return handle_completion(server, params)
    elseif method == "textDocument/hover" then
        return handle_hover(server, params)
    elseif method == "textDocument/signatureHelp" then
        return handle_signature_help(server, params)
    elseif method == "textDocument/definition"
        or method == "textDocument/declaration"
        or method == "textDocument/typeDefinition" then
        return handle_goto(server, params, method)
    elseif method == "textDocument/references" then
        return handle_references(server, params)
    elseif method == "textDocument/documentHighlight" then
        return handle_document_highlight(server, params)
    elseif method == "textDocument/prepareRename" then
        return handle_prepare_rename(server, params)
    elseif method == "textDocument/rename" then
        return handle_rename(server, params)
    elseif method == "textDocument/documentSymbol" then
        return handle_document_symbol(server, params)
    elseif method == "workspace/symbol" then
        return handle_workspace_symbol(server, params)
    elseif method == "textDocument/semanticTokens/full" then
        return handle_semantic_tokens(server, params)
    elseif method == "textDocument/inlayHint" then
        return {}
    elseif method == "textDocument/foldingRange" then
        return handle_folding_range(server, params)
    elseif method == "textDocument/codeAction" then
        return {}
    elseif method == "textDocument/prepareTypeHierarchy" then
        return handle_type_hierarchy(server, params, "prepare")
    elseif method == "typeHierarchy/supertypes" then
        return handle_type_hierarchy(server, params, "super")
    elseif method == "typeHierarchy/subtypes" then
        return handle_type_hierarchy(server, params, "sub")
    elseif method == "textDocument/formatting" or method == "textDocument/rangeFormatting" then
        return handle_formatting(server, params)
    end
    return nil
end

return M
