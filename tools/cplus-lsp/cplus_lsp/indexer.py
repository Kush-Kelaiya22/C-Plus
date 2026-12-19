"""C+-aware workspace symbol and reference indexer for .c+, .h+, .c, and .h files."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


SKIP_DIRS = {"build", ".git", "node_modules", ".cache"}
INDEX_EXTS = {".c+", ".cp", ".h+", ".hp", ".c", ".h"}

_KEYWORDS = {
    "auto", "break", "case", "char", "concept", "const", "consteval",
    "constexpr", "constinit", "continue", "default", "do", "double", "else",
    "enum", "extern", "false", "float", "for", "friend", "goto", "if",
    "inline", "int", "long", "namespace", "nullptr", "private", "protected",
    "public", "register", "requires", "restrict", "return", "short", "signed",
    "sizeof", "static", "static_assert", "struct", "switch", "template",
    "true", "typedef", "typename", "union", "unsigned", "using", "void",
    "volatile", "while", "bool",
}


@dataclass
class LocationSpan:
    path: str
    line: int
    col: int
    end_line: int
    end_col: int


@dataclass
class FieldInfo:
    name: str
    type_str: str
    access: str
    origin_struct: str
    via_embed: bool
    doc: str
    loc: LocationSpan


@dataclass
class StructInfo:
    name: str
    template_params: list[str]
    embeds: list[str]
    fields: list[FieldInfo]
    friends: list[str]
    doc: str
    loc: LocationSpan
    is_definition: bool


@dataclass
class EnumInfo:
    name: str
    underlying: str
    enumerators: list[tuple[str, str, LocationSpan]]
    doc: str
    loc: LocationSpan


@dataclass
class FuncInfo:
    name: str
    return_type: str
    params: list[tuple[str, str, str]]
    template_params: list[str]
    qualifiers: list[str]
    namespace: str
    doc: str
    loc: LocationSpan
    is_definition: bool
    body_range: tuple[int, int] | None


@dataclass
class VarInfo:
    name: str
    type_str: str
    namespace: str
    is_const: bool
    doc: str
    loc: LocationSpan
    scope_func: str | None


@dataclass
class MacroInfo:
    name: str
    params: list[str] | None
    value: str
    doc: str
    loc: LocationSpan


@dataclass
class SymbolRef:
    name: str
    loc: LocationSpan
    kind: str


@dataclass
class ConceptInfo:
    name: str
    template_params: list[str]
    expr: str
    doc: str
    loc: LocationSpan


@dataclass
class FileIndex:
    path: str
    structs: list[StructInfo] = field(default_factory=list)
    enums: list[EnumInfo] = field(default_factory=list)
    funcs: list[FuncInfo] = field(default_factory=list)
    vars: list[VarInfo] = field(default_factory=list)
    macros: list[MacroInfo] = field(default_factory=list)
    concepts: list[ConceptInfo] = field(default_factory=list)
    refs: list[SymbolRef] = field(default_factory=list)
    calls: dict[str, list[str]] = field(default_factory=dict)
    includes: list[str] = field(default_factory=list)
    using_namespaces: list[str] = field(default_factory=list)
    using_decls: dict[str, str] = field(default_factory=dict)


def _strip_template_args(name: str) -> str:
    idx = name.find("<")
    return name[:idx].strip() if idx != -1 else name.strip()


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts: list[str] = []
    depth_angle = 0
    depth_paren = 0
    depth_bracket = 0
    start = 0
    in_str = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_str:
                in_str = ""
        else:
            if ch in ('"', "'"):
                in_str = ch
            elif ch == "<":
                depth_angle += 1
            elif ch == ">":
                if depth_angle > 0:
                    depth_angle -= 1
            elif ch == "(":
                depth_paren += 1
            elif ch == ")":
                if depth_paren > 0:
                    depth_paren -= 1
            elif ch == "[":
                depth_bracket += 1
            elif ch == "]":
                if depth_bracket > 0:
                    depth_bracket -= 1
            elif ch == sep and depth_angle == 0 and depth_paren == 0 and depth_bracket == 0:
                parts.append(text[start:i].strip())
                start = i + 1
        i += 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_doxygen(raw_lines: list[str]) -> str:
    if not raw_lines:
        return ""
    cleaned: list[str] = []
    for line in raw_lines:
        s = line.strip()
        if s.startswith("/**"):
            s = s[3:].strip()
        if s.endswith("*/"):
            s = s[:-2].strip()
        if s.startswith("///"):
            s = s[3:].strip()
        elif s.startswith("*"):
            s = s[1:].strip()
        if s:
            cleaned.append(s)

    brief: list[str] = []
    params: list[str] = []
    tparams: list[str] = []
    returns: list[str] = []
    notes: list[str] = []
    others: list[str] = []
    for line in cleaned:
        m = re.match(r"^[@\\](brief|param|tparam|return|returns|note|warning|deprecated|see)\b\s*(.*)$", line)
        if not m:
            others.append(line)
            continue
        tag, body = m.group(1), m.group(2).strip()
        if tag == "brief":
            brief.append(body)
        elif tag == "param":
            params.append(f"- `{body}`" if body else "")
        elif tag == "tparam":
            tparams.append(f"- `{body}`" if body else "")
        elif tag in ("return", "returns"):
            returns.append(body)
        elif tag == "note":
            notes.append(f"Note: {body}")
        elif tag == "warning":
            notes.append(f"Warning: {body}")
        elif tag == "deprecated":
            notes.append(f"Deprecated: {body}")
        elif tag == "see":
            notes.append(f"See: {body}")

    sections: list[str] = []
    if brief:
        sections.append(" ".join(brief))
    if others and not brief:
        sections.append(" ".join(others))
    elif others:
        sections.append(" ".join(others))
    if tparams:
        sections.append("Template Parameters:\n" + "\n".join(tparams))
    if params:
        sections.append("Parameters:\n" + "\n".join(params))
    if returns:
        sections.append("Returns: " + " ".join(returns))
    if notes:
        sections.extend(notes)
    return "\n\n".join(s for s in sections if s)


def _strip_comments_and_strings(text: str) -> str:
    """Replace comments and string/char literals with spaces, preserving newlines."""
    out = list(text)
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out[i] = " "
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            out[i] = " "
            out[i + 1] = " "
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out[i] = " "
                    out[i + 1] = " "
                    i += 2
                    break
                if text[i] != "\n":
                    out[i] = " "
                i += 1
        elif ch in ('"', "'"):
            quote = ch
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
                if c == quote:
                    break
        else:
            i += 1
    return "".join(out)


def _parse_params(param_str: str) -> list[tuple[str, str, str]]:
    param_str = param_str.strip()
    if not param_str or param_str == "void":
        return []
    result: list[tuple[str, str, str]] = []
    for raw in _split_top_level(param_str, ","):
        if not raw or raw == "...":
            if raw == "...":
                result.append(("...", "", ""))
            continue
        default_val = ""
        if "=" in raw:
            eq_idx = raw.find("=")
            default_val = raw[eq_idx + 1:].strip()
            raw = raw[:eq_idx].strip()
        m = re.match(r"^(.*\b|\s*[*&\s]+)\s*([A-Za-z_]\w*)(?:\s*\[[^\]]*\])?$", raw)
        if m:
            type_str = m.group(1).strip()
            name = m.group(2).strip()
            if type_str:
                result.append((type_str, name, default_val))
            else:
                result.append((raw, "", default_val))
        else:
            result.append((raw, "", default_val))
    return result


class WorkspaceIndexer:
    """Fast, C+-aware workspace symbol and reference indexer."""

    def __init__(self) -> None:
        self.files: dict[str, FileIndex] = {}
        self.structs: dict[str, list[StructInfo]] = {}
        self.enums: dict[str, list[EnumInfo]] = {}
        self.funcs: dict[str, list[FuncInfo]] = {}
        self.vars: dict[str, list[VarInfo]] = {}
        self.macros: dict[str, list[MacroInfo]] = {}
        self.concepts: dict[str, list[ConceptInfo]] = {}

    def index_workspace(self, roots: list[str]) -> None:
        for root in roots:
            root_path = Path(root)
            if not root_path.exists():
                continue
            if root_path.is_file():
                if root_path.suffix in INDEX_EXTS:
                    self._index_file_from_disk(str(root_path.resolve()))
                continue
            for dirpath, dirnames, filenames in os.walk(root_path):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
                for fname in filenames:
                    if Path(fname).suffix in INDEX_EXTS:
                        full = str((Path(dirpath) / fname).resolve())
                        self._index_file_from_disk(full)

    def _index_file_from_disk(self, path: str) -> None:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        self.update_document(path, text)

    def update_document(self, path: str, text: str) -> None:
        norm_path = str(Path(path).resolve())
        self._remove_file_symbols(norm_path)
        fidx = self._parse_file(norm_path, text)
        self._scan_multiline_header_decls(norm_path, text, fidx)
        self.files[norm_path] = fidx
        self._register_file_symbols(fidx)

        base_dir = Path(norm_path).parent
        for inc in fidx.includes:
            cand = (base_dir / inc).resolve()
            cand_str = str(cand)
            if cand_str not in self.files and cand.is_file():
                self._index_file_from_disk(cand_str)

    def _remove_file_symbols(self, path: str) -> None:
        old = self.files.pop(path, None)
        if not old:
            return
        for table in (self.structs, self.enums, self.funcs, self.vars, self.macros, self.concepts):
            empty_keys: list[str] = []
            for k, items in table.items():
                items[:] = [it for it in items if it.loc.path != path]
                if not items:
                    empty_keys.append(k)
            for k in empty_keys:
                del table[k]

    def _register_file_symbols(self, fidx: FileIndex) -> None:
        for s in fidx.structs:
            self.structs.setdefault(s.name, []).append(s)
        for e in fidx.enums:
            self.enums.setdefault(e.name, []).append(e)
        for fn in fidx.funcs:
            self.funcs.setdefault(fn.name, []).append(fn)
        for v in fidx.vars:
            self.vars.setdefault(v.name, []).append(v)
        for m in fidx.macros:
            self.macros.setdefault(m.name, []).append(m)
        for c in fidx.concepts:
            self.concepts.setdefault(c.name, []).append(c)

    def _parse_file(self, path: str, text: str) -> FileIndex:
        fidx = FileIndex(path=path)
        lines = text.splitlines()
        clean_text = _strip_comments_and_strings(text)
        clean_lines = clean_text.splitlines()
        if len(clean_lines) < len(lines):
            clean_lines.extend([""] * (len(lines) - len(clean_lines)))

        # Collect all identifier occurrences for references/highlights/rename
        for lno, cline in enumerate(clean_lines):
            for m in re.finditer(r"\b([A-Za-z_]\w*)\b", cline):
                ident = m.group(1)
                if ident in _KEYWORDS:
                    continue
                fidx.refs.append(SymbolRef(
                    name=ident,
                    loc=LocationSpan(path, lno, m.start(1), lno, m.end(1)),
                    kind="ref",
                ))

        # Precompute preceding Doxygen comments per line
        doc_before: dict[int, str] = {}
        i = 0
        n_lines = len(lines)
        while i < n_lines:
            stripped = lines[i].strip()
            if stripped.startswith("///"):
                buf = [lines[i]]
                j = i + 1
                while j < n_lines and lines[j].strip().startswith("///"):
                    buf.append(lines[j])
                    j += 1
                doc_before[j] = _parse_doxygen(buf)
                i = j
                continue
            if stripped.startswith("/**"):
                buf = [lines[i]]
                j = i
                if "*/" not in stripped[3:]:
                    j += 1
                    while j < n_lines:
                        buf.append(lines[j])
                        if "*/" in lines[j]:
                            break
                        j += 1
                doc_before[j + 1] = _parse_doxygen(buf)
                i = j + 1
                continue
            i += 1

        # Preprocessor directives: #include and #define
        for lno, line in enumerate(lines):
            inc_m = re.match(r'^\s*#\s*include\s*"([^"]+)"', line)
            if inc_m:
                fidx.includes.append(inc_m.group(1))
                continue
            def_m = re.match(r"^\s*#\s*define\s+([A-Za-z_]\w*)(?:\(([^)]*)\))?(?:\s+(.*))?$", line)
            if def_m:
                m_name = def_m.group(1)
                m_params_raw = def_m.group(2)
                m_params = [p.strip() for p in m_params_raw.split(",") if p.strip()] if m_params_raw is not None else None
                m_val = (def_m.group(3) or "").strip()
                col = line.find(m_name)
                fidx.macros.append(MacroInfo(
                    name=m_name,
                    params=m_params,
                    value=m_val,
                    doc=doc_before.get(lno, ""),
                    loc=LocationSpan(path, lno, col, lno, col + len(m_name)),
                ))

        # Brace-depth and namespace/struct/function tracking
        ns_stack: list[tuple[str, int]] = []  # (name, brace_depth_at_open)
        brace_depth = 0
        pending_template: list[str] = []
        pending_template_line = -1

        lno = 0
        while lno < n_lines:
            cline = clean_lines[lno]
            stripped = cline.strip()
            if not stripped:
                lno += 1
                continue

            # Update namespace stack when closing braces
            close_count = cline.count("}")
            open_count = cline.count("{")

            # Check using namespace / using X::Y
            u_ns = re.match(r"^\s*using\s+namespace\s+([A-Za-z_]\w*(?:::[A-Za-z_]\w*)*)\s*;", stripped)
            if u_ns:
                fidx.using_namespaces.append(u_ns.group(1))
                lno += 1
                continue
            u_decl = re.match(r"^\s*using\s+([A-Za-z_]\w*(?:::[A-Za-z_]\w*)+)\s*;", stripped)
            if u_decl:
                fq = u_decl.group(1)
                fidx.using_decls[fq.split("::")[-1]] = fq
                lno += 1
                continue

            # Template prefix
            tmpl_m = re.match(r"^\s*template\s*<([^>]*)>\s*(.*)$", stripped)
            if tmpl_m:
                pending_template = _split_top_level(tmpl_m.group(1), ",")
                pending_template_line = lno
                rest = tmpl_m.group(2).strip()
                if not rest:
                    lno += 1
                    continue
                stripped = rest

            # Concept
            conc_m = re.match(r"^(?:template\s*<[^>]*>\s*)?concept\s+([A-Za-z_]\w*)\s*=\s*(.+?)\s*;", stripped)
            if conc_m:
                cname = conc_m.group(1)
                col = cline.find(cname)
                doc = doc_before.get(pending_template_line if pending_template_line >= 0 else lno, doc_before.get(lno, ""))
                fidx.concepts.append(ConceptInfo(
                    name=cname,
                    template_params=pending_template,
                    expr=conc_m.group(2),
                    doc=doc,
                    loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(cname)),
                ))
                pending_template = []
                pending_template_line = -1
                lno += 1
                continue

            # Namespace
            ns_m = re.match(r"^\s*namespace\s+([A-Za-z_]\w*)\s*(\{)?", stripped)
            if ns_m:
                ns_name = ns_m.group(1)
                if ns_m.group(2) or (lno + 1 < n_lines and clean_lines[lno + 1].strip().startswith("{")):
                    ns_stack.append((ns_name, brace_depth))
                brace_depth += open_count - close_count
                lno += 1
                continue

            # Enum struct
            enum_m = re.match(r"^\s*enum\s+struct\s+([A-Za-z_]\w*)(?:\s*:\s*([A-Za-z_][\w\s\*]*?))?\s*(\{)?\s*$", stripped)
            if enum_m:
                ename = enum_m.group(1)
                underlying = (enum_m.group(2) or "int").strip()
                has_brace = bool(enum_m.group(3))
                end_lno = lno
                if has_brace or (lno + 1 < n_lines and clean_lines[lno + 1].strip().startswith("{")):
                    body_start = lno if has_brace else lno + 1
                    end_lno, enumerators = self._parse_enum_body(path, clean_lines, body_start)
                else:
                    enumerators = []
                col = cline.find(ename)
                fidx.enums.append(EnumInfo(
                    name=ename,
                    underlying=underlying,
                    enumerators=enumerators,
                    doc=doc_before.get(lno, ""),
                    loc=LocationSpan(path, lno, max(0, col), end_lno, len(lines[end_lno])),
                ))
                pending_template = []
                pending_template_line = -1
                lno = end_lno + 1
                continue

            # Single-line struct definition: struct Name { ... };
            struct_inline_m = re.match(r"^\s*struct\s+([A-Za-z_]\w*)\s*\{([^}]*)\}\s*;\s*$", stripped)
            if struct_inline_m:
                sname = struct_inline_m.group(1)
                doc_line = pending_template_line if pending_template_line >= 0 else lno
                doc = doc_before.get(doc_line, doc_before.get(lno, ""))
                col = cline.find(sname)
                fidx.structs.append(StructInfo(
                    name=sname,
                    template_params=pending_template,
                    embeds=[],
                    fields=[],
                    friends=[],
                    doc=doc,
                    loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(sname)),
                    is_definition=True,
                ))
                pending_template = []
                pending_template_line = -1
                lno += 1
                continue

            # Struct definition or forward declaration
            struct_m = re.match(r"^\s*struct\s+([A-Za-z_]\w*)\s*(\{)?\s*(;)?\s*$", stripped)
            if struct_m:
                sname = struct_m.group(1)
                has_brace = bool(struct_m.group(2))
                is_fwd = bool(struct_m.group(3))
                next_is_brace = (not has_brace and not is_fwd and lno + 1 < n_lines and clean_lines[lno + 1].strip().startswith("{"))
                doc_line = pending_template_line if pending_template_line >= 0 else lno
                doc = doc_before.get(doc_line, doc_before.get(lno, ""))
                col = cline.find(sname)
                if has_brace or next_is_brace:
                    body_start = lno if has_brace else lno + 1
                    end_lno, embeds, fields, friends = self._parse_struct_body(
                        path, sname, clean_lines, doc_before, body_start
                    )
                    fidx.structs.append(StructInfo(
                        name=sname,
                        template_params=pending_template,
                        embeds=embeds,
                        fields=fields,
                        friends=friends,
                        doc=doc,
                        loc=LocationSpan(path, lno, max(0, col), end_lno, len(lines[end_lno])),
                        is_definition=True,
                    ))
                    pending_template = []
                    pending_template_line = -1
                    lno = end_lno + 1
                    continue
                elif is_fwd:
                    fidx.structs.append(StructInfo(
                        name=sname,
                        template_params=pending_template,
                        embeds=[],
                        fields=[],
                        friends=[],
                        doc=doc,
                        loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(sname)),
                        is_definition=False,
                    ))
                    pending_template = []
                    pending_template_line = -1
                    lno += 1
                    continue

            # Single-line function definition: ret name(params) { ... }
            func_inline_m = re.match(
                r"^(?:(constexpr|consteval|inline|static|extern)\s+)*"
                r"([A-Za-z_][\w:<>\s\*&]*?)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:requires\s+[^{;]+)?\s*\{.*\}\s*$",
                stripped,
            )
            if func_inline_m and func_inline_m.group(3) not in _KEYWORDS and not stripped.startswith(("return ", "if ", "while ", "for ", "switch ")):
                quals = [q for q in (func_inline_m.group(1),) if q]
                ret_type = func_inline_m.group(2).strip()
                fname = func_inline_m.group(3)
                params = _parse_params(func_inline_m.group(4))
                cur_ns = "::".join(n for n, _ in ns_stack)
                doc_line = pending_template_line if pending_template_line >= 0 else lno
                doc = doc_before.get(doc_line, doc_before.get(lno, ""))
                col = cline.find(fname)
                fidx.funcs.append(FuncInfo(
                    name=fname,
                    return_type=ret_type,
                    params=params,
                    template_params=pending_template,
                    qualifiers=quals,
                    namespace=cur_ns,
                    doc=doc,
                    loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(fname)),
                    body_range=LocationSpan(path, lno, max(0, col), lno, len(lines[lno])),
                    is_definition=True,
                ))
                pending_template = []
                pending_template_line = -1
                lno += 1
                continue

            # Function declaration or definition
            func_m = re.match(
                r"^(?:(constexpr|consteval|inline|static|extern)\s+)*"
                r"([A-Za-z_][\w:<>\s\*&]*?)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:requires\s+[^{;]+)?\s*(\{|;)?\s*$",
                stripped,
            )
            if func_m and func_m.group(3) not in _KEYWORDS and not stripped.startswith(("return ", "if ", "while ", "for ", "switch ")):
                quals = [q for q in (func_m.group(1),) if q]
                ret_type = func_m.group(2).strip()
                fname = func_m.group(3)
                params = _parse_params(func_m.group(4))
                has_brace = func_m.group(5) == "{"
                is_semi = func_m.group(5) == ";"
                next_is_brace = (not has_brace and not is_semi and lno + 1 < n_lines and clean_lines[lno + 1].strip().startswith("{"))
                cur_ns = "::".join(n for n, _ in ns_stack)
                doc_line = pending_template_line if pending_template_line >= 0 else lno
                doc = doc_before.get(doc_line, doc_before.get(lno, ""))
                col = cline.find(fname)

                if has_brace or next_is_brace:
                    body_start = lno if has_brace else lno + 1
                    end_lno = self._find_matching_brace(clean_lines, body_start)
                    self._parse_function_body(path, fname, clean_lines, body_start, end_lno, fidx)
                    fidx.funcs.append(FuncInfo(
                        name=fname,
                        return_type=ret_type,
                        params=params,
                        template_params=pending_template,
                        qualifiers=quals,
                        namespace=cur_ns,
                        doc=doc,
                        loc=LocationSpan(path, lno, max(0, col), end_lno, len(lines[end_lno])),
                        is_definition=True,
                        body_range=(body_start, end_lno),
                    ))
                    pending_template = []
                    pending_template_line = -1
                    lno = end_lno + 1
                    continue
                elif is_semi:
                    fidx.funcs.append(FuncInfo(
                        name=fname,
                        return_type=ret_type,
                        params=params,
                        template_params=pending_template,
                        qualifiers=quals,
                        namespace=cur_ns,
                        doc=doc,
                        loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(fname)),
                        is_definition=False,
                        body_range=None,
                    ))
                    pending_template = []
                    pending_template_line = -1
                    lno += 1
                    continue

            # Global / namespace-level variable
            if brace_depth == (ns_stack[-1][1] + 1 if ns_stack else 0):
                cur_ns = "::".join(n for n, _ in ns_stack)
                self._try_parse_var(path, cline, lno, cur_ns, None, doc_before.get(lno, ""), fidx)

            brace_depth += open_count - close_count
            while ns_stack and brace_depth <= ns_stack[-1][1]:
                ns_stack.pop()
            if pending_template and lno > pending_template_line:
                pending_template = []
                pending_template_line = -1
            lno += 1

        return fidx

    def _find_matching_brace(self, clean_lines: list[str], start_lno: int) -> int:
        depth = 0
        for i in range(start_lno, len(clean_lines)):
            depth += clean_lines[i].count("{") - clean_lines[i].count("}")
            if depth <= 0 and "{" in "".join(clean_lines[start_lno:i + 1]):
                return i
        return len(clean_lines) - 1

    def _parse_enum_body(
        self, path: str, clean_lines: list[str], start_lno: int
    ) -> tuple[int, list[tuple[str, str, LocationSpan]]]:
        end_lno = self._find_matching_brace(clean_lines, start_lno)
        enumerators: list[tuple[str, str, LocationSpan]] = []
        for lno in range(start_lno, end_lno + 1):
            line = clean_lines[lno]
            if lno == start_lno:
                line = line[line.find("{") + 1:]
            if lno == end_lno and "}" in line:
                line = line[:line.rfind("}")]
            for part in line.split(","):
                p = part.strip()
                if not p:
                    continue
                m = re.match(r"^([A-Za-z_]\w*)(?:\s*=\s*(.+))?$", p)
                if m:
                    ename = m.group(1)
                    eval_str = (m.group(2) or "").strip()
                    col = clean_lines[lno].find(ename)
                    enumerators.append((ename, eval_str, LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(ename))))
        return end_lno, enumerators

    def _parse_struct_body(
        self,
        path: str,
        struct_name: str,
        clean_lines: list[str],
        doc_before: dict[int, str],
        start_lno: int,
    ) -> tuple[int, list[str], list[FieldInfo], list[str]]:
        end_lno = self._find_matching_brace(clean_lines, start_lno)
        embeds: list[str] = []
        fields: list[FieldInfo] = []
        friends: list[str] = []
        access = "public"

        for lno in range(start_lno, end_lno + 1):
            s = clean_lines[lno].strip()
            if not s or s in ("{", "}", "};"):
                continue
            acc_m = re.match(r"^(public|protected|private)\s*:", s)
            if acc_m:
                access = acc_m.group(1)
                s = s[acc_m.end():].strip()
                if not s:
                    continue

            emb_m = re.match(r"^@embed\s+([A-Za-z_]\w*(?:<[^>]+>)?)\s*;?", s)
            if emb_m:
                bname = _strip_template_args(emb_m.group(1))
                embeds.append(bname)
                if not hasattr(self, "_embed_access"):
                    self._embed_access: dict[tuple[str, str], str] = {}
                self._embed_access[(name, bname)] = access
                continue

            fr_m = re.match(r"^friend\s+.*?\b([A-Za-z_]\w*)\s*\(", s)
            if fr_m:
                friends.append(fr_m.group(1))
                continue

            fld_m = re.match(r"^([A-Za-z_][\w:<>\s\*&]*?)\s+([A-Za-z_]\w*)(?:\s*\[[^\]]*\])?\s*(?:=\s*[^;]+)?\s*;", s)
            if fld_m and fld_m.group(1).strip() not in ("friend", "using", "typedef"):
                ftype = fld_m.group(1).strip()
                fname = fld_m.group(2)
                col = clean_lines[lno].find(fname)
                fields.append(FieldInfo(
                    name=fname,
                    type_str=ftype,
                    access=access,
                    origin_struct=struct_name,
                    via_embed=False,
                    doc=doc_before.get(lno, ""),
                    loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(fname)),
                ))

        return end_lno, embeds, fields, friends

    def _parse_function_body(
        self,
        path: str,
        func_name: str,
        clean_lines: list[str],
        start_lno: int,
        end_lno: int,
        fidx: FileIndex,
    ) -> None:
        calls: list[str] = []
        for lno in range(start_lno, end_lno + 1):
            cline = clean_lines[lno]
            for cm in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", cline):
                callee = cm.group(1)
                if callee not in _KEYWORDS and callee not in calls:
                    calls.append(callee)
            self._try_parse_var(path, cline, lno, "", func_name, "", fidx)
        fidx.calls[func_name] = calls

    def _try_parse_var(
        self,
        path: str,
        cline: str,
        lno: int,
        namespace: str,
        scope_func: str | None,
        doc: str,
        fidx: FileIndex,
    ) -> None:
        s = cline.strip()
        if not s or s.startswith(("return ", "if ", "for ", "while ", "switch ", "case ")):
            return

        # Structured bindings: auto [a, b] = ...;
        sb_m = re.match(r"^(const\s+)?auto\s*\*?\s*\[([^\]]+)\]\s*=", s)
        if sb_m:
            is_const = bool(sb_m.group(1))
            for vname in sb_m.group(2).split(","):
                vn = vname.strip()
                if vn:
                    col = cline.find(vn)
                    fidx.vars.append(VarInfo(
                        name=vn,
                        type_str="auto",
                        namespace=namespace,
                        is_const=is_const,
                        doc=doc,
                        loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(vn)),
                        scope_func=scope_func,
                    ))
            return

        # Standard variable declaration
        var_m = re.match(
            r"^(?:(const|constexpr|constinit|static|extern)\s+)*"
            r"((?:struct\s+)?[A-Za-z_][\w:<>\s\*&]*?)\s+([A-Za-z_]\w*)(?:\s*\[[^\]]*\])?\s*(?:=\s*[^;]+)?\s*;",
            s,
        )
        if var_m and var_m.group(3) not in _KEYWORDS:
            vtype = var_m.group(2).strip()
            vname = var_m.group(3)
            is_const = "const" in s.split(vname)[0]
            col = cline.find(vname)
            fidx.vars.append(VarInfo(
                name=vname,
                type_str=vtype,
                namespace=namespace,
                is_const=is_const,
                doc=doc,
                loc=LocationSpan(path, lno, max(0, col), lno, max(0, col) + len(vname)),
                scope_func=scope_func,
            ))

    def get_visible_members(self, struct_name: str, enclosing_func: str | None) -> list[FieldInfo]:
        base_name = _strip_template_args(struct_name)
        sinfo = self._get_struct_def(base_name)
        if not sinfo:
            return []

        is_friend = bool(enclosing_func and enclosing_func in sinfo.friends)
        result: list[FieldInfo] = []
        seen: set[str] = set()

        for f in sinfo.fields:
            if is_friend or f.access == "public":
                if f.name not in seen:
                    seen.add(f.name)
                    result.append(f)

        visited_bases: set[str] = {base_name}
        self._collect_embedded_fields(base_name, sinfo.embeds, is_friend, is_friend, visited_bases, seen, result)
        return result

    def _collect_embedded_fields(
        self,
        parent_name: str,
        embeds: Iterable[str],
        is_direct_friend: bool,
        allow_protected: bool,
        visited: set[str],
        seen: set[str],
        out: list[FieldInfo],
    ) -> None:
        embed_acc_map = getattr(self, "_embed_access", {})
        for bname in embeds:
            clean_b = _strip_template_args(bname)
            if clean_b in visited:
                continue
            visited.add(clean_b)
            binfo = self._get_struct_def(clean_b)
            if not binfo:
                continue
            emb_acc = embed_acc_map.get((parent_name, clean_b), "public")
            for f in binfo.fields:
                if f.access == "private":
                    continue
                if emb_acc == "public":
                    visible = (f.access == "public") or (allow_protected and f.access == "protected")
                elif emb_acc == "protected":
                    visible = allow_protected
                else:
                    visible = is_direct_friend
                if visible and f.name not in seen:
                    seen.add(f.name)
                    out.append(FieldInfo(
                        name=f.name,
                        type_str=f.type_str,
                        access=f.access,
                        origin_struct=f.origin_struct,
                        via_embed=True,
                        doc=f.doc,
                        loc=f.loc,
                    ))
            if emb_acc != "private":
                self._collect_embedded_fields(clean_b, binfo.embeds, False, allow_protected, visited, seen, out)

    def _get_struct_def(self, name: str) -> StructInfo | None:
        candidates = self.structs.get(name, [])
        for s in candidates:
            if s.is_definition:
                return s
        return candidates[0] if candidates else None

    def find_enclosing_function(self, path: str, line: int) -> FuncInfo | None:
        norm_path = str(Path(path).resolve())
        fidx = self.files.get(norm_path)
        if not fidx:
            return None
        for fn in fidx.funcs:
            if fn.body_range and fn.body_range[0] <= line <= fn.body_range[1]:
                return fn
        return None

    def resolve_var_type(self, path: str, line: int, var_name: str) -> str | None:
        enclosing = self.find_enclosing_function(path, line)
        if enclosing:
            for ptype, pname, _ in enclosing.params:
                if pname == var_name:
                    return ptype

        norm_path = str(Path(path).resolve())
        fidx = self.files.get(norm_path)
        if fidx:
            best: VarInfo | None = None
            for v in fidx.vars:
                if v.name == var_name and v.loc.line <= line:
                    if v.scope_func is None or (enclosing and v.scope_func == enclosing.name):
                        best = v
            if best:
                return best.type_str

        for v in self.vars.get(var_name, []):
            if v.scope_func is None:
                return v.type_str
        return None

    def find_definitions(self, name: str) -> list[LocationSpan]:
        locs: list[LocationSpan] = []
        for s in self.structs.get(name, []):
            if s.is_definition:
                locs.append(s.loc)
        for e in self.enums.get(name, []):
            locs.append(e.loc)
        for fn in self.funcs.get(name, []):
            if fn.is_definition:
                locs.append(fn.loc)
        for v in self.vars.get(name, []):
            locs.append(v.loc)
        for m in self.macros.get(name, []):
            locs.append(m.loc)
        for c in self.concepts.get(name, []):
            locs.append(c.loc)
        if not locs:
            for s in self.structs.get(name, []):
                locs.append(s.loc)
            for fn in self.funcs.get(name, []):
                locs.append(fn.loc)
        return locs

    def find_references(self, name: str) -> list[LocationSpan]:
        locs: list[LocationSpan] = []
        for fidx in self.files.values():
            for ref in fidx.refs:
                if ref.name == name:
                    locs.append(ref.loc)
        return locs

    def get_type_supertypes(self, struct_name: str) -> list[StructInfo]:
        sinfo = self._get_struct_def(_strip_template_args(struct_name))
        if not sinfo:
            return []
        out: list[StructInfo] = []
        for b in sinfo.embeds:
            binfo = self._get_struct_def(_strip_template_args(b))
            if binfo:
                out.append(binfo)
        return out

    def get_type_subtypes(self, struct_name: str) -> list[StructInfo]:
        target = _strip_template_args(struct_name)
        out: list[StructInfo] = []
        for candidates in self.structs.values():
            for s in candidates:
                if s.is_definition and target in s.embeds:
                    out.append(s)
        return out

    def get_all_symbols(self) -> list[dict[str, str]]:
        """Return lightweight {name, kind} dicts for semantic token highlighting."""
        out: list[dict[str, str]] = []
        for sname, slist in self.structs.items():
            out.append({"name": sname, "kind": "struct"})
            for s in slist:
                for f in s.fields:
                    out.append({"name": f.name, "kind": "property"})
        for ename, elist in self.enums.items():
            out.append({"name": ename, "kind": "enum"})
            for e in elist:
                for m_name, _, _ in e.enumerators:
                    out.append({"name": m_name, "kind": "enumMember"})
        for fname in self.funcs:
            out.append({"name": fname, "kind": "function"})
        for vname in self.vars:
            out.append({"name": vname, "kind": "variable"})
        for cname in self.concepts:
            out.append({"name": cname, "kind": "typeParameter"})
        for mname in self.macros:
            out.append({"name": mname, "kind": "macro"})
        for ns in getattr(self, "namespaces", {}):
            out.append({"name": ns, "kind": "namespace"})
        return out

    def lookup_symbol(
        self, name: str, uri: str = "", line: int = 0, col: int = 0
    ) -> dict[str, Any] | None:
        """Look up a symbol by name across all indexed files for hover & signatureHelp."""
        if name in self.funcs and self.funcs[name]:
            fn = next((f for f in self.funcs[name] if f.is_definition), self.funcs[name][0])
            t_prefix = f"template<{', '.join(fn.template_params)}> " if fn.template_params else ""
            q_prefix = (" ".join(fn.qualifiers) + " ") if fn.qualifiers else ""
            p_str = ", ".join(
                f"{pt} {pn}".strip() + (f" = {pd}" if pd else "")
                for pt, pn, pd in fn.params
            )
            sig = f"{t_prefix}{q_prefix}{fn.return_type} {fn.name}({p_str})".strip()
            return {
                "name": fn.name,
                "kind": "function",
                "signature": sig,
                "doc": fn.doc,
                "template_params": fn.template_params,
                "params": [{"type": pt, "name": pn, "default": pd} for pt, pn, pd in fn.params],
                "file": os.path.basename(fn.loc.path),
                "loc": fn.loc,
            }
        if name in self.structs and self.structs[name]:
            st = next((s for s in self.structs[name] if s.is_definition), self.structs[name][0])
            t_prefix = f"template<{', '.join(st.template_params)}> " if st.template_params else ""
            return {
                "name": st.name,
                "kind": "struct",
                "signature": f"{t_prefix}struct {st.name}",
                "doc": st.doc,
                "template_params": st.template_params,
                "file": os.path.basename(st.loc.path),
                "loc": st.loc,
            }
        if name in self.enums and self.enums[name]:
            en = self.enums[name][0]
            und = f" : {en.underlying}" if en.underlying else ""
            return {
                "name": en.name,
                "kind": "enum",
                "signature": f"enum struct {en.name}{und}",
                "doc": en.doc,
                "file": os.path.basename(en.loc.path),
                "loc": en.loc,
            }
        if name in self.vars and self.vars[name]:
            v = self.vars[name][0]
            return {
                "name": v.name,
                "kind": "variable",
                "signature": f"{v.type_str} {v.name}".strip(),
                "doc": v.doc,
                "file": os.path.basename(v.loc.path),
                "loc": v.loc,
            }
        if name in self.macros and self.macros[name]:
            m = self.macros[name][0]
            mp = f"({', '.join(m.params)})" if m.params is not None else ""
            return {
                "name": m.name,
                "kind": "macro",
                "signature": f"#define {m.name}{mp} {m.value}".strip(),
                "doc": m.doc,
                "file": os.path.basename(m.loc.path),
                "loc": m.loc,
            }
        if name in self.concepts and self.concepts[name]:
            c = self.concepts[name][0]
            return {
                "name": c.name,
                "kind": "typeParameter",
                "signature": f"concept {c.name}",
                "doc": c.doc,
                "file": os.path.basename(c.loc.path),
                "loc": c.loc,
            }
        return None

    def _scan_multiline_header_decls(self, path: str, text: str, fidx: FileIndex) -> None:
        """Scan multi-line C/C+ function prototypes and typedefs in headers."""
        clean = _strip_comments_and_strings(text)
        seen_funcs = {fn.name for fn in fidx.funcs}
        seen_structs = {st.name for st in fidx.structs}

        # Multi-line function prototypes (e.g. glibc stdio.h)
        fn_re = re.compile(
            r"(?:^|[;\n])\s*(?:extern\s+(?:\"C\"\s+)?)?"
            r"([A-Za-z_][\w\s\*&:<>]*?)\s+([A-Za-z_]\w*)\s*"
            r"\(([^;{}]{0,600}?)\)\s*"
            r"(?:__THROW|__wur|__nonnull\s*\([^)]*\)|__attribute__\s*\(\([^)]*\)\)|\s)*;",
            re.MULTILINE,
        )
        kw_skip = {"if", "while", "for", "switch", "return", "sizeof", "typedef", "__extension__"}
        for m in fn_re.finditer(clean):
            rtype = re.sub(r"\s+", " ", m.group(1)).strip()
            fname = m.group(2).strip()
            if fname in kw_skip or rtype.split()[0] in kw_skip or fname in seen_funcs:
                continue
            p_raw = re.sub(r"\s+", " ", m.group(3)).strip()
            p_raw = re.sub(r"\b__restrict\b", "", p_raw).strip()
            params = _parse_params(p_raw)
            line_no = clean[: m.start(2)].count("\n")
            fidx.funcs.append(
                FuncInfo(
                    name=fname,
                    return_type=rtype,
                    params=params,
                    template_params=[],
                    qualifiers=[],
                    namespace="",
                    doc="",
                    loc=LocationSpan(path, line_no, 0, line_no, len(fname)),
                    is_definition=False,
                    body_range=None,
                )
            )
            seen_funcs.add(fname)

        # Typedefs (e.g. typedef struct _IO_FILE FILE;)
        td_re = re.compile(r"(?:^|[;\n])\s*typedef\s+[^;{}]{1,200}?\b([A-Za-z_]\w*)\s*;")
        for m in td_re.finditer(clean):
            alias = m.group(1).strip()
            if alias not in seen_structs and alias not in seen_funcs:
                line_no = clean[: m.start(1)].count("\n")
                fidx.structs.append(
                    StructInfo(
                        name=alias,
                        template_params=[],
                        embeds=[],
                        fields=[],
                        friends=[],
                        doc="",
                        loc=LocationSpan(path, line_no, 0, line_no, len(alias)),
                        is_definition=False,
                    )
                )
                seen_structs.add(alias)
