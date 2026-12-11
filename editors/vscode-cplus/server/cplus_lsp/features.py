"""LSP 3.17 feature handlers for C+ (cplus-lsp)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

try:
    from . import clang_bridge
except ImportError:  # pragma: no cover
    import clang_bridge  # type: ignore

SEMANTIC_TOKEN_TYPES = [
    "namespace",
    "type",
    "struct",
    "enum",
    "enumMember",
    "function",
    "parameter",
    "variable",
    "property",
    "macro",
    "keyword",
    "operator",
    "typeParameter",
]
_TOKEN_TYPE_INDEX = {t: i for i, t in enumerate(SEMANTIC_TOKEN_TYPES)}

CPLUS_KEYWORDS = [
    "@embed",
    "@noembed",
    "alignof",
    "auto",
    "break",
    "case",
    "concept",
    "const",
    "consteval",
    "constexpr",
    "constinit",
    "continue",
    "default",
    "do",
    "else",
    "enum",
    "enum struct",
    "false",
    "for",
    "friend",
    "if",
    "inline",
    "namespace",
    "nullptr",
    "private",
    "protected",
    "public",
    "requires",
    "return",
    "sizeof",
    "static",
    "struct",
    "switch",
    "template",
    "true",
    "typedef",
    "typename",
    "using",
    "void",
    "while",
]
_KEYWORD_SET = set(CPLUS_KEYWORDS)

DOXYGEN_TAGS = [
    ("@brief", "Brief description of the symbol"),
    ("@param", "Document a function parameter: @param name description"),
    ("@return", "Document the return value"),
    ("@tparam", "Document a template parameter"),
    ("@note", "Add a notable remark"),
    ("@warning", "Document a warning or precondition"),
    ("@deprecated", "Mark symbol as deprecated"),
    ("@see", "Cross-reference another symbol"),
    ("@file", "Document the current file"),
    ("@code", "Start a code example block"),
    ("@endcode", "End a code example block"),
]

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


# ---------------------------------------------------------------------------
# Helpers: URI, text positions, comment detection, Doxygen formatting
# ---------------------------------------------------------------------------


def _uri_to_path(uri: str) -> str:
    if uri.startswith("file://"):
        return unquote(urlparse(uri).path)
    return uri


def _path_to_uri(path: str) -> str:
    return Path(path).resolve().as_uri()


def _get_doc(server: Any, uri: str) -> str:
    docs = getattr(server, "docs", None)
    if docs is not None:
        if hasattr(docs, "get_text"):
            txt = docs.get_text(uri)
            if txt is not None:
                return txt
        elif uri in docs:
            return docs[uri]
    path = _uri_to_path(uri)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""
    return ""


def _line_col_to_offset(text: str, line: int, col: int) -> int:
    lines = text.splitlines(keepends=True)
    if line < 0:
        return 0
    if line >= len(lines):
        return len(text)
    return sum(len(lines[i]) for i in range(line)) + min(col, len(lines[line]))


def _offset_to_line_col(text: str, offset: int) -> tuple[int, int]:
    offset = max(0, min(offset, len(text)))
    line = text.count("\n", 0, offset)
    last_nl = text.rfind("\n", 0, offset)
    col = offset - (last_nl + 1) if last_nl != -1 else offset
    return line, col


def _word_at(text: str, line: int, col: int) -> tuple[str, int, int]:
    """Return (word, start_col, end_col) at (line, col)."""
    lines = text.splitlines()
    if line < 0 or line >= len(lines):
        return "", col, col
    ln = lines[line]
    c = min(col, len(ln))
    start = c
    while start > 0 and (ln[start - 1].isalnum() or ln[start - 1] == "_"):
        start -= 1
    end = c
    while end < len(ln) and (ln[end].isalnum() or ln[end] == "_"):
        end += 1
    return ln[start:end], start, end


def _is_in_comment(text: str, offset: int) -> bool:
    """Return True if offset is inside a // or /* */ comment (outside strings)."""
    i = 0
    n = min(offset, len(text))
    in_str = False
    str_ch = ""
    in_line_comment = False
    in_block_comment = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
        elif in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 1
        elif in_str:
            if ch == "\\":
                i += 1
            elif ch == str_ch:
                in_str = False
        else:
            if ch in ('"', "'"):
                in_str = True
                str_ch = ch
            elif ch == "/" and nxt == "/":
                in_line_comment = True
                i += 1
            elif ch == "/" and nxt == "*":
                in_block_comment = True
                i += 1
        i += 1
    return in_line_comment or in_block_comment


def _format_doxygen(raw_doc: str) -> str:
    """Format raw Doxygen comment text into clean Markdown."""
    if not raw_doc:
        return ""
    lines = []
    for ln in raw_doc.splitlines():
        s = ln.strip()
        for prefix in ("///", "//!", "/**", "/*", "*/", "*"):
            if s.startswith(prefix):
                s = s[len(prefix) :].strip()
                break
        if s:
            lines.append(s)
    out: list[str] = []
    params: list[str] = []
    ret = ""
    for ln in lines:
        if ln.startswith("@brief "):
            out.append(ln[7:].strip())
        elif ln.startswith("@param "):
            rest = ln[7:].strip().split(None, 1)
            if len(rest) == 2:
                params.append(f"- `{rest[0]}`: {rest[1]}")
            elif rest:
                params.append(f"- `{rest[0]}`")
        elif ln.startswith("@return "):
            ret = ln[8:].strip()
        elif ln.startswith("@tparam "):
            rest = ln[8:].strip().split(None, 1)
            if len(rest) == 2:
                params.append(f"- `template {rest[0]}`: {rest[1]}")
        elif ln.startswith("@note "):
            out.append(f"**Note:** {ln[6:].strip()}")
        elif ln.startswith("@warning "):
            out.append(f"**Warning:** {ln[9:].strip()}")
        else:
            out.append(ln)
    if params:
        out.append("\n**Parameters:**\n" + "\n".join(params))
    if ret:
        out.append(f"\n**Returns:** {ret}")
    return "\n\n".join(out).strip()


def _make_location(uri: str, line: int, col: int, length: int = 1) -> dict[str, Any]:
    return {
        "uri": uri,
        "range": {
            "start": {"line": max(0, line), "character": max(0, col)},
            "end": {"line": max(0, line), "character": max(0, col + max(1, length))},
        },
    }


