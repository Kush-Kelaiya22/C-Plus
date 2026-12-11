#!/usr/bin/env python3
"""End-to-end stdio JSON-RPC test for cplus-lsp."""
import json
import os
import subprocess
import sys

SERVER = os.path.join(
    os.path.dirname(__file__),
    "..", "..", "editors", "vscode-cplus", "server", "cplus-lsp"
)


def send(proc, obj):
    body = json.dumps(obj).encode("utf-8")
    header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    proc.stdin.write(header + body)
    proc.stdin.flush()


def recv(proc):
    headers = b""
    while not headers.endswith(b"\r\n\r\n"):
        ch = proc.stdout.read(1)
        if not ch:
            raise EOFError("EOF reading LSP header")
        headers += ch
    length = 0
    for line in headers.decode("ascii").split("\r\n"):
        if line.lower().startswith("content-length:"):
            length = int(line.split(":", 1)[1].strip())
    body = proc.stdout.read(length)
    return json.loads(body.decode("utf-8"))


def request(proc, req_id, method, params):
    send(proc, {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
    while True:
        msg = recv(proc)
        if msg.get("id") == req_id:
            if "error" in msg:
                raise RuntimeError(f"{method} error: {msg['error']}")
            return msg.get("result")


def main():
    proc = subprocess.Popen(
        ["python3", os.path.abspath(SERVER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        init = request(proc, 1, "initialize", {
            "processId": os.getpid(),
            "rootUri": "file:///tmp/cplus_test",
            "capabilities": {},
        })
        assert "capabilities" in init
        send(proc, {"jsonrpc": "2.0", "method": "initialized", "params": {}})

        sample = """\
/**
 * @brief Base entity struct.
 */
struct Base {
public:
    int id;
protected:
    int secret_base;
};

template<typename T>
struct Box {
    @embed Base;
public:
    T value;
private:
    int hidden;
    friend void inspect(Box<T>* b);
};

/**
 * @brief Inspects a Box.
 * @param b Pointer to Box.
 * @return Hidden value.
 */
template<typename T>
void inspect(Box<T>* b) {
    // @
    b->
}

void outside(Box<int>* b) {
    b->
}
"""
        uri = "file:///tmp/cplus_test/test.c+"
        send(proc, {
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {
                "textDocument": {
                    "uri": uri,
                    "languageId": "cplus",
                    "version": 1,
                    "text": sample,
                }
            },
        })

        # 1. Friend member completion (line 28: "    b->")
        comp_friend = request(proc, 2, "textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": {"line": 28, "character": 7},
        })
        labels_friend = {c["label"] for c in comp_friend}
        assert "value" in labels_friend, f"missing value: {labels_friend}"
        assert "hidden" in labels_friend, f"missing hidden in friend: {labels_friend}"
        assert "secret_base" in labels_friend, f"missing @embed protected in friend: {labels_friend}"

        # 2. Outside member completion (line 32: "    b->")
        comp_out = request(proc, 3, "textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": {"line": 32, "character": 7},
        })
        labels_out = {c["label"] for c in comp_out}
        assert "value" in labels_out and "id" in labels_out, f"missing public: {labels_out}"
        assert "hidden" not in labels_out, f"private leaked outside friend: {labels_out}"
        assert "secret_base" not in labels_out, f"protected leaked outside friend: {labels_out}"

        # 3. Comment Doxygen @-tag completion (line 27: "    // @")
        comp_doc = request(proc, 4, "textDocument/completion", {
            "textDocument": {"uri": uri},
            "position": {"line": 27, "character": 8},
        })
        doc_labels = {c["label"] for c in comp_doc}
        assert "@param" in doc_labels and "hidden" not in doc_labels, f"bad comment comp: {doc_labels}"

        # 4. Hover, DocumentSymbol, SemanticTokens, Folding, TypeHierarchy
        hov = request(proc, 5, "textDocument/hover", {
            "textDocument": {"uri": uri},
            "position": {"line": 25, "character": 7},
        })
        assert hov and "Inspects a Box" in hov["contents"]["value"], f"bad hover: {hov}"

        syms = request(proc, 6, "textDocument/documentSymbol", {"textDocument": {"uri": uri}})
        assert len(syms) >= 4, f"expected >=4 symbols, got {len(syms)}"

        sem = request(proc, 7, "textDocument/semanticTokens/full", {"textDocument": {"uri": uri}})
        assert sem and len(sem["data"]) > 0, "empty semanticTokens"

        fold = request(proc, 8, "textDocument/foldingRange", {"textDocument": {"uri": uri}})
        assert len(fold) >= 3, f"expected folding ranges, got {fold}"

        th = request(proc, 9, "textDocument/prepareTypeHierarchy", {
            "textDocument": {"uri": uri},
            "position": {"line": 11, "character": 8},
        })
        assert th and len(th) == 1, f"expected Box type hierarchy: {th}"
        sup = request(proc, 10, "typeHierarchy/supertypes", {"item": th[0]})
        assert sup and sup[0]["name"] == "Base", f"expected Base supertype: {sup}"

        # 5. TerraRTOS main.c+ if present
        terra = "/home/kushk/Projects/TerraRTOS/main.c+"
        if os.path.exists(terra):
            with open(terra, "r", encoding="utf-8") as f:
                terra_text = f.read()
            t_uri = "file://" + terra
            send(proc, {
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {
                    "textDocument": {
                        "uri": t_uri,
                        "languageId": "cplus",
                        "version": 1,
                        "text": terra_text,
                    }
                },
            })
            t_syms = request(proc, 11, "textDocument/documentSymbol", {"textDocument": {"uri": t_uri}})
            print(f"TerraRTOS documentSymbol count: {len(t_syms)}")

        request(proc, 99, "shutdown", None)
        send(proc, {"jsonrpc": "2.0", "method": "exit", "params": None})
        print("ALL LSP CHECKS PASSED")
    finally:
        err = proc.stderr.read().decode("utf-8", errors="replace")
        if err:
            print("SERVER STDERR:\n" + err, file=sys.stderr)
        proc.kill()
        proc.wait()


if __name__ == "__main__":
    main()
