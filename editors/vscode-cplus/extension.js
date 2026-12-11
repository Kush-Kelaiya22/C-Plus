const vscode = require("vscode");
const { spawn } = require("child_process");
const path = require("path");

const TOKEN_TYPES = [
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
  "typeParameter"
];
const TOKEN_MODIFIERS = ["declaration", "definition", "readonly", "static"];
const SEMANTIC_LEGEND = new vscode.SemanticTokensLegend(TOKEN_TYPES, TOKEN_MODIFIERS);

class CPlusLspClient {
  constructor(context, output) {
    this.context = context;
    this.output = output;
    this.proc = null;
    this.nextId = 1;
    this.pending = new Map();
    this.buffer = Buffer.alloc(0);
    this.diagnostics = vscode.languages.createDiagnosticCollection("cplus");
    this.ready = false;
  }

  start() {
    const serverScript = path.join(this.context.extensionPath, "server", "cplus-lsp");
    this.proc = spawn("python3", [serverScript], { stdio: ["pipe", "pipe", "pipe"] });
    this.proc.stdout.on("data", (chunk) => this._onData(chunk));
    this.proc.stderr.on("data", (chunk) => this.output.append(chunk.toString("utf8")));
    this.proc.on("exit", (code) => {
      this.output.appendLine(`[cplus-lsp] exited with code ${code}`);
      this.ready = false;
      for (const { reject } of this.pending.values()) {
        reject(new Error("cplus-lsp exited"));
      }
      this.pending.clear();
    });

    const folders = vscode.workspace.workspaceFolders || [];
    const workspaceFolders = folders.map((f) => ({
      uri: f.uri.toString(),
      name: f.name
    }));
    const cfg = vscode.workspace.getConfiguration("cplus");
    return this.request("initialize", {
      processId: process.pid,
      rootUri: folders.length ? folders[0].uri.toString() : null,
      workspaceFolders,
      initializationOptions: {
        compilerPath: cfg.get("compilerPath"),
        includePaths: cfg.get("includePaths") || []
      },
      capabilities: {
        textDocument: {
          semanticTokens: {
            tokenTypes: TOKEN_TYPES,
            tokenModifiers: TOKEN_MODIFIERS
          }
        }
      }
    }).then(() => {
      this.notify("initialized", {});
      this.ready = true;
      for (const doc of vscode.workspace.textDocuments) {
        if (doc.languageId === "cplus") {
          this.didOpen(doc);
        }
      }
    });
  }

  stop() {
    if (!this.proc) return Promise.resolve();
    return this.request("shutdown", null)
      .catch(() => {})
      .finally(() => {
        this.notify("exit", null);
        try { this.proc.kill(); } catch (_) {}
        this.proc = null;
      });
  }

  _send(obj) {
    if (!this.proc || !this.proc.stdin.writable) return;
    const body = Buffer.from(JSON.stringify(obj), "utf8");
    const header = Buffer.from(`Content-Length: ${body.length}\r\n\r\n`, "ascii");
    this.proc.stdin.write(Buffer.concat([header, body]));
  }

  request(method, params) {
    return new Promise((resolve, reject) => {
      const id = this.nextId++;
      this.pending.set(id, { resolve, reject });
      this._send({ jsonrpc: "2.0", id, method, params });
    });
  }

  notify(method, params) {
    this._send({ jsonrpc: "2.0", method, params });
  }

  _onData(chunk) {
    this.buffer = Buffer.concat([this.buffer, chunk]);
    while (true) {
      const sep = this.buffer.indexOf("\r\n\r\n");
      if (sep === -1) break;
      const headerStr = this.buffer.slice(0, sep).toString("ascii");
      const match = /Content-Length:\s*(\d+)/i.exec(headerStr);
      if (!match) {
        this.buffer = this.buffer.slice(sep + 4);
        continue;
      }
      const len = parseInt(match[1], 10);
      const total = sep + 4 + len;
      if (this.buffer.length < total) break;
      const bodyStr = this.buffer.slice(sep + 4, total).toString("utf8");
      this.buffer = this.buffer.slice(total);
      try {
        this._handleMessage(JSON.parse(bodyStr));
      } catch (err) {
        this.output.appendLine(`[cplus-lsp] JSON parse error: ${err.message}`);
      }
    }
  }