def _sym_attr(sym: Any, name: str, default: Any = None) -> Any:
    if isinstance(sym, dict):
        if name in sym:
            return sym[name]
        loc = sym.get("loc")
    else:
        if hasattr(sym, name):
            return getattr(sym, name)
        loc = getattr(sym, "loc", None)
    if loc is not None:
        if name == "uri":
            p = loc.get("path", "") if isinstance(loc, dict) else getattr(loc, "path", "")
            return _path_to_uri(p) if p else default
        if name in ("line", "col", "end_line", "end_col"):
            return loc.get(name, default) if isinstance(loc, dict) else getattr(loc, name, default)
    return default


def _lsp_symbol_kind(kind_str: str) -> int:
    mapping = {
        "namespace": 3,
        "struct": 23,
        "class": 5,
        "enum": 10,
        "enumMember": 22,
        "function": 12,
        "method": 6,
        "field": 8,
        "property": 7,
        "variable": 13,
        "parameter": 13,
        "macro": 14,
        "type": 26,
        "typeParameter": 26,
        "concept": 11,
    }
    return mapping.get(str(kind_str).lower(), 13)


def _completion_kind(kind_str: str) -> int:
    mapping = {
        "function": 3,
        "method": 2,
        "field": 5,
        "property": 10,
        "variable": 6,
        "struct": 22,
        "class": 7,
        "enum": 13,
        "enumMember": 20,
        "namespace": 9,
        "keyword": 14,
        "macro": 15,
        "file": 17,
        "type": 25,
    }
    return mapping.get(str(kind_str).lower(), 1)


# ---------------------------------------------------------------------------
# 1. textDocument/completion
# ---------------------------------------------------------------------------


