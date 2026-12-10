const vscode = require("vscode");
const { execFile } = require("child_process");

const CPLUS_KEYWORDS = [
  "namespace", "using", "template", "requires", "concept",
  "friend", "public", "protected", "private",
  "constexpr", "constinit", "consteval", "static_assert",
  "enum", "struct", "class", "auto", "typename", "nullptr",
  "__CPLUS__"
];

const HOVER_DOCS = {
  "@embed": "**`@embed Base;`** — Embeds `Base` contiguously at offset 0 in top-to-bottom order, promotes fields, grants `friend` access to `protected:` members, and enables `Derived* -> Base*` upcasting.",
  "__CPLUS__": "**`__CPLUS__`** (`202612L`) — Predefined macro enabled in `clang+`, `c+`, and `clang++ -fcplus`.",
  "concept": "**`concept`** — Compile-time constraint predicate for `template<...>` and `requires` clauses.",
  "requires": "**`requires`** — Constrains a `template<...>` struct or struct-bound function.",
  "consteval": "**`consteval`** — Immediate function; must evaluate at compile time.",
  "constinit": "**`constinit`** — Requires static/thread-local constant initialization.",
  "constexpr": "**`constexpr`** — Compile-time constant expression or function."
};

function runDiagnostics(doc, collection) {
  if (doc.languageId !== "cplus" || doc.isUntitled) return;
  const cfg = vscode.workspace.getConfiguration("cplus");
  if (!cfg.get("diagnostics.enable", true)) {
    collection.delete(doc.uri);
    return;
  }
  const compiler = cfg.get("compilerPath", "/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+");
  execFile(compiler, ["-fsyntax-only", doc.fileName], (err, _stdout, stderr) => {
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

function activate(context) {
  const diags = vscode.languages.createDiagnosticCollection("cplus");
  context.subscriptions.push(diags);

  const completionProvider = vscode.languages.registerCompletionItemProvider(
    "cplus",
    {
      provideCompletionItems(document, position) {
        const items = [];
        const embedItem = new vscode.CompletionItem("@embed", vscode.CompletionItemKind.Keyword);
        embedItem.insertText = new vscode.SnippetString("@embed ${1:Base};");
        embedItem.detail = "C+ @embed composition";
        items.push(embedItem);

        for (const kw of CPLUS_KEYWORDS) {
          const item = new vscode.CompletionItem(kw, vscode.CompletionItemKind.Keyword);
          items.push(item);
        }

        const seen = new Set(CPLUS_KEYWORDS);
        const text = document.getText();
        const idRe = /\b([A-Za-z_][A-Za-z0-9_]{2,})\b/g;
        let m;
        while ((m = idRe.exec(text)) !== null) {
          if (!seen.has(m[1])) {
            seen.add(m[1]);
            items.push(new vscode.CompletionItem(m[1], vscode.CompletionItemKind.Text));
          }
        }
        return items;
      }
    },
    "@"
  );

  const hoverProvider = vscode.languages.registerHoverProvider("cplus", {
    provideHover(document, position) {
      const range = document.getWordRangeAtPosition(position, /@?[A-Za-z_][A-Za-z0-9_]*/);
      if (!range) return null;
      const word = document.getText(range);
      if (HOVER_DOCS[word]) {
        return new vscode.Hover(new vscode.MarkdownString(HOVER_DOCS[word]), range);
      }
      return null;
    }
  });

  context.subscriptions.push(
    completionProvider,
    hoverProvider,
    vscode.workspace.onDidOpenTextDocument((d) => runDiagnostics(d, diags)),
    vscode.workspace.onDidSaveTextDocument((d) => runDiagnostics(d, diags))
  );

  for (const d of vscode.workspace.textDocuments) {
    runDiagnostics(d, diags);
  }
}

function deactivate() {}

module.exports = { activate, deactivate };
