const vscode = require("vscode");
const { execFile } = require("child_process");
const fs = require("fs");
const path = require("path");

const CPLUS_KEYWORDS = [
  "namespace", "using", "template", "requires", "concept",
  "friend", "public", "protected", "private",
  "constexpr", "constinit", "consteval", "static_assert",
  "enum", "struct", "class", "auto", "typename", "nullptr",
  "__CPLUS__"
];

const HOVER_DOCS = {
  "@embed": "**`@embed Base;`** — Embeds `Base` contiguously at offset 0 in top-to-bottom order, promotes fields, grants `friend` access to `protected:` members, and enables `Outer* -> Base*` upcasting.",
  "__CPLUS__": "**`__CPLUS__`** (`202612L`) — Predefined macro enabled in `clang+`, `c+`, and `clang++ -fcplus`.",
  "concept": "**`concept`** — Compile-time constraint predicate for `template<...>` and `requires` clauses.",
  "requires": "**`requires`** — Constrains a `template<...>` struct or struct-bound function.",
  "consteval": "**`consteval`** — Immediate function; must evaluate at compile time.",
  "constinit": "**`constinit`** — Requires static/thread-local constant initialization.",
  "constexpr": "**`constexpr`** — Compile-time constant expression or function."
};

function indexSymbolsFromText(text, uri) {
  const symbols = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let m;
    if ((m = line.match(/^\s*(?:template\s*<[^>]+>\s*)?(?:struct|class)\s+([A-Za-z_][A-Za-z0-9_]*)\b/))) {
      symbols.push({
        name: m[1],
        kind: vscode.SymbolKind.Struct,
        detail: line.trim(),
        uri,
        line: i,
        col: line.indexOf(m[1])
      });
    } else if ((m = line.match(/^\s*enum\s+(?:struct|class)\s+([A-Za-z_][A-Za-z0-9_]*)\b/))) {
      symbols.push({
        name: m[1],
        kind: vscode.SymbolKind.Enum,
        detail: line.trim(),
        uri,
        line: i,
        col: line.indexOf(m[1])
      });
    } else if ((m = line.match(/^\s*namespace\s+([A-Za-z_][A-Za-z0-9_]*)\b/))) {
      symbols.push({
        name: m[1],
        kind: vscode.SymbolKind.Namespace,
        detail: line.trim(),
        uri,
        line: i,
        col: line.indexOf(m[1])
      });
    } else if ((m = line.match(/^\s*concept\s+([A-Za-z_][A-Za-z0-9_]*)\b/))) {
      symbols.push({
        name: m[1],
        kind: vscode.SymbolKind.Interface,
        detail: line.trim(),
        uri,
        line: i,
        col: line.indexOf(m[1])
      });
    } else if ((m = line.match(/^\s*(?:friend\s+|constexpr\s+|consteval\s+|static\s+|inline\s+)*[A-Za-z_][A-Za-z0-9_:<>*&\s]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*(?:;|{)/))) {
      if (m[1] !== "if" && m[1] !== "for" && m[1] !== "while" && m[1] !== "switch") {
        symbols.push({
          name: m[1],
          kind: vscode.SymbolKind.Function,
          detail: line.trim().replace(/\s*\{$/, ""),
          params: m[2].split(",").map((p) => p.trim()).filter(Boolean),
          uri,
          line: i,
          col: line.indexOf(m[1])
        });
      }
    }
  }
  return symbols;
}

function collectProjectSymbols(document) {
  const all = indexSymbolsFromText(document.getText(), document.uri);
  const dir = path.dirname(document.fileName);
  const incRe = /^\s*#\s*include\s*"([^"]+)"/gm;
  let m;
  while ((m = incRe.exec(document.getText())) !== null) {
    const incPath = path.resolve(dir, m[1]);
    if (fs.existsSync(incPath)) {
      try {
        const content = fs.readFileSync(incPath, "utf8");
        all.push(...indexSymbolsFromText(content, vscode.Uri.file(incPath)));
      } catch (_) {}
    }
  }
  return all;
}

function runDiagnostics(doc, collection) {
  if (doc.languageId !== "cplus" || doc.isUntitled) return;
  const cfg = vscode.workspace.getConfiguration("cplus");
  if (!cfg.get("diagnostics.enable", true)) {
    collection.delete(doc.uri);
    return;
  }
  const compiler = cfg.get("compilerPath", "/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+");
  execFile(compiler, ["-fsyntax-only", doc.fileName], (_err, _stdout, stderr) => {
    const diags = [];
    const text = stderr || "";
    const re = /^(.+?):(\d+):(\d+):\s+(error|warning|note):\s+(.*)$/gm;
    let m;
    while ((m = re.exec(text)) !== null) {
      if (m[1] !== doc.fileName) continue;
      const line = Math.max(0, parseInt(m[2], 10) - 1);
      const col = Math.max(0, parseInt(m[3], 10) - 1);
      const sev = m[4] === "error"
        ? vscode.DiagnosticSeverity.Error
        : m[4] === "warning"
          ? vscode.DiagnosticSeverity.Warning
          : vscode.DiagnosticSeverity.Information;
      const range = new vscode.Range(line, col, line, col + 1);
      diags.push(new vscode.Diagnostic(range, m[5], sev));
    }
    collection.set(doc.uri, diags);
  });
}

function parseClangCompletions(stdout) {
  const items = [];
  const seen = new Set();
  for (const line of stdout.split(/\r?\n/)) {
    if (!line.startsWith("COMPLETION: ")) continue;
    const rest = line.slice("COMPLETION: ".length);
    const sep = rest.indexOf(" : ");
    const label = (sep >= 0 ? rest.slice(0, sep) : rest).trim();
    if (!label || label === "Pattern" || seen.has(label)) continue;
    seen.add(label);

    const sig = sep >= 0 ? rest.slice(sep + 3) : "";
    let detail = "";
    const retMatch = sig.match(/^\[#([^#]+)#\]/);
    if (retMatch) detail = retMatch[1].trim();

    let kind = vscode.CompletionItemKind.Text;
    if (sig.includes("(")) kind = vscode.CompletionItemKind.Function;
    else if (detail) kind = vscode.CompletionItemKind.Variable;
    else if (label.startsWith("@")) kind = vscode.CompletionItemKind.Keyword;

    const item = new vscode.CompletionItem(label, kind);
    if (detail) item.detail = detail;

    if (sig) {
      let clean = sig.replace(/\[#[^#]*#\]/g, "").replace(/\{#[^#]*#\}/g, "");
      let idx = 1;
      clean = clean.replace(/<#([^#]+)#>/g, (_, arg) => `\${${idx++}:${arg}}`);
      if (clean && clean !== label) {
        item.insertText = new vscode.SnippetString(clean);
      }
    }
    items.push(item);
  }
  return items;
}

function getClangCompletions(document, position) {
  return new Promise((resolve) => {
    const cfg = vscode.workspace.getConfiguration("cplus");
    const compiler = cfg.get("compilerPath", "/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+");
    const dir = document.isUntitled ? process.cwd() : path.dirname(document.fileName);
    const args = [
      "-fsyntax-only",
      "-I", dir,
      "-Xclang", `-code-completion-at=-:${position.line + 1}:${position.character + 1}`,
      "-x", "c++", "-std=c++20", "-fcplus", "-D__CPLUS__=202612L", "-"
    ];
    const child = execFile(compiler, args, { maxBuffer: 4 * 1024 * 1024 }, (_err, stdout) => {
      resolve(stdout ? parseClangCompletions(stdout) : []);
    });
    if (child.stdin) {
      child.stdin.write(document.getText());
      child.stdin.end();
    }
  });
}

function activate(context) {
  const diags = vscode.languages.createDiagnosticCollection("cplus");
  context.subscriptions.push(diags);

  const completionProvider = vscode.languages.registerCompletionItemProvider(
    "cplus",
    {
      async provideCompletionItems(document, position) {
        const items = await getClangCompletions(document, position);
        const linePrefix = document.lineAt(position.line).text.slice(0, position.character);
        if (/(?:->|\.|::)\s*[A-Za-z0-9_]*$/.test(linePrefix)) {
          return items;
        }
        const seen = new Set(items.map((i) => i.label));

        if (!seen.has("@embed")) {
          const embedItem = new vscode.CompletionItem("@embed", vscode.CompletionItemKind.Keyword);
          embedItem.insertText = new vscode.SnippetString("@embed ${1:Base};");
          embedItem.detail = "C+ @embed composition";
          items.push(embedItem);
          seen.add("@embed");
        }

        for (const kw of CPLUS_KEYWORDS) {
          if (!seen.has(kw)) {
            items.push(new vscode.CompletionItem(kw, vscode.CompletionItemKind.Keyword));
            seen.add(kw);
          }
        }

        for (const sym of collectProjectSymbols(document)) {
          if (!seen.has(sym.name)) {
            seen.add(sym.name);
            const item = new vscode.CompletionItem(
              sym.name,
              sym.kind === vscode.SymbolKind.Function
                ? vscode.CompletionItemKind.Function
                : sym.kind === vscode.SymbolKind.Struct
                  ? vscode.CompletionItemKind.Struct
                  : vscode.CompletionItemKind.Reference
            );
            item.detail = sym.detail;
            items.push(item);
          }
        }
        return items;
      }
    },
    "@", ":", ".", ">"
  );

  const hoverProvider = vscode.languages.registerHoverProvider("cplus", {
    provideHover(document, position) {
      const range = document.getWordRangeAtPosition(position, /@?[A-Za-z_][A-Za-z0-9_]*/);
      if (!range) return null;
      const word = document.getText(range);
      if (HOVER_DOCS[word]) {
        return new vscode.Hover(new vscode.MarkdownString(HOVER_DOCS[word]), range);
      }
      const sym = collectProjectSymbols(document).find((s) => s.name === word);
      if (sym) {
        return new vscode.Hover(new vscode.MarkdownString("```cplus\n" + sym.detail + "\n```"), range);
      }
      return null;
    }
  });

  const symbolProvider = vscode.languages.registerDocumentSymbolProvider("cplus", {
    provideDocumentSymbols(document) {
      return indexSymbolsFromText(document.getText(), document.uri).map((s) => {
        const pos = new vscode.Position(s.line, Math.max(0, s.col));
        const range = new vscode.Range(pos, pos);
        return new vscode.DocumentSymbol(s.name, s.detail, s.kind, range, range);
      });
    }
  });

  const defProvider = vscode.languages.registerDefinitionProvider("cplus", {
    provideDefinition(document, position) {
      const range = document.getWordRangeAtPosition(position, /[A-Za-z_][A-Za-z0-9_]*/);
      if (!range) return null;
      const word = document.getText(range);
      const sym = collectProjectSymbols(document).find((s) => s.name === word);
      if (!sym) return null;
      return new vscode.Location(sym.uri, new vscode.Position(sym.line, Math.max(0, sym.col)));
    }
  });

  const sigProvider = vscode.languages.registerSignatureHelpProvider(
    "cplus",
    {
      provideSignatureHelp(document, position) {
        const lineText = document.lineAt(position.line).text.slice(0, position.character);
        const m = lineText.match(/([A-Za-z_][A-Za-z0-9_]*)\s*\(([^()]*)$/);
        if (!m) return null;
        const sym = collectProjectSymbols(document).find(
          (s) => s.name === m[1] && s.kind === vscode.SymbolKind.Function
        );
        if (!sym) return null;
        const help = new vscode.SignatureHelp();
        const sig = new vscode.SignatureInformation(sym.detail);
        sig.parameters = (sym.params || []).map((p) => new vscode.ParameterInformation(p));
        help.signatures = [sig];
        help.activeSignature = 0;
        help.activeParameter = Math.max(0, (m[2].match(/,/g) || []).length);
        return help;
      }
    },
    "(", ","
  );

  const fmtProvider = vscode.languages.registerDocumentFormattingEditProvider("cplus", {
    provideDocumentFormattingEdits(document) {
      return new Promise((resolve) => {
        execFile("clang-format", ["--assume-filename=file.cpp"], { input: document.getText() }, (err, stdout) => {
          if (err || !stdout) return resolve([]);
          const full = new vscode.Range(
            document.positionAt(0),
            document.positionAt(document.getText().length)
          );
          resolve([vscode.TextEdit.replace(full, stdout)]);
        });
      });
    }
  });

  context.subscriptions.push(
    completionProvider,
    hoverProvider,
    symbolProvider,
    defProvider,
    sigProvider,
    fmtProvider,
    vscode.workspace.onDidOpenTextDocument((d) => runDiagnostics(d, diags)),
    vscode.workspace.onDidSaveTextDocument((d) => runDiagnostics(d, diags))
  );

  for (const d of vscode.workspace.textDocuments) {
    runDiagnostics(d, diags);
  }
}

function deactivate() {}

module.exports = { activate, deactivate };