def _handle_completion(server: Any, params: dict[str, Any]) -> dict[str, Any]:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    line, col = pos["line"], pos["character"]
    text = _get_doc(server, uri)
    offset = _line_col_to_offset(text, line, col)

    lines = text.splitlines()
    cur_line = lines[line] if 0 <= line < len(lines) else ""
    before_cursor = cur_line[:col]

    # 1a. Inside comment -> ONLY Doxygen @-tags
    if _is_in_comment(text, offset):
        m = re.search(r"(@[A-Za-z_]*)$", before_cursor)
        if not m:
            return {"isIncomplete": False, "items": []}
        prefix = m.group(1)
        start_col = m.start(1)
        items = []
        for tag, desc in DOXYGEN_TAGS:
            if tag.startswith(prefix):
                items.append(
                    {
                        "label": tag,
                        "kind": 14,
                        "detail": "Doxygen tag",
                        "documentation": {"kind": "markdown", "value": desc},
                        "textEdit": {
                            "range": {
                                "start": {"line": line, "character": start_col},
                                "end": {"line": line, "character": col},
                            },
                            "newText": tag,
                        },
                    }
                )
        items.sort(key=lambda x: x["label"])
        return {"isIncomplete": False, "items": items}

    # 1b. #include "..."
    inc_match = re.search(r'#\s*include\s*"([^"]*)$', before_cursor)
    if inc_match:
        prefix = inc_match.group(1)
        items = _complete_include_files(server, uri, prefix, line, inc_match.start(1), col)
        return {"isIncomplete": False, "items": items}

    # 1c. #include <...>
    sys_inc_match = re.search(r'#\s*include\s*<([^>]*)$', before_cursor)
    if sys_inc_match:
        prefix = sys_inc_match.group(1)
        items = _complete_system_include_files(server, uri, prefix, line, sys_inc_match.start(1), col)
        return {"isIncomplete": False, "items": items}

    # 1d. Preprocessor directives (#inc, #def, ...)
    pp_match = re.match(r'^\s*(#\s*([a-zA-Z_]*))$', before_cursor)
    if pp_match:
        start_col = pp_match.start(1)
        prefix = pp_match.group(2)
        directives = [
            ("include", "Include a header file"),
            ("define", "Define a macro"),
            ("undef", "Undefine a macro"),
            ("ifdef", "Conditional if macro is defined"),
            ("ifndef", "Conditional if macro is not defined"),
            ("if", "Preprocessor conditional"),
            ("elif", "Preprocessor else-if"),
            ("else", "Preprocessor else"),
            ("endif", "End preprocessor conditional"),
            ("pragma", "Compiler pragma"),
            ("error", "Emit preprocessor error"),
            ("warning", "Emit preprocessor warning"),
            ("line", "Set line number"),
        ]
        items = [
            {
                "label": f"#{d}",
                "filterText": f"#{d}",
                "kind": 9,
                "detail": f"#{d} (preprocessor)",
                "documentation": {"kind": "markdown", "value": desc},
                "textEdit": {
                    "range": {
                        "start": {"line": line, "character": start_col},
                        "end": {"line": line, "character": col},
                    },
                    "newText": f"#{d}",
                },
            }
            for d, desc in directives
            if d.startswith(prefix)
        ]
        items.sort(key=lambda x: x["label"])
        return {"isIncomplete": False, "items": items}

    # 1d2. @ decorators (@embed, @noembed)
    dec_match = re.search(r"(@[A-Za-z_]*)$", before_cursor)
    if dec_match:
        prefix = dec_match.group(1)
        start_col = dec_match.start(1)
        cplus_decorators = (
            ("@embed", "Embed a base struct at offset 0 with enclosing access scope"),
            ("@noembed", "Prevent a struct from being embedded by another struct"),
        )
        items = [
            {
                "label": dec,
                "filterText": dec,
                "kind": 14,
                "detail": "C+ decorator",
                "documentation": {"kind": "markdown", "value": desc},
                "textEdit": {
                    "range": {
                        "start": {"line": line, "character": start_col},
                        "end": {"line": line, "character": col},
                    },
                    "newText": dec,
                },
            }
            for dec, desc in cplus_decorators
            if dec.startswith(prefix)
        ]
        return {"isIncomplete": False, "items": items}

    indexer = getattr(server, "indexer", None)
    seen: dict[str, dict[str, Any]] = {}

    def _add_item(
        label: str,
        kind: str = "variable",
        detail: str = "",
        doc: str = "",
    ) -> None:
        if not label or label in seen:
            return
        if label.startswith("__") and not prefix.startswith("_"):
            return
        start_col = max(0, col - len(prefix))
        item: dict[str, Any] = {
            "label": label,
            "kind": _completion_kind(kind),
            "textEdit": {
                "range": {
                    "start": {"line": line, "character": start_col},
                    "end": {"line": line, "character": col},
                },
                "newText": label,
            },
        }
        if detail:
            item["detail"] = detail
        formatted_doc = _format_doxygen(doc)
        if formatted_doc:
            item["documentation"] = {"kind": "markdown", "value": formatted_doc}
        seen[label] = item

    # 1c. Member access (. or ->)
    mem_match = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\.|->)\s*([A-Za-z_0-9]*)$", before_cursor)
    if mem_match:
        receiver, prefix = mem_match.group(1), mem_match.group(2)
        _merge_clang_completions(server, uri, text, line, col, prefix, _add_item)

        if indexer is not None:
            base_type = (
                indexer.resolve_var_type(uri, line, col, receiver)
                if hasattr(indexer, "resolve_var_type")
                else None
            )
            enclosing = (
                indexer.find_enclosing_function(uri, line, col)
                if hasattr(indexer, "find_enclosing_function")
                else None
            )
            if base_type and hasattr(indexer, "get_visible_members"):
                for m in indexer.get_visible_members(base_type, enclosing) or []:
                    name = _sym_attr(m, "name", "")
                    if name.startswith(prefix):
                        _add_item(
                            name,
                            _sym_attr(m, "kind", "field"),
                            _sym_attr(m, "signature", _sym_attr(m, "type", "")),
                            _sym_attr(m, "doc", ""),
                        )
        items = sorted(seen.values(), key=lambda x: x["label"])
        return {"isIncomplete": False, "items": items}

    # 1d. Scope resolution (::)
    scope_match = re.search(r"([A-Za-z_][A-Za-z0-9_:]*)::\s*([A-Za-z_0-9]*)$", before_cursor)
    if scope_match:
        scope_name, prefix = scope_match.group(1), scope_match.group(2)
        if indexer is not None and hasattr(indexer, "get_scope_members"):
            for m in indexer.get_scope_members(scope_name) or []:
                name = _sym_attr(m, "name", "")
                if name.startswith(prefix):
                    _add_item(
                        name,
                        _sym_attr(m, "kind", "function"),
                        _sym_attr(m, "signature", _sym_attr(m, "type", "")),
                        _sym_attr(m, "doc", ""),
                    )
        items = sorted(seen.values(), key=lambda x: x["label"])
        return {"isIncomplete": False, "items": items}

    # 1e. General identifier completion (require >= 1 identifier char)
    ident_match = re.search(r"(@?[A-Za-z_][A-Za-z0-9_]*)$", before_cursor)
    if not ident_match:
        return {"isIncomplete": False, "items": []}
    prefix = ident_match.group(1)

    _merge_clang_completions(server, uri, text, line, col, prefix, _add_item)

    if indexer is not None:
        cur_path = os.path.realpath(_uri_to_path(uri))
        allowed_paths: set[str] = {cur_path}
        files_map = getattr(indexer, "files", {}) or {}
        queue = [cur_path]
        while queue:
            p = queue.pop()
            fidx = files_map.get(p)
            if not fidx:
                continue
            for inc in getattr(fidx, "includes", []) or []:
                res_p, _ = _resolve_include_path(inc, p, server)
                if res_p is not None:
                    cand = os.path.realpath(str(res_p))
                    if cand not in allowed_paths:
                        allowed_paths.add(cand)
                        queue.append(cand)

        def _in_scope(sym_list: list[Any]) -> Any:
            for s in sym_list:
                sp = getattr(getattr(s, "loc", None), "path", "")
                if sp and os.path.realpath(sp) in allowed_paths:
                    return s
            return None

        for fname, flist in getattr(indexer, "funcs", {}).items():
            if fname.startswith(prefix) and flist:
                fn = _in_scope(flist)
                if not fn:
                    continue
                p_str = ", ".join(f"{pt} {pn}".strip() for pt, pn, _ in fn.params)
                sig = f"{fn.return_type} {fn.name}({p_str})".strip()
                doc_txt = fn.doc or f"Defined in `{os.path.basename(fn.loc.path)}`"
                _add_item(fname, "function", sig, doc_txt)
        for sname, slist in getattr(indexer, "structs", {}).items():
            if sname.startswith(prefix) and slist:
                st = _in_scope(slist)
                if not st:
                    continue
                doc_txt = st.doc or f"Defined in `{os.path.basename(st.loc.path)}`"
                _add_item(sname, "struct", f"struct {sname}", doc_txt)
        for ename, elist in getattr(indexer, "enums", {}).items():
            if ename.startswith(prefix) and elist:
                en = _in_scope(elist)
                if not en:
                    continue
                _add_item(ename, "enum", f"enum struct {ename}", en.doc or "")
                for m_name, _, _ in en.enumerators:
                    if m_name.startswith(prefix):
                        _add_item(m_name, "enumMember", f"{ename}::{m_name}", "")
        for vname, vlist in getattr(indexer, "vars", {}).items():
            if vname.startswith(prefix) and vlist:
                v = _in_scope(vlist)
                if not v:
                    continue
                _add_item(vname, "variable", v.type_str, v.doc or "")
        for mname, mlist in getattr(indexer, "macros", {}).items():
            if mname.startswith(prefix) and mlist:
                m = _in_scope(mlist)
                if not m:
                    continue
                _add_item(mname, "macro", f"#define {mname} {m.value}".strip(), m.doc or "")
        for cname, clist in getattr(indexer, "concepts", {}).items():
            if cname.startswith(prefix) and clist:
                c = _in_scope(clist)
                if not c:
                    continue
                _add_item(cname, "typeParameter", f"concept {cname}", c.doc or "")

    for kw in CPLUS_KEYWORDS:
        if kw.startswith(prefix):
            _add_item(kw, "keyword", "C+ keyword")

    builtin_types = (
        "bool", "char", "double", "false", "float", "int", "long", "nullptr",
        "short", "signed", "true", "unsigned", "void",
    )
    for bt in builtin_types:
        if bt.startswith(prefix):
            _add_item(bt, "keyword", "C+ built-in type")

    # Sort by usage frequency in current file (most used first), then alphabetically
    from collections import Counter
    freq = Counter(_IDENT_RE.findall(text))
    for it in seen.values():
        lbl = it["label"]
        cnt = min(freq.get(lbl, 0), 9999)
        tier = 0 if cnt > 0 else (1 if it.get("kind") == 14 else 2)
        it["sortText"] = f"{tier}_{9999 - cnt:04d}_{lbl}"

    items = sorted(seen.values(), key=lambda x: x["sortText"])
    return {"isIncomplete": False, "items": items}


