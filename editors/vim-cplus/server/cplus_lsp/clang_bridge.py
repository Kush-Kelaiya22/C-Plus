import json
import os
import re
import shlex
import shutil
import subprocess
from typing import Any

_DIAG_RE = re.compile(
    r"^(?:<stdin>|.+?):(\d+):(\d+):\s*(?:(\{[^}]+\})\s*)?(error|warning|note):\s*(.+)$"
)
_COMPLETION_RE = re.compile(r"^COMPLETION:\s*(.+?)\s*:\s*(.*)$")

_SEVERITY_MAP = {
    "error": 1,
    "warning": 2,
    "note": 3,
}

_FLAG_PREFIXES = ("-I", "-D", "-U", "--target=", "-mcpu=", "-march=", "-mabi=")
_FLAG_EXACT = {"-nostdinc", "-ffreestanding", "-fshort-enums"}


def _get_compile_flags_from_db(file_path: str) -> list[str]:
    if not file_path:
        return []
    cur = os.path.dirname(os.path.abspath(file_path))
    db_path = None
    for _ in range(6):
        for rel in ("compile_commands.json", os.path.join("build", "compile_commands.json")):
            cand = os.path.join(cur, rel)
            if os.path.isfile(cand):
                db_path = cand
                break
        if db_path:
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    if not db_path:
        return []
    try:
        with open(db_path, "r", encoding="utf-8") as fh:
            entries = json.load(fh)
    except (OSError, ValueError):
        return []
    abs_target = os.path.realpath(file_path)
    match = None
    for entry in entries:
        ef = entry.get("file", "")
        ed = entry.get("directory", "")
        ep = ef if os.path.isabs(ef) else os.path.join(ed, ef)
        if os.path.realpath(ep) == abs_target:
            match = entry
            break
    if not match and entries:
        match = entries[0]
    if not match:
        return []
    raw_args = match.get("arguments")
    if raw_args is None:
        cmd = match.get("command", "")
        try:
            raw_args = shlex.split(cmd)
        except ValueError:
            return []
    out: list[str] = []
    i = 0
    while i < len(raw_args):
        tok = raw_args[i]
        if tok in ("-I", "-isystem", "-D", "-U") and i + 1 < len(raw_args):
            out.extend([tok, raw_args[i + 1]])
            i += 2
            continue
        if tok in _FLAG_EXACT or tok.startswith(_FLAG_PREFIXES):
            out.append(tok)
        i += 1
    return out


def _build_compile_args(
    compiler_path: str, file_path: str, include_paths: list[str]
) -> list[str]:
    args = [compiler_path, "-fsyntax-only"]
    file_dir = os.path.dirname(os.path.abspath(file_path)) if file_path else ""
    if file_dir:
        args.extend(["-I", file_dir])
    for inc in include_paths:
        args.extend(["-I", inc])
    args.extend(_get_compile_flags_from_db(file_path))
    return args


