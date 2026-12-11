import json
import os
import sys
import threading
import time
import urllib.parse
from typing import Any

from . import clang_bridge, features, indexer

DEFAULT_COMPILER = "/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+"


class DocumentStore:
    """Tracks open LSP documents and converts between file URIs and paths."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._docs: dict[str, dict[str, Any]] = {}

    @staticmethod
    def uri_to_path(uri: str) -> str:
        parsed = urllib.parse.urlparse(uri)
        if parsed.scheme == "file":
            return urllib.parse.unquote(parsed.path)
        return uri

    @staticmethod
    def path_to_uri(path: str) -> str:
        abs_path = os.path.abspath(path)
        return "file://" + urllib.parse.quote(abs_path, safe="/:")

    def open(self, uri: str, text: str, version: int, language_id: str) -> None:
        with self._lock:
            self._docs[uri] = {
                "text": text,
                "version": version,
                "languageId": language_id,
            }

    def update(self, uri: str, text: str, version: int | None = None) -> None:
        with self._lock:
            doc = self._docs.get(uri)
            if doc is None:
                self._docs[uri] = {
                    "text": text,
                    "version": version if version is not None else 0,
                    "languageId": "cplus",
                }
            else:
                doc["text"] = text
                if version is not None:
                    doc["version"] = version

    def close(self, uri: str) -> None:
        with self._lock:
            self._docs.pop(uri, None)

    def get(self, uri: str) -> dict[str, Any] | None:
        with self._lock:
            doc = self._docs.get(uri)
            return dict(doc) if doc is not None else None

    def get_text(self, uri: str) -> str | None:
        with self._lock:
            doc = self._docs.get(uri)
            return doc["text"] if doc is not None else None

    def all_uris(self) -> list[str]:
        with self._lock:
            return list(self._docs.keys())


class LspServer:
    """JSON-RPC 2.0 Language Server for C+."""

    def __init__(self) -> None:
        self.docs = DocumentStore()
        self.indexer = indexer.WorkspaceIndexer()
        self.workspace_roots: list[str] = []
        self.compiler_path: str = DEFAULT_COMPILER
        self.include_paths: list[str] = []
        self._write_lock = threading.Lock()
        self._last_diag_time: dict[str, float] = {}
        self._shutdown_requested = False
        self._exit_code = 0

    def send_message(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        with self._write_lock:
            sys.stdout.buffer.write(header + body)
            sys.stdout.buffer.flush()

    def send_response(self, req_id: Any, result: Any) -> None:
        self.send_message({"jsonrpc": "2.0", "id": req_id, "result": result})

    def send_error(self, req_id: Any, code: int, message: str) -> None:
        self.send_message(
            {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}
        )

    def send_notification(self, method: str, params: Any) -> None:
        self.send_message({"jsonrpc": "2.0", "method": method, "params": params})

    def _index_includes(self, file_path: str, text: str) -> None:
        headers = clang_bridge.resolve_includes(
            self.compiler_path, file_path, text, self.include_paths
        )
        for hpath in headers:
            if hpath not in self.indexer.files:
                try:
                    with open(hpath, "r", encoding="utf-8", errors="replace") as f:
                        self.indexer.update_document(hpath, f.read())
                except OSError:
                    pass

    def _publish_diagnostics(self, uri: str, text: str) -> None:
        file_path = self.docs.uri_to_path(uri)
        diags = clang_bridge.run_diagnostics(
            self.compiler_path, file_path, text, self.include_paths
        )
        self.send_notification(
            "textDocument/publishDiagnostics",
            {"uri": uri, "diagnostics": diags},
        )

    def _handle_initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        roots: list[str] = []
        if params.get("workspaceFolders"):
            for folder in params["workspaceFolders"]:
                uri = folder.get("uri")
                if uri:
                    roots.append(self.docs.uri_to_path(uri))
        elif params.get("rootUri"):
            roots.append(self.docs.uri_to_path(params["rootUri"]))
        elif params.get("rootPath"):
            roots.append(params["rootPath"])
        self.workspace_roots = roots

        init_opts = params.get("initializationOptions") or {}
        if isinstance(init_opts, dict):
            if init_opts.get("compilerPath"):
                self.compiler_path = str(init_opts["compilerPath"])
            if isinstance(init_opts.get("includePaths"), list):
                self.include_paths = [str(p) for p in init_opts["includePaths"]]

        return {
            "capabilities": {
                "textDocumentSync": 1,
                "completionProvider": {
                    "triggerCharacters": [".", ">", ":", "@", "#", '"', "/"]
                },
                "hoverProvider": True,
                "signatureHelpProvider": {"triggerCharacters": ["(", ","]},
                "definitionProvider": True,
                "declarationProvider": True,
                "typeDefinitionProvider": True,
                "referencesProvider": True,
                "documentHighlightProvider": True,
                "documentSymbolProvider": True,
                "workspaceSymbolProvider": True,
                "renameProvider": {"prepareProvider": True},
                "foldingRangeProvider": True,
                "codeActionProvider": True,
                "callHierarchyProvider": True,
                "typeHierarchyProvider": True,
                "inlayHintProvider": True,
                "documentFormattingProvider": True,
                "documentRangeFormattingProvider": True,
                "documentLinkProvider": {"resolveProvider": False},
                "semanticTokensProvider": {
                    "legend": {
                        "tokenTypes": [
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
                        ],
                        "tokenModifiers": [
                            "declaration",
                            "definition",
                            "readonly",
                            "static",
                        ],
                    },
                    "full": True,
                },
            },
            "serverInfo": {"name": "cplus-lsp", "version": "1.0.0"},
        }

    def handle_message(self, msg: dict[str, Any]) -> bool:
        """Handles one JSON-RPC message. Returns False when the server should exit."""
        method = msg.get("method")
        req_id = msg.get("id")
        params = msg.get("params") or {}

        if method == "exit":
            self._exit_code = 0 if self._shutdown_requested else 1
            return False

        if method == "shutdown":
            self._shutdown_requested = True
            if req_id is not None:
                self.send_response(req_id, None)
            return True

        if method == "initialize":
            result = self._handle_initialize(params)
            if req_id is not None:
                self.send_response(req_id, result)
            return True

        if method == "initialized":
            return True

        if method == "workspace/didChangeConfiguration":
            settings = params.get("settings") or {}
            cplus_cfg = settings.get("cplus", settings) if isinstance(settings, dict) else {}
            if isinstance(cplus_cfg, dict):
                if cplus_cfg.get("compilerPath"):
                    self.compiler_path = str(cplus_cfg["compilerPath"])
                if isinstance(cplus_cfg.get("includePaths"), list):
                    self.include_paths = [str(p) for p in cplus_cfg["includePaths"]]
            return True

        if method == "textDocument/didOpen":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            text = td.get("text", "")
            version = td.get("version", 0)
            lang_id = td.get("languageId", "cplus")
            self.docs.open(uri, text, version, lang_id)
            fpath = self.docs.uri_to_path(uri)
            self.indexer.update_document(fpath, text)
            self._index_includes(fpath, text)
            self._publish_diagnostics(uri, text)
            return True

        if method == "textDocument/didChange":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            version = td.get("version")
            changes = params.get("contentChanges") or []
            if changes:
                text = changes[-1].get("text", "")
                self.docs.update(uri, text, version)
                fpath = self.docs.uri_to_path(uri)
                self.indexer.update_document(fpath, text)
                self._index_includes(fpath, text)
                now = time.monotonic()
                if now - self._last_diag_time.get(uri, 0.0) >= 0.15:
                    self._last_diag_time[uri] = now
                    self._publish_diagnostics(uri, text)
            return True

        if method == "textDocument/didSave":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            text = params.get("text")
            if text is None:
                text = self.docs.get_text(uri)
            if text is not None:
                fpath = self.docs.uri_to_path(uri)
                self.indexer.update_document(fpath, text)
                self._index_includes(fpath, text)
                now = time.monotonic()
                if now - self._last_diag_time.get(uri, 0.0) >= 0.15:
                    self._last_diag_time[uri] = now
                    self._publish_diagnostics(uri, text)
            return True

        if method == "textDocument/didClose":
            td = params.get("textDocument") or {}
            uri = td.get("uri", "")
            self.docs.close(uri)
            return True

        if method and (
            method.startswith("textDocument/")
            or method == "workspace/symbol"
            or method.startswith("callHierarchy/")
            or method.startswith("typeHierarchy/")
        ):
            if req_id is not None:
                try:
                    result = features.handle_request(self, method, params)
                    self.send_response(req_id, result)
                except Exception as exc:
                    self.send_error(req_id, -32603, str(exc))
            return True

        if req_id is not None:
            self.send_error(req_id, -32601, f"Method not found: {method}")
        return True


def _read_message() -> dict[str, Any] | None:
    content_length = None
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            break
        if stripped.lower().startswith(b"content-length:"):
            content_length = int(stripped.split(b":", 1)[1].strip())
    if content_length is None:
        return None
    body = sys.stdin.buffer.read(content_length)
    if not body:
        return None
    return json.loads(body.decode("utf-8"))


def run_server() -> None:
    server = LspServer()
    while True:
        msg = _read_message()
        if msg is None:
            break
        if not server.handle_message(msg):
            break
    sys.exit(server._exit_code)