def _merge_clang_completions(
    server: Any,
    uri: str,
    text: str,
    line: int,
    col: int,
    prefix: str,
    add_fn: Any,
) -> None:
    if not hasattr(clang_bridge, "run_code_completion"):
        return
    try:
        results = clang_bridge.run_code_completion(
            getattr(server, "compiler_path", "clang+"),
            _uri_to_path(uri),
            text,
            line + 1,
            col + 1,
            getattr(server, "include_paths", []),
        )
    except Exception:
        return
    indexer = getattr(server, "indexer", None)
    for entry in results or []:
        label = _sym_attr(entry, "label", _sym_attr(entry, "name", ""))
        if label and label.startswith(prefix):
            kind = _sym_attr(entry, "kind", "variable")
            if kind == "variable" and indexer is not None and label in getattr(indexer, "structs", {}):
                kind = "struct"
            add_fn(
                label,
                kind,
                _sym_attr(entry, "detail", ""),
                _sym_attr(entry, "doc", ""),
            )


def _complete_include_files(
    server: Any, uri: str, prefix: str, line: int = 0, start_col: int = 0, col: int = 0
) -> list[dict[str, Any]]:
    roots: list[Path] = []
    cur_dir = Path(_uri_to_path(uri)).parent
    if cur_dir.is_dir():
        roots.append(cur_dir)
    for inc in getattr(server, "include_paths", []) or []:
        p = Path(inc)
        if p.is_dir() and p not in roots:
            roots.append(p)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in roots:
        for p in root.rglob("*"):
            if p.is_file() and p.suffix in (".h", ".h+", ".hp", ".hpp"):
                rel = p.relative_to(root).as_posix()
                if rel.startswith(prefix) and rel not in seen:
                    seen.add(rel)
                    items.append(
                        {
                            "label": rel,
                            "kind": 17,
                            "detail": str(root),
                            "textEdit": {
                                "range": {
                                    "start": {"line": line, "character": start_col},
                                    "end": {"line": line, "character": col},
                                },
                                "newText": rel,
                            },
                        }
                    )
    items.sort(key=lambda x: x["label"])
    return items[:200]


def _complete_system_include_files(
    server: Any, uri: str, prefix: str, line: int = 0, start_col: int = 0, col: int = 0
) -> list[dict[str, Any]]:
    compiler_path = getattr(server, "compiler_path", "")
    sys_dirs = clang_bridge.get_system_include_dirs(compiler_path)
    roots: list[Path] = []
    cur_dir = Path(_uri_to_path(uri)).parent
    if cur_dir.is_dir():
        roots.append(cur_dir)
    for ws in getattr(server, "workspace_roots", []) or []:
        p = Path(ws)
        if p.is_dir() and p not in roots:
            roots.append(p)
    for inc in getattr(server, "include_paths", []) or []:
        p = Path(inc)
        if p.is_dir() and p not in roots:
            roots.append(p)
    for d in sys_dirs:
        p = Path(d)
        if p.is_dir() and p not in roots:
            roots.append(p)
    sub_dir = ""
    leaf_prefix = prefix
    if "/" in prefix:
        sub_dir, leaf_prefix = prefix.rsplit("/", 1)
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in roots:
        target_dir = (root / sub_dir) if sub_dir else root
        if not target_dir.is_dir():
            continue
        try:
            for p in target_dir.iterdir():
                name = p.name
                if not name.startswith(leaf_prefix):
                    continue
                if p.is_dir():
                    rel = f"{sub_dir}/{name}/" if sub_dir else f"{name}/"
                    if rel not in seen:
                        seen.add(rel)
                        items.append(
                            {
                                "label": rel,
                                "kind": 19,
                                "detail": str(root),
                                "textEdit": {
                                    "range": {
                                        "start": {"line": line, "character": start_col},
                                        "end": {"line": line, "character": col},
                                    },
                                    "newText": rel,
                                },
                            }
                        )
                elif p.is_file() and p.suffix in (".h", ".h+", ".hp", ".hpp", ""):
                    rel = f"{sub_dir}/{name}" if sub_dir else name
                    if rel not in seen:
                        seen.add(rel)
                        items.append(
                            {
                                "label": rel,
                                "kind": 17,
                                "detail": str(root),
                                "textEdit": {
                                    "range": {
                                        "start": {"line": line, "character": start_col},
                                        "end": {"line": line, "character": col},
                                    },
                                    "newText": rel,
                                },
                            }
                        )
        except OSError:
            pass
    items.sort(key=lambda x: x["label"])
    return items


# ---------------------------------------------------------------------------
# 2. textDocument/hover
# ---------------------------------------------------------------------------