  _handleMessage(msg) {
    if (Object.prototype.hasOwnProperty.call(msg, "id") && this.pending.has(msg.id)) {
      const { resolve, reject } = this.pending.get(msg.id);
      this.pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message || "LSP error"));
      else resolve(msg.result);
      return;
    }
    if (msg.method === "textDocument/publishDiagnostics" && msg.params) {
      const cfg = vscode.workspace.getConfiguration("cplus");
      const uri = vscode.Uri.parse(msg.params.uri);
      if (!cfg.get("diagnostics.enable", true)) {
        this.diagnostics.set(uri, []);
        return;
      }
      const diags = (msg.params.diagnostics || []).map((d) => {
        const range = toVsRange(d.range);
        const sev = d.severity === 1 ? vscode.DiagnosticSeverity.Error
          : d.severity === 2 ? vscode.DiagnosticSeverity.Warning
          : d.severity === 3 ? vscode.DiagnosticSeverity.Information
          : vscode.DiagnosticSeverity.Hint;
        const diag = new vscode.Diagnostic(range, d.message, sev);
        diag.source = d.source || "clang+";
        return diag;
      });
      this.diagnostics.set(uri, diags);
    }
  }

  didOpen(doc) {
    this.notify("textDocument/didOpen", {
      textDocument: {
        uri: doc.uri.toString(),
        languageId: doc.languageId,
        version: doc.version,
        text: doc.getText()
      }
    });
  }

  didChange(doc) {
    this.notify("textDocument/didChange", {
      textDocument: { uri: doc.uri.toString(), version: doc.version },
      contentChanges: [{ text: doc.getText() }]
    });
  }

  didSave(doc) {
    this.notify("textDocument/didSave", {
      textDocument: { uri: doc.uri.toString() },
      text: doc.getText()
    });
  }

  didClose(doc) {
    this.notify("textDocument/didClose", {
      textDocument: { uri: doc.uri.toString() }
    });
    this.diagnostics.delete(doc.uri);
  }
}

function toLspPos(pos) {
  return { line: pos.line, character: pos.character };
}

function toLspRange(range) {
  return { start: toLspPos(range.start), end: toLspPos(range.end) };
}

function toVsPos(pos) {
  return new vscode.Position(pos.line || 0, pos.character || 0);
}

function toVsRange(range) {
  if (!range) return new vscode.Range(0, 0, 0, 0);
  return new vscode.Range(toVsPos(range.start), toVsPos(range.end));
}

function toVsLocation(loc) {
  if (!loc) return null;
  return new vscode.Location(vscode.Uri.parse(loc.uri), toVsRange(loc.range));
}

function toVsMarkdown(doc) {
  if (!doc) return undefined;
  if (typeof doc === "string") return new vscode.MarkdownString(doc);
  if (doc.value) return new vscode.MarkdownString(doc.value);
  return undefined;
}

function mapSymbolKind(kind) {
  const map = {
    1: vscode.SymbolKind.File,
    2: vscode.SymbolKind.Module,
    3: vscode.SymbolKind.Namespace,
    5: vscode.SymbolKind.Class,
    6: vscode.SymbolKind.Method,
    7: vscode.SymbolKind.Property,
    8: vscode.SymbolKind.Field,
    10: vscode.SymbolKind.Enum,
    11: vscode.SymbolKind.Interface,
    12: vscode.SymbolKind.Function,
    13: vscode.SymbolKind.Variable,
    14: vscode.SymbolKind.Constant,
    22: vscode.SymbolKind.EnumMember,
    23: vscode.SymbolKind.Struct,
    26: vscode.SymbolKind.TypeParameter
  };
  return map[kind] || vscode.SymbolKind.Variable;
}