def run_diagnostics(
    compiler_path: str, file_path: str, text: str, include_paths: list[str]
) -> list[dict[str, Any]]:
    if not os.path.exists(compiler_path):
        return []
    args = _build_compile_args(compiler_path, file_path, include_paths)
    args = (
        [args[0], "-fsyntax-only", "-fno-color-diagnostics", "-fdiagnostics-print-source-range-info"]
        + args[2:]
        + ["-x", "c+", "-"]
    )
    try:
        proc = subprocess.run(
            args,
            input=text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
    except (subprocess.TimeoutExpired, OSError):
        return []

    text_lines = text.splitlines()
    diagnostics: list[dict[str, Any]] = []
    for raw_line in proc.stderr.decode("utf-8", errors="replace").splitlines():
        m = _DIAG_RE.match(raw_line)
        if not m:
            continue
        line = max(0, int(m.group(1)) - 1)
        col = max(0, int(m.group(2)) - 1)
        end_col = col + 1
        if 0 <= line < len(text_lines):
            ln = text_lines[line]
            if col < len(ln) and (ln[col].isalnum() or ln[col] == "_"):
                end_col = col
                while end_col < len(ln) and (ln[end_col].isalnum() or ln[end_col] == "_"):
                    end_col += 1
        severity = _SEVERITY_MAP.get(m.group(4), 1)
        message = m.group(5).strip()
        diagnostics.append(
            {
                "range": {
                    "start": {"line": line, "character": col},
                    "end": {"line": line, "character": end_col},
                },
                "severity": severity,
                "source": "clang+",
                "message": message,
            }
        )
    return diagnostics


def run_code_completion(
    compiler_path: str,
    file_path: str,
    text: str,
    line_1based: int,
    col_1based: int,
    include_paths: list[str],
) -> list[dict[str, str]]:
    if not os.path.exists(compiler_path):
        return []
    args = _build_compile_args(compiler_path, file_path, include_paths)
    args.extend(
        [
            "-Xclang",
            f"-code-completion-at=<stdin>:{line_1based}:{col_1based}",
            "-x",
            "c+",
            "-",
        ]
    )
    try:
        proc = subprocess.run(
            args,
            input=text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=4,
        )
    except (subprocess.TimeoutExpired, OSError):
        return []

    items: list[dict[str, str]] = []
    for raw_line in proc.stdout.decode("utf-8", errors="replace").splitlines():
        m = _COMPLETION_RE.match(raw_line)
        if not m:
            continue
        label = m.group(1).strip()
        sig = m.group(2).strip()
        # Parse clang's [#ret#]name(<#params#>) chunks into clean detail & kind
        ret_m = re.match(r"^\[#([^#]+)#\]", sig)
        ret_type = ret_m.group(1).strip() if ret_m else ""
        clean_sig = re.sub(r"\[#([^#]+)#\]", r"\1 ", sig)
        clean_sig = re.sub(r"<#([^#]+)#>", r"\1", clean_sig)
        clean_sig = re.sub(r"\{#([^#]+)#\}", r"\1", clean_sig)
        clean_sig = re.sub(r"\s+", " ", clean_sig).strip()
        if "(" in sig:
            kind = "function"
        elif ret_type in ("struct", "class", "enum", "typedef") or sig.startswith("struct "):
            kind = "struct"
        elif (not ret_type and sig == label) or label.endswith("_t"):
            kind = "struct"
            if clean_sig == label:
                clean_sig = f"typedef {label}"
        elif label.isupper() and "_" in label:
            kind = "macro"
        else:
            kind = "variable"
        items.append({"label": label, "kind": kind, "detail": clean_sig, "signature": clean_sig})
    return items


def run_clang_format(
    text: str, range_lines: tuple[int, int] | None = None
) -> str | None:
    fmt_bin = shutil.which("clang-format")
    if not fmt_bin:
        return _builtin_format(text)
    args = [fmt_bin, "--assume-filename=main.cpp"]
    if range_lines is not None:
        start_line, end_line = range_lines
        args.append(f"--lines={start_line}:{end_line}")
    try:
        proc = subprocess.run(
            args,
            input=text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
    except (subprocess.TimeoutExpired, OSError):
        return _builtin_format(text)
    if proc.returncode != 0:
        return _builtin_format(text)
    return proc.stdout.decode("utf-8", errors="replace")


def _builtin_format(text: str) -> str:
    """Built-in C+ formatter: brace indent, access labels, preprocessor at col 0, and = alignment."""
    out: list[str] = []
    indent = 0
    in_block_comment = False
    blank_run = 0
    for raw in text.replace("\r\n", "\n").splitlines():
        t = raw.strip()
        if not t:
            blank_run += 1
            if blank_run <= 1:
                out.append("")
            continue
        blank_run = 0
        if in_block_comment:
            if "*/" in t:
                in_block_comment = False
            pad = "    " * indent
            out.append(f"{pad} {t}" if t.startswith("*") else f"{pad}{t}")
            continue
        if t.startswith("#"):
            out.append(t)
            continue
        leading_close = 1 if t.startswith("}") else 0
        line_indent = max(0, indent - leading_close)
        if t in ("public:", "protected:", "private:"):
            line_indent = max(0, line_indent - 1)
        out.append(("    " * line_indent) + t)
        # Update brace depth outside strings/line comments
        in_str = False
        i = 0
        while i < len(t):
            ch = t[i]
            c2 = t[i : i + 2]
            if c2 == "//" and not in_str:
                break
            if c2 == "/*" and not in_str:
                in_block_comment = True
                i += 2
                continue
            if ch == '"' and (i == 0 or t[i - 1] != "\\"):
                in_str = not in_str
            elif not in_str:
                if ch == "{":
                    indent += 1
                elif ch == "}":
                    indent = max(0, indent - 1)
            i += 1
    while out and out[-1] == "":
        out.pop()
    return ("\n".join(out) + "\n") if out else ""


_INCLUDE_CACHE: dict[tuple[str, str], list[str]] = {}
_SYS_INC_CACHE: dict[str, list[str]] = {}


def resolve_includes(
    compiler_path: str, file_path: str, text: str, include_paths: list[str]
) -> list[str]:
    """Return ordered unique paths of all headers included by `text`."""
    inc_lines = "\n".join(
        ln.strip() for ln in text.splitlines() if ln.lstrip().startswith("#include")
    )
    if not inc_lines:
        return []
    key = (file_path, inc_lines)
    if key in _INCLUDE_CACHE:
        return _INCLUDE_CACHE[key]

    cmd = [compiler_path, "-E", "-H"]
    file_dir = os.path.dirname(file_path) if file_path else ""
    if file_dir:
        cmd.extend(["-I", file_dir])
    for p in include_paths:
        if p:
            cmd.extend(["-I", p])
    cmd.extend(["-x", "c+", "-"])

    try:
        proc = subprocess.run(
            cmd,
            input=text.encode("utf-8", errors="replace"),
            capture_output=True,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []

    seen: set[str] = set()
    headers: list[str] = []
    for ln in proc.stderr.decode("utf-8", errors="replace").splitlines():
        if ln.startswith("."):
            parts = ln.split(" ", 1)
            if len(parts) == 2:
                hpath = os.path.abspath(parts[1].strip())
                if hpath not in seen and os.path.isfile(hpath):
                    seen.add(hpath)
                    headers.append(hpath)
    _INCLUDE_CACHE[key] = headers
    return headers


def get_system_include_dirs(compiler_path: str) -> list[str]:
    """Return system include directories searched by clang+."""
    if compiler_path in _SYS_INC_CACHE:
        return _SYS_INC_CACHE[compiler_path]
    dirs: list[str] = []
    if compiler_path and os.path.exists(compiler_path):
        try:
            proc = subprocess.run(
                [compiler_path, "-E", "-Wp,-v", "-x", "c+", "/dev/null"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=3,
            )
            in_search = False
            for ln in proc.stderr.decode("utf-8", errors="replace").splitlines():
                if "#include <...> search starts here:" in ln:
                    in_search = True
                    continue
                if "End of search list." in ln:
                    break
                if in_search:
                    cand = os.path.abspath(ln.strip())
                    if os.path.isdir(cand) and cand not in dirs:
                        dirs.append(cand)
        except (OSError, subprocess.TimeoutExpired):
            pass
    for fallback in ("/usr/local/include", "/usr/include"):
        if os.path.isdir(fallback) and fallback not in dirs:
            dirs.append(fallback)
    _SYS_INC_CACHE[compiler_path] = dirs
    return dirs