def _handle_hover(server: Any, params: dict[str, Any]) -> dict[str, Any] | None:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    line, col = pos["line"], pos["character"]
    text = _get_doc(server, uri)
    lines = text.splitlines()
    if 0 <= line < len(lines):
        inc_m = re.match(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', lines[line])
        if inc_m and inc_m.start(1) <= col <= inc_m.end(1):
            inc_name = inc_m.group(1).strip()
            res_p, scope = _resolve_include_path(inc_name, _uri_to_path(uri), server)
            if res_p is not None:
                val = f"**Included file ({scope})**\n\n`{res_p}`"
            else:
                val = f"**Include not found**\n\n`{inc_name}`"
            return {
                "contents": {"kind": "markdown", "value": val},
                "range": {
                    "start": {"line": line, "character": inc_m.start(1)},
                    "end": {"line": line, "character": inc_m.end(1)},
                },
            }
    word, start_col, end_col = _word_at(text, line, col)
    if not word:
        return None

    indexer = getattr(server, "indexer", None)
    sym = None
    if indexer is not None and hasattr(indexer, "lookup_symbol"):
        sym = indexer.lookup_symbol(word, uri=uri, line=line, col=col)
    if sym is None:
        return None

    sig = _sym_attr(sym, "signature", "") or f"{_sym_attr(sym, 'type', '')} {word}".strip()
    sig = re.sub(r"\b(__restrict|__THROW|__wur)\b\s*", "", sig).strip()
    parts = [f"```cplus\n{sig}\n```"]

    meta: list[str] = []
    access = _sym_attr(sym, "access", "")
    if access:
        meta.append(f"Access: `{access}`")
    embed_origin = _sym_attr(sym, "embed_origin", "")
    if embed_origin:
        meta.append(f"Via `@embed {embed_origin}`")
    tparams = _sym_attr(sym, "template_params", "")
    if tparams:
        meta.append(f"Template: `template<{tparams}>`")
    if meta:
        parts.append(" | ".join(meta))

    doc = _format_doxygen(_sym_attr(sym, "doc", ""))
    if doc:
        parts.append(doc)

    return {
        "contents": {"kind": "markdown", "value": "\n\n---\n\n".join(parts)},
        "range": {
            "start": {"line": line, "character": start_col},
            "end": {"line": line, "character": end_col},
        },
    }


# ---------------------------------------------------------------------------
# 3. textDocument/signatureHelp
# ---------------------------------------------------------------------------


def _handle_signature_help(server: Any, params: dict[str, Any]) -> dict[str, Any] | None:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    line, col = pos["line"], pos["character"]
    text = _get_doc(server, uri)
    offset = _line_col_to_offset(text, line, col)

    # Walk backwards to find enclosing '('
    depth = 0
    commas = 0
    i = offset - 1
    open_paren = -1
    while i >= 0:
        ch = text[i]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth == 0:
                open_paren = i
                break
            depth -= 1
        elif ch == "," and depth == 0:
            commas += 1
        i -= 1
    if open_paren == -1:
        return None

    before_paren = text[:open_paren].rstrip()
    m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)$", before_paren)
    if not m:
        return None
    func_name = m.group(1)

    indexer = getattr(server, "indexer", None)
    if indexer is None or not hasattr(indexer, "lookup_symbol"):
        return None
    sym = indexer.lookup_symbol(func_name, uri=uri, line=line, col=col)
    if sym is None:
        return None

    sig_label = _sym_attr(sym, "signature", f"{func_name}()")
    raw_params = _sym_attr(sym, "params", []) or []
    param_infos = []
    for p in raw_params:
        p_label = _sym_attr(p, "label", str(p))
        p_doc = _sym_attr(p, "doc", "")
        info: dict[str, Any] = {"label": p_label}
        if p_doc:
            info["documentation"] = {"kind": "markdown", "value": p_doc}
        param_infos.append(info)

    sig_obj: dict[str, Any] = {
        "label": sig_label,
        "parameters": param_infos,
    }
    doc = _format_doxygen(_sym_attr(sym, "doc", ""))
    if doc:
        sig_obj["documentation"] = {"kind": "markdown", "value": doc}

    return {
        "signatures": [sig_obj],
        "activeSignature": 0,
        "activeParameter": min(commas, max(0, len(param_infos) - 1)),
    }


# ---------------------------------------------------------------------------
# 4. Definition / Declaration / TypeDefinition
# ---------------------------------------------------------------------------


def _handle_definition(server: Any, params: dict[str, Any], kind: str) -> Any:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    line, col = pos["line"], pos["character"]
    text = _get_doc(server, uri)
    # F12 on #include <...> or "..." opens the header
    for lnk in _handle_document_link(server, params):
        r = lnk["range"]
        if r["start"]["line"] == line and r["start"]["character"] <= col <= r["end"]["character"]:
            return {
                "uri": lnk["target"],
                "range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 0}},
            }
    word, _, _ = _word_at(text, line, col)
    if not word:
        return None

    indexer = getattr(server, "indexer", None)
    if indexer is None:
        return None

    if kind == "typeDefinition" and hasattr(indexer, "resolve_var_type"):
        tname = indexer.resolve_var_type(uri, line, col, word)
        if tname and hasattr(indexer, "lookup_symbol"):
            sym = indexer.lookup_symbol(tname, uri=uri, line=line, col=col)
            if sym:
                return _make_location(
                    _sym_attr(sym, "uri", uri),
                    _sym_attr(sym, "line", 0),
                    _sym_attr(sym, "col", 0),
                    len(tname),
                )

    if hasattr(indexer, "lookup_symbol"):
        sym = indexer.lookup_symbol(word, uri=uri, line=line, col=col)
        if sym:
            return _make_location(
                _sym_attr(sym, "uri", uri),
                _sym_attr(sym, "line", 0),
                _sym_attr(sym, "col", 0),
                len(word),
            )
    return None


# ---------------------------------------------------------------------------
# 5. References & DocumentHighlight
# ---------------------------------------------------------------------------


def _find_word_occurrences(text: str, word: str) -> list[tuple[int, int]]:
    pattern = re.compile(rf"\b{re.escape(word)}\b")
    results: list[tuple[int, int]] = []
    for ln_idx, ln in enumerate(text.splitlines()):
        for m in pattern.finditer(ln):
            results.append((ln_idx, m.start()))
    return results