function mapCompletionKind(kind) {
  const map = {
    2: vscode.CompletionItemKind.Method,
    3: vscode.CompletionItemKind.Function,
    5: vscode.CompletionItemKind.Field,
    6: vscode.CompletionItemKind.Variable,
    7: vscode.CompletionItemKind.Class,
    9: vscode.CompletionItemKind.Module,
    10: vscode.CompletionItemKind.Property,
    13: vscode.CompletionItemKind.Enum,
    14: vscode.CompletionItemKind.Keyword,
    17: vscode.CompletionItemKind.File,
    20: vscode.CompletionItemKind.EnumMember,
    21: vscode.CompletionItemKind.Constant,
    22: vscode.CompletionItemKind.Struct,
    25: vscode.CompletionItemKind.TypeParameter
  };
  return map[kind] || vscode.CompletionItemKind.Text;
}

function activate(context) {
  const output = vscode.window.createOutputChannel("C+ Language Server");
  const client = new CPlusLspClient(context, output);
  const selector = { language: "cplus", scheme: "file" };

  context.subscriptions.push(output, client.diagnostics);
  client.start().catch((err) => output.appendLine(`[cplus-lsp] start failed: ${err.message}`));

  context.subscriptions.push(
    vscode.workspace.onDidOpenTextDocument((doc) => {
      if (doc.languageId === "cplus") client.didOpen(doc);
    }),
    vscode.workspace.onDidChangeTextDocument((e) => {
      if (e.document.languageId === "cplus") client.didChange(e.document);
    }),
    vscode.workspace.onDidSaveTextDocument((doc) => {
      if (doc.languageId === "cplus") client.didSave(doc);
    }),
    vscode.workspace.onDidCloseTextDocument((doc) => {
      if (doc.languageId === "cplus") client.didClose(doc);
    }),
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("cplus")) {
        const cfg = vscode.workspace.getConfiguration("cplus");
        client.notify("workspace/didChangeConfiguration", {
          settings: {
            cplus: {
              compilerPath: cfg.get("compilerPath"),
              includePaths: cfg.get("includePaths") || []
            }
          }
        });
      }
    })
  );

  context.subscriptions.push(
    vscode.languages.registerCompletionItemProvider(
      selector,
      {
        async provideCompletionItems(doc, pos, _token, ctx) {
          const res = await client.request("textDocument/completion", {
            textDocument: { uri: doc.uri.toString() },
            position: toLspPos(pos),
            context: {
              triggerKind: ctx.triggerKind,
              triggerCharacter: ctx.triggerCharacter
            }
          });
          const items = Array.isArray(res) ? res : (res && res.items) || [];
          return items.map((it) => {
            const item = new vscode.CompletionItem(it.label, mapCompletionKind(it.kind));
            if (it.detail) item.detail = it.detail;
            if (it.documentation) item.documentation = toVsMarkdown(it.documentation);
            if (it.sortText) item.sortText = it.sortText;
            if (it.filterText) item.filterText = it.filterText;
            if (it.insertText) item.insertText = it.insertText;
            return item;
          });
        }
      },
      ".", ">", ":", "@", "#", "\"", "/", "<"
    ),
    vscode.languages.registerHoverProvider(selector, {
      async provideHover(doc, pos) {
        const res = await client.request("textDocument/hover", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos)
        });
        if (!res || !res.contents) return null;
        return new vscode.Hover(toVsMarkdown(res.contents), res.range ? toVsRange(res.range) : undefined);
      }
    }),
    vscode.languages.registerSignatureHelpProvider(
      selector,
      {
        async provideSignatureHelp(doc, pos) {
          const res = await client.request("textDocument/signatureHelp", {
            textDocument: { uri: doc.uri.toString() },
            position: toLspPos(pos)
          });
          if (!res || !res.signatures || !res.signatures.length) return null;
          const help = new vscode.SignatureHelp();
          help.activeSignature = res.activeSignature || 0;
          help.activeParameter = res.activeParameter || 0;
          help.signatures = res.signatures.map((s) => {
            const sig = new vscode.SignatureInformation(s.label, toVsMarkdown(s.documentation));
            sig.parameters = (s.parameters || []).map(
              (p) => new vscode.ParameterInformation(p.label, toVsMarkdown(p.documentation))
            );
            return sig;
          });
          return help;
        }
      },
      "(", ","
    ),
    vscode.languages.registerDefinitionProvider(selector, {
      async provideDefinition(doc, pos) {
        const res = await client.request("textDocument/definition", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos)
        });
        if (!res) return null;
        return Array.isArray(res) ? res.map(toVsLocation).filter(Boolean) : toVsLocation(res);
      }
    }),
    vscode.languages.registerDeclarationProvider(selector, {
      async provideDeclaration(doc, pos) {
        const res = await client.request("textDocument/declaration", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos)
        });
        if (!res) return null;
        return Array.isArray(res) ? res.map(toVsLocation).filter(Boolean) : toVsLocation(res);
      }
    }),
    vscode.languages.registerTypeDefinitionProvider(selector, {
      async provideTypeDefinition(doc, pos) {
        const res = await client.request("textDocument/typeDefinition", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos)
        });
        if (!res) return null;
        return Array.isArray(res) ? res.map(toVsLocation).filter(Boolean) : toVsLocation(res);
      }
    }),
    vscode.languages.registerReferenceProvider(selector, {
      async provideReferences(doc, pos, ctx) {
        const res = await client.request("textDocument/references", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos),
          context: { includeDeclaration: ctx.includeDeclaration }
        });
        return (res || []).map(toVsLocation).filter(Boolean);
      }
    }),
    vscode.languages.registerDocumentHighlightProvider(selector, {
      async provideDocumentHighlights(doc, pos) {
        const res = await client.request("textDocument/documentHighlight", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos)
        });
        return (res || []).map((h) => new vscode.DocumentHighlight(toVsRange(h.range)));
      }
    }),
    vscode.languages.registerRenameProvider(selector, {
      async prepareRename(doc, pos) {
        const res = await client.request("textDocument/prepareRename", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos)
        });
        if (!res) throw new Error("Cannot rename this symbol");
        return toVsRange(res.range || res);
      },
      async provideRenameEdits(doc, pos, newName) {
        const res = await client.request("textDocument/rename", {
          textDocument: { uri: doc.uri.toString() },
          position: toLspPos(pos),
          newName
        });
        if (!res || !res.changes) return null;
        const edit = new vscode.WorkspaceEdit();
        for (const [uriStr, edits] of Object.entries(res.changes)) {
          const uri = vscode.Uri.parse(uriStr);
          for (const e of edits) {
            edit.replace(uri, toVsRange(e.range), e.newText);
          }
        }
        return edit;
      }
    }),
    vscode.languages.registerDocumentSymbolProvider(selector, {
      async provideDocumentSymbols(doc) {
        const res = await client.request("textDocument/documentSymbol", {
          textDocument: { uri: doc.uri.toString() }
        });
        const convert = (s) => {
          const sym = new vscode.DocumentSymbol(
            s.name,
            s.detail || "",
            mapSymbolKind(s.kind),
            toVsRange(s.range),
            toVsRange(s.selectionRange || s.range)
          );
          if (s.children) sym.children = s.children.map(convert);
          return sym;
        };
        return (res || []).map(convert);
      }
    }),
    vscode.languages.registerWorkspaceSymbolProvider({
      async provideWorkspaceSymbols(query) {
        const res = await client.request("workspace/symbol", { query });
        return (res || []).map(
          (s) => new vscode.SymbolInformation(s.name, mapSymbolKind(s.kind), s.containerName || "", toVsLocation(s.location))
        );
      }
    }),
    vscode.languages.registerDocumentSemanticTokensProvider(
      selector,
      {
        async provideDocumentSemanticTokens(doc) {
          if (!vscode.workspace.getConfiguration("cplus").get("semanticHighlighting.enable", true)) {
            return new vscode.SemanticTokens(new Uint32Array(0));
          }
          const res = await client.request("textDocument/semanticTokens/full", {
            textDocument: { uri: doc.uri.toString() }
          });
          return new vscode.SemanticTokens(new Uint32Array((res && res.data) || []));
        }
      },
      SEMANTIC_LEGEND
    ),
    vscode.languages.registerInlayHintsProvider(selector, {
      async provideInlayHints(doc, range) {
        if (!vscode.workspace.getConfiguration("cplus").get("inlayHints.enable", true)) {
          return [];
        }
        const res = await client.request("textDocument/inlayHint", {
          textDocument: { uri: doc.uri.toString() },
          range: toLspRange(range)
        });
        return (res || []).map((h) => {
          const hint = new vscode.InlayHint(
            toVsPos(h.position),
            h.label,
            h.kind === 1 ? vscode.InlayHintKind.Type : vscode.InlayHintKind.Parameter
          );
          hint.paddingRight = !!h.paddingRight;
          hint.paddingLeft = !!h.paddingLeft;
          return hint;
        });
      }
    }),
    vscode.languages.registerFoldingRangeProvider(selector, {
      async provideFoldingRanges(doc) {
        const res = await client.request("textDocument/foldingRange", {
          textDocument: { uri: doc.uri.toString() }
        });
        return (res || []).map((f) => new vscode.FoldingRange(f.startLine, f.endLine));
      }
    }),
    vscode.languages.registerCodeActionsProvider(selector, {
      async provideCodeActions(doc, range, ctx) {
        const res = await client.request("textDocument/codeAction", {
          textDocument: { uri: doc.uri.toString() },
          range: toLspRange(range),
          context: {
            diagnostics: (ctx.diagnostics || []).map((d) => ({
              range: toLspRange(d.range),
              message: d.message,
              source: d.source
            }))
          }
        });
        return (res || []).map((a) => {
          const action = new vscode.CodeAction(a.title, vscode.CodeActionKind.QuickFix);
          if (a.edit && a.edit.changes) {
            action.edit = new vscode.WorkspaceEdit();
            for (const [uriStr, edits] of Object.entries(a.edit.changes)) {
              const uri = vscode.Uri.parse(uriStr);
              for (const e of edits) {
                action.edit.replace(uri, toVsRange(e.range), e.newText);
              }
            }
          }
          return action;
        });
      }
    }),
    vscode.languages.registerDocumentFormattingEditProvider(selector, {
      async provideDocumentFormattingEdits(doc) {
        if (!vscode.workspace.getConfiguration("cplus").get("format.enable", true)) return [];
        const res = await client.request("textDocument/formatting", {
          textDocument: { uri: doc.uri.toString() },
          options: { tabSize: 4, insertSpaces: true }
        });
        return (res || []).map((e) => vscode.TextEdit.replace(toVsRange(e.range), e.newText));
      }
    }),
    vscode.languages.registerDocumentRangeFormattingEditProvider(selector, {
      async provideDocumentRangeFormattingEdits(doc, range) {
        if (!vscode.workspace.getConfiguration("cplus").get("format.enable", true)) return [];
        const res = await client.request("textDocument/rangeFormatting", {
          textDocument: { uri: doc.uri.toString() },
          range: toLspRange(range),
          options: { tabSize: 4, insertSpaces: true }
        });
        return (res || []).map((e) => vscode.TextEdit.replace(toVsRange(e.range), e.newText));
      }
    }),
    vscode.languages.registerDocumentLinkProvider(selector, {
      async provideDocumentLinks(doc) {
        const res = await client.request("textDocument/documentLink", {
          textDocument: { uri: doc.uri.toString() }
        });
        return (res || []).map(
          (l) => new vscode.DocumentLink(toVsRange(l.range), l.target ? vscode.Uri.parse(l.target) : undefined)
        );
      }
    })
  );

  return {
    deactivate: () => client.stop()
  };
}

function deactivate() {}

module.exports = { activate, deactivate };