def _handle_references(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    text = _get_doc(server, uri)
    word, _, _ = _word_at(text, pos["line"], pos["character"])
    if not word:
        return []

    locs: list[dict[str, Any]] = []
    docs = getattr(server, "docs", None) or {uri: text}
    for doc_uri, doc_text in docs.items():
        for ln, col in _find_word_occurrences(doc_text, word):
            locs.append(_make_location(doc_uri, ln, col, len(word)))
    return locs


def _handle_document_highlight(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    text = _get_doc(server, uri)
    word, _, _ = _word_at(text, pos["line"], pos["character"])
    if not word:
        return []
    return [
        {
            "range": {
                "start": {"line": ln, "character": col},
                "end": {"line": ln, "character": col + len(word)},
            },
            "kind": 1,
        }
        for ln, col in _find_word_occurrences(text, word)
    ]


# ---------------------------------------------------------------------------
# 6. PrepareRename & Rename
# ---------------------------------------------------------------------------


def _handle_prepare_rename(server: Any, params: dict[str, Any]) -> dict[str, Any] | None:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    text = _get_doc(server, uri)
    word, start_col, end_col = _word_at(text, pos["line"], pos["character"])
    if not word or word in _KEYWORD_SET:
        return None
    return {
        "range": {
            "start": {"line": pos["line"], "character": start_col},
            "end": {"line": pos["line"], "character": end_col},
        },
        "placeholder": word,
    }


def _handle_rename(server: Any, params: dict[str, Any]) -> dict[str, Any]:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    new_name = params["newName"]
    text = _get_doc(server, uri)
    word, _, _ = _word_at(text, pos["line"], pos["character"])
    if not word:
        return {"changes": {}}

    changes: dict[str, list[dict[str, Any]]] = {}
    docs = getattr(server, "docs", None) or {uri: text}
    for doc_uri, doc_text in docs.items():
        edits = [
            {
                "range": {
                    "start": {"line": ln, "character": col},
                    "end": {"line": ln, "character": col + len(word)},
                },
                "newText": new_name,
            }
            for ln, col in _find_word_occurrences(doc_text, word)
        ]
        if edits:
            changes[doc_uri] = edits
    return {"changes": changes}


# ---------------------------------------------------------------------------
# 7. DocumentSymbol & WorkspaceSymbol
# ---------------------------------------------------------------------------


def _handle_document_symbol(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    indexer = getattr(server, "indexer", None)
    if indexer is None or not hasattr(indexer, "get_document_symbols"):
        return []
    raw = indexer.get_document_symbols(uri) or []
    return [_to_document_symbol(s) for s in raw]


def _to_document_symbol(sym: Any) -> dict[str, Any]:
    line = _sym_attr(sym, "line", 0)
    col = _sym_attr(sym, "col", 0)
    name = _sym_attr(sym, "name", "")
    rng = {
        "start": {"line": line, "character": col},
        "end": {"line": _sym_attr(sym, "end_line", line), "character": _sym_attr(sym, "end_col", col + len(name))},
    }
    sel_rng = {
        "start": {"line": line, "character": col},
        "end": {"line": line, "character": col + len(name)},
    }
    node: dict[str, Any] = {
        "name": name,
        "detail": _sym_attr(sym, "signature", ""),
        "kind": _lsp_symbol_kind(_sym_attr(sym, "kind", "variable")),
        "range": rng,
        "selectionRange": sel_rng,
    }
    children = _sym_attr(sym, "children", None)
    if children:
        node["children"] = [_to_document_symbol(c) for c in children]
    return node


def _handle_workspace_symbol(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    query = (params.get("query") or "").lower()
    indexer = getattr(server, "indexer", None)
    if indexer is None or not hasattr(indexer, "get_all_symbols"):
        return []
    out: list[dict[str, Any]] = []
    for sym in indexer.get_all_symbols() or []:
        name = _sym_attr(sym, "name", "")
        if query and query not in name.lower():
            continue
        out.append(
            {
                "name": name,
                "kind": _lsp_symbol_kind(_sym_attr(sym, "kind", "variable")),
                "location": _make_location(
                    _sym_attr(sym, "uri", ""),
                    _sym_attr(sym, "line", 0),
                    _sym_attr(sym, "col", 0),
                    len(name),
                ),
            }
        )
    return out


# ---------------------------------------------------------------------------
# 8. SemanticTokens/full
# ---------------------------------------------------------------------------


def _mask_comments_and_strings(text: str) -> str:
    """Replace comments and string/char literals with spaces, preserving newlines."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        c2 = text[i : i + 2]
        if c2 == "//":
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
        elif c2 == "/*":
            out[i] = " "
            if i + 1 < n:
                out[i + 1] = " "
            i += 2
            while i < n:
                if text[i : i + 2] == "*/":
                    out[i] = " "
                    if i + 1 < n:
                        out[i + 1] = " "
                    i += 2
                    break
                if text[i] != "\n":
                    out[i] = " "
                i += 1
        elif ch in ('"', "'"):
            q = ch
            out[i] = " "
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    out[i] = " "
                    if text[i + 1] != "\n":
                        out[i + 1] = " "
                    i += 2
                    continue
                c = text[i]
                if c != "\n":
                    out[i] = " "
                i += 1
                if c == q:
                    break
        else:
            i += 1
    return "".join(out)


def _handle_semantic_tokens(server: Any, params: dict[str, Any]) -> dict[str, list[int]]:
    uri = params["textDocument"]["uri"]
    text = _get_doc(server, uri)
    indexer = getattr(server, "indexer", None)

    sym_kinds: dict[str, str] = {}
    if indexer is not None and hasattr(indexer, "get_all_symbols"):
        for sym in indexer.get_all_symbols() or []:
            name = _sym_attr(sym, "name", "")
            kind = _sym_attr(sym, "kind", "")
            if name and kind in _TOKEN_TYPE_INDEX:
                sym_kinds[name] = kind

    masked = _mask_comments_and_strings(text) if "_mask_comments_and_strings" in globals() else text
    data: list[int] = []
    prev_line = 0
    prev_col = 0
    for ln_idx, ln in enumerate(masked.splitlines()):
        for m in _IDENT_RE.finditer(ln):
            tok = m.group(0)
            if tok in sym_kinds:
                t_type = _TOKEN_TYPE_INDEX[sym_kinds[tok]]
            else:
                continue
            col = m.start()
            delta_line = ln_idx - prev_line
            delta_col = col - prev_col if delta_line == 0 else col
            data.extend([delta_line, delta_col, len(tok), t_type, 0])
            prev_line = ln_idx
            prev_col = col
    return {"data": data}


# ---------------------------------------------------------------------------
# 9. InlayHint
# ---------------------------------------------------------------------------


def _handle_inlay_hint(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    text = _get_doc(server, uri)
    indexer = getattr(server, "indexer", None)
    if indexer is None:
        return []

    hints: list[dict[str, Any]] = []
    masked_lines = _mask_comments_and_strings(text).splitlines()
    decl_prefix_re = re.compile(
        r"(?:^|[;{}])\s*(?:(?:friend|extern|static|inline|constexpr|consteval)\s+)*[A-Za-z_][\w:<>]*\s+\*?\s*$"
    )
    # Parameter name hints at call sites: func(arg1, arg2)
    call_re = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)\)")
    for ln_idx, ln in enumerate(masked_lines):
        for m in call_re.finditer(ln):
            fname = m.group(1)
            if fname in _KEYWORD_SET:
                continue
            # Skip function declarations and definitions
            if decl_prefix_re.search(ln[: m.start()]):
                continue
            sym = indexer.lookup_symbol(fname, uri=uri, line=ln_idx, col=m.start()) if hasattr(indexer, "lookup_symbol") else None
            if sym is None:
                continue
            raw_params = _sym_attr(sym, "params", []) or []
            if not raw_params:
                continue
            args_str = m.group(2)
            arg_start = m.start(2)
            # Split at top-level commas only
            parts: list[tuple[int, str]] = []
            cur_start = 0
            depth = 0
            for idx_c, ch in enumerate(args_str):
                if ch in "(<[":
                    depth += 1
                elif ch in ")>]" and depth > 0:
                    depth -= 1
                elif ch == "," and depth == 0:
                    parts.append((cur_start, args_str[cur_start:idx_c]))
                    cur_start = idx_c + 1
            parts.append((cur_start, args_str[cur_start:]))
            for idx, (rel_off, arg) in enumerate(parts):
                if idx >= len(raw_params):
                    break
                stripped = arg.lstrip()
                if not stripped:
                    continue
                p_name = _sym_attr(raw_params[idx], "name", "")
                if p_name and not p_name.startswith("__"):
                    col = arg_start + rel_off + (len(arg) - len(stripped))
                    hints.append(
                        {
                            "position": {"line": ln_idx, "character": col},
                            "label": f"{p_name}: ",
                            "kind": 2,
                        }
                    )
    return hints


# ---------------------------------------------------------------------------
# 10. FoldingRange
# ---------------------------------------------------------------------------


def _handle_folding_range(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    text = _get_doc(server, uri)
    lines = text.splitlines()
    ranges: list[dict[str, Any]] = []

    brace_stack: list[int] = []
    if_stack: list[int] = []
    block_comment_start: int | None = None
    inc_start: int | None = None

    for idx, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("#include"):
            if inc_start is None:
                inc_start = idx
        else:
            if inc_start is not None and idx - 1 > inc_start:
                ranges.append({"startLine": inc_start, "endLine": idx - 1, "kind": "imports"})
            inc_start = None

        if "/*" in s and "*/" not in s and block_comment_start is None:
            block_comment_start = idx
        elif "*/" in s and block_comment_start is not None:
            if idx > block_comment_start:
                ranges.append({"startLine": block_comment_start, "endLine": idx, "kind": "comment"})
            block_comment_start = None

        if s.startswith("#if"):
            if_stack.append(idx)
        elif s.startswith("#endif") and if_stack:
            start = if_stack.pop()
            if idx > start:
                ranges.append({"startLine": start, "endLine": idx, "kind": "region"})

        for ch in ln:
            if ch == "{":
                brace_stack.append(idx)
            elif ch == "}" and brace_stack:
                start = brace_stack.pop()
                if idx > start:
                    ranges.append({"startLine": start, "endLine": idx, "kind": "region"})

    return ranges


# ---------------------------------------------------------------------------
# 11. CodeAction
# ---------------------------------------------------------------------------


def _handle_code_action(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    diags = params.get("context", {}).get("diagnostics", [])
    actions: list[dict[str, Any]] = []
    for d in diags:
        msg = (d.get("message") or "").lower()
        rng = d.get("range", {})
        end = rng.get("end", {"line": 0, "character": 0})
        if "expected ';'" in msg or "missing ';'" in msg:
            actions.append(
                {
                    "title": "Insert missing ';'",
                    "kind": "quickfix",
                    "diagnostics": [d],
                    "edit": {
                        "changes": {
                            uri: [{"range": {"start": end, "end": end}, "newText": ";"}]
                        }
                    },
                }
            )
    return actions


# ---------------------------------------------------------------------------
# 12. CallHierarchy
# ---------------------------------------------------------------------------


def _handle_prepare_call_hierarchy(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    text = _get_doc(server, uri)
    word, _, _ = _word_at(text, pos["line"], pos["character"])
    if not word:
        return []
    indexer = getattr(server, "indexer", None)
    if indexer is None or not hasattr(indexer, "lookup_symbol"):
        return []
    sym = indexer.lookup_symbol(word, uri=uri, line=pos["line"], col=pos["character"])
    if sym is None or _sym_attr(sym, "kind", "") not in ("function", "method"):
        return []
    s_uri = _sym_attr(sym, "uri", uri)
    s_line = _sym_attr(sym, "line", 0)
    s_col = _sym_attr(sym, "col", 0)
    rng = {
        "start": {"line": s_line, "character": s_col},
        "end": {"line": s_line, "character": s_col + len(word)},
    }
    return [
        {
            "name": word,
            "kind": _lsp_symbol_kind("function"),
            "uri": s_uri,
            "range": rng,
            "selectionRange": rng,
        }
    ]


def _handle_call_hierarchy_calls(server: Any, params: dict[str, Any], direction: str) -> list[dict[str, Any]]:
    item = params.get("item", {})
    name = item.get("name", "")
    indexer = getattr(server, "indexer", None)
    if not name or indexer is None:
        return []
    method = "get_incoming_calls" if direction == "incoming" else "get_outgoing_calls"
    if not hasattr(indexer, method):
        return []
    return getattr(indexer, method)(name) or []


# ---------------------------------------------------------------------------
# 13. TypeHierarchy (@embed)
# ---------------------------------------------------------------------------


def _handle_prepare_type_hierarchy(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    pos = params["position"]
    text = _get_doc(server, uri)
    word, _, _ = _word_at(text, pos["line"], pos["character"])
    if not word:
        return []
    indexer = getattr(server, "indexer", None)
    if indexer is None or not hasattr(indexer, "lookup_symbol"):
        return []
    sym = indexer.lookup_symbol(word, uri=uri, line=pos["line"], col=pos["character"])
    if sym is None or _sym_attr(sym, "kind", "") not in ("struct", "class", "enum"):
        return []
    s_uri = _sym_attr(sym, "uri", uri)
    s_line = _sym_attr(sym, "line", 0)
    s_col = _sym_attr(sym, "col", 0)
    rng = {
        "start": {"line": s_line, "character": s_col},
        "end": {"line": s_line, "character": s_col + len(word)},
    }
    return [
        {
            "name": word,
            "kind": _lsp_symbol_kind(_sym_attr(sym, "kind", "struct")),
            "uri": s_uri,
            "range": rng,
            "selectionRange": rng,
        }
    ]


def _handle_type_hierarchy_rel(server: Any, params: dict[str, Any], direction: str) -> list[dict[str, Any]]:
    item = params.get("item", {})
    name = item.get("name", "")
    indexer = getattr(server, "indexer", None)
    if not name or indexer is None:
        return []
    method = "get_supertypes" if direction == "super" else "get_subtypes"
    if not hasattr(indexer, method):
        return []
    return getattr(indexer, method)(name) or []


# ---------------------------------------------------------------------------
# 14. Formatting
# ---------------------------------------------------------------------------


def _handle_formatting(server: Any, params: dict[str, Any], is_range: bool) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    text = _get_doc(server, uri)
    if not hasattr(clang_bridge, "run_clang_format"):
        return []
    rng = params.get("range") if is_range else None
    try:
        formatted = clang_bridge.run_clang_format(
            file_path=_uri_to_path(uri),
            content=text,
            line_range=(rng["start"]["line"] + 1, rng["end"]["line"] + 1) if rng else None,
        )
    except Exception:
        return []
    if not formatted or formatted == text:
        return []
    lines = text.splitlines()
    return [
        {
            "range": {
                "start": {"line": 0, "character": 0},
                "end": {"line": len(lines), "character": 0},
            },
            "newText": formatted,
        }
    ]


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


def handle_request(server: Any, method: str, params: dict[str, Any]) -> Any:
    """Dispatch an LSP 3.17 request to the appropriate C+ feature handler."""
    if method == "textDocument/completion":
        return _handle_completion(server, params)
    if method == "textDocument/hover":
        return _handle_hover(server, params)
    if method == "textDocument/signatureHelp":
        return _handle_signature_help(server, params)
    if method == "textDocument/definition":
        return _handle_definition(server, params, "definition")
    if method == "textDocument/declaration":
        return _handle_definition(server, params, "declaration")
    if method == "textDocument/typeDefinition":
        return _handle_definition(server, params, "typeDefinition")
    if method == "textDocument/references":
        return _handle_references(server, params)
    if method == "textDocument/documentHighlight":
        return _handle_document_highlight(server, params)
    if method == "textDocument/prepareRename":
        return _handle_prepare_rename(server, params)
    if method == "textDocument/rename":
        return _handle_rename(server, params)
    if method == "textDocument/documentSymbol":
        return _handle_document_symbol(server, params)
    if method == "workspace/symbol":
        return _handle_workspace_symbol(server, params)
    if method == "textDocument/semanticTokens/full":
        return _handle_semantic_tokens(server, params)
    if method == "textDocument/inlayHint":
        return _handle_inlay_hint(server, params)
    if method == "textDocument/foldingRange":
        return _handle_folding_range(server, params)
    if method == "textDocument/codeAction":
        return _handle_code_action(server, params)
    if method == "textDocument/prepareCallHierarchy":
        return _handle_prepare_call_hierarchy(server, params)
    if method == "callHierarchy/incomingCalls":
        return _handle_call_hierarchy_calls(server, params, "incoming")
    if method == "callHierarchy/outgoingCalls":
        return _handle_call_hierarchy_calls(server, params, "outgoing")
    if method == "textDocument/prepareTypeHierarchy":
        return _handle_prepare_type_hierarchy(server, params)
    if method == "typeHierarchy/supertypes":
        return _handle_type_hierarchy_rel(server, params, "super")
    if method == "typeHierarchy/subtypes":
        return _handle_type_hierarchy_rel(server, params, "sub")
    if method == "textDocument/formatting":
        return _handle_formatting(server, params, False)
    if method == "textDocument/rangeFormatting":
        return _handle_formatting(server, params, True)
    if method == "textDocument/documentLink":
        return _handle_document_link(server, params)
    return None


def _resolve_include_path(inc_name: str, cur_file: str, server: Any) -> tuple[Path | None, str]:
    inc_path = Path(inc_name)
    if inc_path.is_absolute():
        return (inc_path.resolve(), "Absolute") if inc_path.is_file() else (None, "Absolute")

    cur_dir = Path(cur_file).parent if cur_file else Path(".")
    if inc_name.startswith("./") or inc_name.startswith("../"):
        cand = (cur_dir / inc_name).resolve()
        return (cand, "Relative") if cand.is_file() else (None, "Relative")

    # Project scope first (irrespective of "" or <>)
    project_dirs: list[Path] = [cur_dir]
    for ws in getattr(server, "workspace_roots", []) or []:
        p = Path(ws)
        if p.is_dir() and p not in project_dirs:
            project_dirs.append(p)
    for inc in getattr(server, "include_paths", []) or []:
        p = Path(inc)
        if p.is_dir() and p not in project_dirs:
            project_dirs.append(p)
    for root in project_dirs:
        cand = root / inc_name
        if cand.is_file():
            return (cand.resolve(), "Project")

    # Fall back to system libraries and compiler include directories
    for d in clang_bridge.get_system_include_dirs(getattr(server, "compiler_path", "")):
        p = Path(d)
        if p.is_dir():
            cand = p / inc_name
            if cand.is_file():
                return (cand.resolve(), "System / Compiler")

    return (None, "Unresolved")


def _handle_document_link(server: Any, params: dict[str, Any]) -> list[dict[str, Any]]:
    uri = params["textDocument"]["uri"]
    text = _get_doc(server, uri)
    cur_file = _uri_to_path(uri)

    links: list[dict[str, Any]] = []
    inc_re = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]')
    for ln_idx, ln in enumerate(text.splitlines()):
        m = inc_re.match(ln)
        if not m:
            continue
        inc_name = m.group(2).strip()
        cand, scope = _resolve_include_path(inc_name, cur_file, server)
        if cand is not None:
            links.append(
                {
                    "range": {
                        "start": {"line": ln_idx, "character": m.start(2)},
                        "end": {"line": ln_idx, "character": m.end(2)},
                    },
                    "target": cand.as_uri(),
                    "tooltip": f"{scope}: {cand}",
                }
            )
    return links
