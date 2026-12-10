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

const STD_HEADERS = [
  "stdio.h", "stdlib.h", "stdint.h", "stddef.h", "stdbool.h",
  "string.h", "math.h", "limits.h", "float.h", "errno.h",
  "ctype.h", "time.h", "assert.h", "inttypes.h", "unistd.h",
  "fcntl.h", "pthread.h"
];

const HOVER_DOCS = {
  "@embed": "**`@embed Base;`** — Embeds `Base` contiguously at offset 0 in top-to-bottom order, promotes fields, grants `friend` access to `protected:` members, and enables `Outer* -> Base*` upcasting.",
  "__CPLUS__": "**`__CPLUS__`** (`202612L`) — Predefined macro enabled in `clang+`, `c+`, and `clang++ -fcplus`.",
  "concept": "**`concept`** — Compile-time constraint predicate for `template<...>` and `requires` clauses.",
  "requires": "**`requires`** — Constrains a `template<...>` struct or struct-bound function.",
  "consteval": "**`consteval`** — Immediate function; must evaluate at compile time.",
  "constinit": "**`constinit`** — Requires static/thread-local constant initialization.",
  "constexpr": "**`constexpr`** — Compile-time constant expression or function.",
  "namespace": "**`namespace`** — Lexical scope container (`ns::sym`), without ADL or function overloading.",
  "using": "**`using`** — Imports a symbol (`using ns::fn;`) or namespace (`using namespace ns;`) into the current lexical scope.",
  "template": "**`template<...>`** — Generic struct or struct-bound function (`linkonce_odr` COMDAT). Standalone function templates are forbidden.",
  "typename": "**`typename`** — Declares a type template parameter.",
  "friend": "**`friend`** — Grants a free function or function template access to `private:` members and `@embed` `protected:` members.",
  "public": "**`public:`** — Members are accessible from any scope.",
  "protected": "**`protected:`** — Members are accessible to own `friend` functions and outer `@embed` `friend` functions.",
  "private": "**`private:`** — Members are accessible only to `friend` functions declared inside this `struct`.",
  "static_assert": "**`static_assert(expr, msg)`** — Compile-time assertion checked during compilation.",
  "enum": "**`enum struct` / `enum class`** — Strongly-typed scoped enum with explicit underlying type and no implicit integer conversion.",
  "struct": "**`struct`** — Data-only aggregate/composition type (supports `@embed`, `public:`/`protected:`/`private:`, `friend`; no member functions or vtables).",
  "auto": "**`auto`** — Type deduction for variables, range-based `for` over stack arrays, and structured bindings (`auto [a, b] = ...`).",
  "nullptr": "**`nullptr`** — Type-safe null pointer literal."
};

function indexSymbolsFromText(text, uri) {
  const symbols = [];
  const scopes = new Map();
  const structs = new Map();
  const lines = text.split(/\r?\n/);

  const addScopeMember = (scopeName, member) => {
    if (!scopes.has(scopeName)) scopes.set(scopeName, []);
    scopes.get(scopeName).push(member);
  };

  let curScope = null;
  let curStruct = null;
  let curAccess = "public";
  let pendingScope = null;
  let pendingStruct = null;
  let pendingAccess = "public";
  let scopeDepth = 0;

  const getDocAbove = (idx) => {
    const out = [];
    for (let j = idx - 1; j >= 0 && out.length < 6; j--) {
      const t = lines[j].trim();
      if (t.startsWith("//")) {
        out.unshift(t.replace(/^\/\/\/?\s?/, ""));
      } else if (t.startsWith("/*") || t.startsWith("*") || t.endsWith("*/")) {
        out.unshift(t.replace(/^\/\*+\s?|\*+\/$/g, "").replace(/^\*\s?/, ""));
      } else if (t.startsWith("template") || t.startsWith("requires")) {
        continue;
      } else {
        break;
      }
    }
    return out.filter(Boolean).join("\n");
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let m;

    if (pendingStruct && line.includes("{")) {
      curStruct = pendingStruct;
      curAccess = pendingAccess;
      pendingStruct = null;
      curScope = null;
      scopeDepth = 1;
      continue;
    }
    if (pendingScope && line.includes("{")) {
      curScope = pendingScope;
      pendingScope = null;
      curStruct = null;
      scopeDepth = 1;
      continue;
    }

    if ((m = line.match(/^\s*namespace\s+([A-Za-z_][A-Za-z0-9_]*)\s*(\{?)/))) {
      symbols.push({ name: m[1], kind: vscode.SymbolKind.Namespace, detail: line.trim(), uri, line: i, col: line.indexOf(m[1]) });
      if (m[2] === "{") {
        curScope = m[1];
        curStruct = null;
        scopeDepth = 1;
      } else {
        pendingScope = m[1];
      }
      continue;
    }
    if ((m = line.match(/^\s*enum\s+(?:struct|class)\s+([A-Za-z_][A-Za-z0-9_]*)[^{;]*(?:\{(.*))?$/))) {
      const enumName = m[1];
      symbols.push({ name: enumName, kind: vscode.SymbolKind.Enum, detail: line.trim(), uri, line: i, col: line.indexOf(enumName) });
      if (line.includes("{")) {
        const body = m[2] || "";
        for (const item of body.split(",")) {
          const em = item.trim().match(/^([A-Za-z_][A-Za-z0-9_]*)/);
          if (em) addScopeMember(enumName, { name: em[1], kind: vscode.CompletionItemKind.EnumMember, detail: enumName });
        }
        if (!line.includes("}")) {
          curScope = enumName;
          curStruct = null;
          scopeDepth = 1;
        }
      } else if (!line.includes(";")) {
        pendingScope = enumName;
      }
      continue;
    }

    if ((m = line.match(/^\s*(?:template\s*<[^>]+>\s*)?(struct|class)\s+([A-Za-z_][A-Za-z0-9_]*)\b/))) {
      const sKind = m[1];
      const sName = m[2];
      const defAccess = sKind === "class" ? "private" : "public";
      symbols.push({ name: sName, kind: vscode.SymbolKind.Struct, detail: line.trim(), uri, line: i, col: line.indexOf(sName) });
      if (!structs.has(sName)) structs.set(sName, { fields: [], embeds: [], friends: new Set() });
      if (line.includes("{") && !line.includes("}")) {
        curStruct = sName;
        curAccess = defAccess;
        curScope = null;
        scopeDepth = 1;
      } else if (!line.includes("{") && !line.includes(";")) {
        pendingStruct = sName;
        pendingAccess = defAccess;
      }
      continue;
    }

    if (curStruct) {
      for (const ch of line) {
        if (ch === "{") scopeDepth++;
        else if (ch === "}") scopeDepth--;
      }
      if (scopeDepth <= 0) {
        curStruct = null;
        scopeDepth = 0;
        continue;
      }
      const am = line.match(/^\s*(public|protected|private)\s*:/);
      if (am) {
        curAccess = am[1];
        continue;
      }
      const em = line.match(/^\s*@embed\s+([A-Za-z_][A-Za-z0-9_]*)\s*;/);
      if (em) {
        structs.get(curStruct).embeds.push(em[1]);
        continue;
      }
      if (/\bfriend\b/.test(line)) {
        const frm = line.match(/\bfriend\b[^(]*?\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>)?\s*\(/);
        if (frm) structs.get(curStruct).friends.add(frm[1]);
        continue;
      }
      const fm = line.match(/^\s*([A-Za-z_][A-Za-z0-9_:<>*&\s]+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*;/);
      if (fm) {
        structs.get(curStruct).fields.push({ name: fm[2], type: fm[1].trim(), access: curAccess });
      }
      continue;
    }

    if (curScope) {
      for (const ch of line) {
        if (ch === "{") scopeDepth++;
        else if (ch === "}") scopeDepth--;
      }
      if (scopeDepth <= 0) {
        curScope = null;
        scopeDepth = 0;
        continue;
      }
    }

    if ((m = line.match(/^\s*concept\s+([A-Za-z_][A-Za-z0-9_]*)\b/))) {
      symbols.push({ name: m[1], kind: vscode.SymbolKind.Interface, detail: line.trim(), uri, line: i, col: line.indexOf(m[1]) });
    } else if ((m = line.match(/^\s*(?:friend\s+|constexpr\s+|consteval\s+|static\s+|inline\s+)*[A-Za-z_][A-Za-z0-9_:<>*&\s]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*(?:;|{)/))) {
      if (m[1] !== "if" && m[1] !== "for" && m[1] !== "while" && m[1] !== "switch") {
        const sym = {
          name: m[1],
          kind: vscode.SymbolKind.Function,
          detail: line.trim().replace(/\s*\{$/, ""),
          doc: getDocAbove(i),
          params: m[2].split(",").map((p) => p.trim()).filter(Boolean),
          uri,
          line: i,
          col: line.indexOf(m[1])
        };
        symbols.push(sym);
        if (curScope) {
          addScopeMember(curScope, { name: sym.name, kind: vscode.CompletionItemKind.Function, detail: sym.detail, params: sym.params });
        }
      }
    } else if (curScope) {
      const em = line.trim().match(/^([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|,|$)/);
      if (em) addScopeMember(curScope, { name: em[1], kind: vscode.CompletionItemKind.EnumMember, detail: curScope });
    }
  }
  return { symbols, scopes, structs };
}

function collectProjectData(document) {
  const res = indexSymbolsFromText(document.getText(), document.uri);
  const allSymbols = [...res.symbols];
  const allScopes = new Map(res.scopes);
  const allStructs = new Map(res.structs);
  const dir = document.isUntitled ? process.cwd() : path.dirname(document.fileName);
  const incRe = /^\s*#\s*include\s*"([^"]+)"/gm;
  let m;
  while ((m = incRe.exec(document.getText())) !== null) {
    const incPath = path.resolve(dir, m[1]);
    if (fs.existsSync(incPath)) {
      try {
        const content = fs.readFileSync(incPath, "utf8");
        const inc = indexSymbolsFromText(content, vscode.Uri.file(incPath));
        allSymbols.push(...inc.symbols);
        for (const [k, v] of inc.scopes.entries()) {
          if (!allScopes.has(k)) allScopes.set(k, []);
          allScopes.get(k).push(...v);
        }
        for (const [k, v] of inc.structs.entries()) {
          if (!allStructs.has(k)) allStructs.set(k, v);
        }
      } catch (_) {}
    }
  }
  return { symbols: allSymbols, scopes: allScopes, structs: allStructs };
}

function getStructFields(structName, structs, curFn, isOuterFriend = false, visited = new Set()) {
  if (!structName || visited.has(structName) || !structs.has(structName)) return [];
  const isBase = visited.size > 0;
  visited.add(structName);
  const info = structs.get(structName);
  const isOwnFriend = Boolean(curFn && info.friends.has(curFn));
  const out = info.fields.filter((f) => {
    if (f.access === "public") return true;
    if (f.access === "protected") return isOwnFriend || (isBase && isOuterFriend);
    return isOwnFriend;
  }).map((f) => ({ ...f, owner: structName, viaEmbed: isBase }));
  for (const base of info.embeds) {
    out.push(...getStructFields(base, structs, curFn, isOuterFriend || isOwnFriend, visited));
  }
  return out;
}

function findEnclosingFunction(document, position) {
  for (let i = position.line; i >= 0; i--) {
    const line = document.lineAt(i).text;
    const m = line.match(/^\s*(?:constexpr\s+|consteval\s+|static\s+|inline\s+)*[A-Za-z_][A-Za-z0-9_:<>*&\s]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?:\{|$)/);
    if (m && m[1] !== "if" && m[1] !== "for" && m[1] !== "while" && m[1] !== "switch") {
      return m[1];
    }
  }
  return null;
}

function findVarType(document, position, varName) {
  const textBefore = document.getText(new vscode.Range(new vscode.Position(0, 0), position));
  const re = new RegExp(`(?:const\\s+)?(?:struct\\s+)?([A-Za-z_][A-Za-z0-9_]*)(?:\\s*<[^>]*>)?\\s*[*&]*\\s+\\b${varName}\\b`, "g");
  let last = null;
  let m;
  while ((m = re.exec(textBefore)) !== null) {
    last = m[1];
  }
  return last;
}

const FORBIDDEN_CXX = new Set([
  "virtual", "this", "delete", "dynamic_cast", "typeid", "try", "catch", "throw"
]);

const DOC_TAGS = [
  { tag: "@brief", doc: "Short summary of the declaration." },
  { tag: "@param", doc: "Documents a function parameter (`@param name description`)." },
  { tag: "@tparam", doc: "Documents a template parameter (`@tparam T description`)." },
  { tag: "@return", doc: "Documents the return value." },
  { tag: "@note", doc: "Adds an informational note." },
  { tag: "@warning", doc: "Highlights a usage warning." },
  { tag: "@deprecated", doc: "Marks the symbol as deprecated." },
  { tag: "@see", doc: "Cross-references another symbol." }
];

function formatDocComment(doc) {
  if (!doc) return "";
  return doc
    .split("\n")
    .map((line) => line
      .replace(/^@(param|tparam)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(.*)$/, "- **@$1** `$2` — $3")
      .replace(/^@(brief)\s+(.*)$/, "$2")
      .replace(/^@(return|returns|note|warning|deprecated|see)\s+(.*)$/, "- **@$1:** $2")
    )
    .join("\n");
}

function parseClangCompletions(stdout) {
  const items = [];
  const seen = new Set();
  for (const line of stdout.split(/\r?\n/)) {
    if (!line.startsWith("COMPLETION: ")) continue;
    const rest = line.slice("COMPLETION: ".length);
    const sep = rest.indexOf(" : ");
    const label = (sep >= 0 ? rest.slice(0, sep) : rest).trim();
    if (!label || label === "Pattern" || FORBIDDEN_CXX.has(label) || seen.has(label)) continue;
    if ((label.startsWith("__") && label !== "__CPLUS__") || label.startsWith("operator")) continue;
    if (!/^@?[A-Za-z_][A-Za-z0-9_]*$/.test(label)) continue;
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
      const cleanSig = sig.replace(/\[#([^#]+)#\]/g, "$1 ").replace(/<#([^#]+)#>/g, "$1").replace(/\{#[^#]*#\}/g, "").trim();
      if (cleanSig && cleanSig !== label) {
        item.documentation = new vscode.MarkdownString("```cplus\n" + cleanSig + "\n```");
      }
    }
    item.insertText = label;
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
      "-Xclang", `-code-completion-at=<stdin>:${position.line + 1}:${position.character + 1}`,
      "-x", "c+", "-"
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

function runDiagnostics(doc, collection) {
  if (doc.languageId !== "cplus" || doc.isUntitled) return;
  const cfg = vscode.workspace.getConfiguration("cplus");
  if (!cfg.get("diagnostics.enable", true)) {
    collection.delete(doc.uri);
    return;
  }
  const compiler = cfg.get("compilerPath", "/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+");
  const dir = path.dirname(doc.fileName);
  const args = ["-fsyntax-only", "-I", dir, "-x", "c+", "-"];
  const child = execFile(compiler, args, (_err, _stdout, stderr) => {
    const diags = [];
    const text = stderr || "";
    const re = /^<stdin>:(\d+):(\d+):\s+(error|warning|note):\s+(.*)$/gm;
    let m;
    while ((m = re.exec(text)) !== null) {
      const line = Math.max(0, parseInt(m[1], 10) - 1);
      const col = Math.max(0, parseInt(m[2], 10) - 1);
      const sev = m[3] === "error"
        ? vscode.DiagnosticSeverity.Error
        : m[3] === "warning"
          ? vscode.DiagnosticSeverity.Warning
          : vscode.DiagnosticSeverity.Information;
      const range = new vscode.Range(line, col, line, col + 1);
      diags.push(new vscode.Diagnostic(range, m[4], sev));
    }
    collection.set(doc.uri, diags);
  });
  if (child.stdin) {
    child.stdin.write(doc.getText());
    child.stdin.end();
  }
}

function activate(context) {
  const diags = vscode.languages.createDiagnosticCollection("cplus");
  context.subscriptions.push(diags);

  const completionProvider = vscode.languages.registerCompletionItemProvider(
    "cplus",
    {
      async provideCompletionItems(document, position) {
        const linePrefix = document.lineAt(position.line).text.slice(0, position.character);

        // Inside // or /* ... */ comments: only suggest @doc tags when typing @
        const inLineComment = /\/\/.*$/.test(linePrefix);
        const textBefore = document.getText(new vscode.Range(new vscode.Position(0, 0), position));
        const inBlockComment = textBefore.lastIndexOf("/*") > textBefore.lastIndexOf("*/");
        if (inLineComment || inBlockComment) {
          const tagMatch = linePrefix.match(/(@[A-Za-z]*)$/);
          if (!tagMatch) return [];
          const tp = tagMatch[1].toLowerCase();
          return DOC_TAGS
            .filter((t) => t.tag.startsWith(tp))
            .map((t) => {
              const item = new vscode.CompletionItem(t.tag, vscode.CompletionItemKind.Keyword);
              item.documentation = new vscode.MarkdownString(t.doc);
              item.insertText = t.tag;
              return item;
            });
        }
        const wordMatch = linePrefix.match(/(@?[A-Za-z_][A-Za-z0-9_]*)$/);
        const prefix = wordMatch ? wordMatch[1] : "";
        const isTriggerOp = /(?:->|\.|::|@)\s*[A-Za-z0-9_]*$/.test(linePrefix);

        // #include "..." or #include <...> completion
        if (/^\s*#\s*include\s*"[^"]*$/.test(linePrefix)) {
          const dir = document.isUntitled ? process.cwd() : path.dirname(document.fileName);
          try {
            return fs.readdirSync(dir)
              .filter((f) => f.endsWith(".h+") || f.endsWith(".h"))
              .sort((a, b) => a.localeCompare(b))
              .map((f) => new vscode.CompletionItem(f, vscode.CompletionItemKind.File));
          } catch (_) {
            return [];
          }
        }
        if (/^\s*#\s*include\s*<[^>]*$/.test(linePrefix)) {
          return STD_HEADERS.map((h) => new vscode.CompletionItem(h, vscode.CompletionItemKind.File));
        }

        // Wait for at least 1 typed character unless triggered by ., ->, ::, or @
        if (!isTriggerOp && prefix.length < 1) {
          return [];
        }

        const items = await getClangCompletions(document, position);
        const seen = new Set(items.map((i) => i.label));

        // Scope-aware :: completion (merge clang+ + indexed namespace/enum members)
        const scopeMatch = linePrefix.match(/([A-Za-z_][A-Za-z0-9_]*)::\s*([A-Za-z0-9_]*)$/);
        if (scopeMatch) {
          const { scopes } = collectProjectData(document);
          for (const mem of scopes.get(scopeMatch[1]) || []) {
            if (!seen.has(mem.name)) {
              seen.add(mem.name);
              const item = new vscode.CompletionItem(mem.name, mem.kind);
              item.detail = mem.detail;
              item.documentation = new vscode.MarkdownString("```cplus\n" + mem.detail + "\n```\n\nMember of `" + scopeMatch[1] + "`");
              item.insertText = mem.name;
              items.push(item);
            }
          }
          const sp = scopeMatch[2].toLowerCase();
          return items
            .filter((i) => !sp || i.label.toLowerCase().startsWith(sp))
            .sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: "base" }));
        }

        // Member access (. or ->): merge clang+ semantic completions + visible struct/@embed fields
        const memMatch = linePrefix.match(/([A-Za-z_][A-Za-z0-9_]*)\s*(?:->|\.)\s*([A-Za-z0-9_]*)$/);
        if (memMatch) {
          const varType = findVarType(document, position, memMatch[1]);
          if (varType) {
            const { structs } = collectProjectData(document);
            const curFn = findEnclosingFunction(document, position);
            for (const f of getStructFields(varType, structs, curFn)) {
              if (!seen.has(f.name)) {
                seen.add(f.name);
                const item = new vscode.CompletionItem(f.name, vscode.CompletionItemKind.Field);
                item.detail = `${f.type} (${f.access})`;
                const origin = f.viaEmbed ? `promoted via \`@embed ${f.owner}\`` : `member of \`${f.owner}\``;
                item.documentation = new vscode.MarkdownString(`\`\`\`cplus\n${f.type} ${f.name};\n\`\`\`\n\n\`${f.access}:\` ${origin}`);
                item.insertText = f.name;
                items.push(item);
              }
            }
          }
          const mp = memMatch[2].toLowerCase();
          return items
            .filter((i) => !mp || i.label.toLowerCase().startsWith(mp))
            .sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: "base" }));
        }

        if (!seen.has("@embed")) {
          const embedItem = new vscode.CompletionItem("@embed", vscode.CompletionItemKind.Keyword);
          embedItem.insertText = "@embed";
          embedItem.detail = "C+ @embed composition";
          embedItem.documentation = new vscode.MarkdownString(HOVER_DOCS["@embed"]);
          items.push(embedItem);
          seen.add("@embed");
        }

        for (const kw of CPLUS_KEYWORDS) {
          if (!seen.has(kw)) {
            const item = new vscode.CompletionItem(kw, vscode.CompletionItemKind.Keyword);
            if (HOVER_DOCS[kw]) {
              item.documentation = new vscode.MarkdownString(HOVER_DOCS[kw]);
            }
            item.insertText = kw;
            items.push(item);
            seen.add(kw);
          }
        }

        const { symbols } = collectProjectData(document);
        for (const sym of symbols) {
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
            if (sym.doc || sym.detail) {
              const md = "```cplus\n" + sym.detail + "\n```" + (sym.doc ? "\n\n" + formatDocComment(sym.doc) : "");
              item.documentation = new vscode.MarkdownString(md);
            }
            item.insertText = sym.name;
            items.push(item);
          }
        }

        const lp = prefix.toLowerCase();
        const filtered = lp
          ? items.filter((i) => i.label.toLowerCase().startsWith(lp))
          : items;
        return filtered.sort((a, b) => {
          const aExact = prefix && a.label.startsWith(prefix) ? 0 : 1;
          const bExact = prefix && b.label.startsWith(prefix) ? 0 : 1;
          if (aExact !== bExact) return aExact - bExact;
          return a.label.localeCompare(b.label, undefined, { sensitivity: "base" });
        });
      }
    },
    "@", ":", ".", ">", "\"", "<"
  );

  const hoverProvider = vscode.languages.registerHoverProvider("cplus", {
    provideHover(document, position) {
      const opRange = document.getWordRangeAtPosition(position, /`=|`/);
      if (opRange) {
        const op = document.getText(opRange);
        const doc = op === "`="
          ? "**`` `= `` (Power Assignment)** — Computes `lhs = lhs ` rhs` (right-associative; signed negative integer exponents truncate toward zero)."
          : "**`` ` `` (Power Operator)** — Right-associative exponentiation, higher precedence than `*` and `/`. Supports integer and floating-point operands.";
        return new vscode.Hover(new vscode.MarkdownString(doc), opRange);
      }

      const range = document.getWordRangeAtPosition(position, /@?[A-Za-z_][A-Za-z0-9_]*/);
      if (!range) return null;
      const word = document.getText(range);

      if (HOVER_DOCS[word]) {
        return new vscode.Hover(new vscode.MarkdownString(HOVER_DOCS[word]), range);
      }

      const { symbols, structs } = collectProjectData(document);

      // Member hover (obj.field or ptr->field)
      const beforeWord = document.lineAt(position.line).text.slice(0, range.start.character);
      const memOwner = beforeWord.match(/([A-Za-z_][A-Za-z0-9_]*)\s*(?:->|\.)\s*$/);
      if (memOwner) {
        const varType = findVarType(document, position, memOwner[1]);
        if (varType) {
          const curFn = findEnclosingFunction(document, position);
          const field = getStructFields(varType, structs, curFn).find((f) => f.name === word);
          if (field) {
            const origin = field.viaEmbed ? `promoted via \`@embed ${field.owner}\`` : `member of \`${field.owner}\``;
            return new vscode.Hover(
              new vscode.MarkdownString(`\`\`\`cplus\n${field.type} ${field.name};\n\`\`\`\n\n\`${field.access}:\` ${origin}`),
              range
            );
          }
        }
      }

      const sym = symbols.find((s) => s.name === word);
      if (sym) {
        let md = "```cplus\n" + sym.detail + "\n```";
        if (sym.doc) md += "\n\n" + formatDocComment(sym.doc);
        if (sym.kind === vscode.SymbolKind.Struct && structs.has(sym.name)) {
          const info = structs.get(sym.name);
          if (info.embeds.length) md += `\n\n**@embed:** ${info.embeds.map((e) => `\`${e}\``).join(", ")}`;
          if (info.fields.length) md += `\n\n**Fields:** ${info.fields.map((f) => `\`${f.name}\``).join(", ")}`;
        }
        return new vscode.Hover(new vscode.MarkdownString(md), range);
      }

      // Local variable / parameter hover
      const varType = findVarType(document, position, word);
      if (varType) {
        return new vscode.Hover(new vscode.MarkdownString(`\`\`\`cplus\n${varType} ${word}\n\`\`\``), range);
      }
      return null;
    }
  });

  const symbolProvider = vscode.languages.registerDocumentSymbolProvider("cplus", {
    provideDocumentSymbols(document) {
      return indexSymbolsFromText(document.getText(), document.uri).symbols.map((s) => {
        const pos = new vscode.Position(s.line, Math.max(0, s.col));
        const range = new vscode.Range(pos, pos);
        return new vscode.DocumentSymbol(s.name, s.detail, s.kind, range, range);
      });
    }
  });

  const defProvider = vscode.languages.registerDefinitionProvider("cplus", {
    provideDefinition(document, position) {
      const lineText = document.lineAt(position.line).text;
      const incMatch = lineText.match(/^\s*#\s*include\s*"([^"]+)"/);
      if (incMatch && !document.isUntitled) {
        const incPath = path.resolve(path.dirname(document.fileName), incMatch[1]);
        if (fs.existsSync(incPath)) {
          return new vscode.Location(vscode.Uri.file(incPath), new vscode.Position(0, 0));
        }
      }
      const range = document.getWordRangeAtPosition(position, /[A-Za-z_][A-Za-z0-9_]*/);
      if (!range) return null;
      const word = document.getText(range);
      const sym = collectProjectData(document).symbols.find((s) => s.name === word);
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
        const sym = collectProjectData(document).symbols.find(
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

  let timer = null;
  context.subscriptions.push(
    completionProvider,
    hoverProvider,
    symbolProvider,
    defProvider,
    sigProvider,
    fmtProvider,
    vscode.workspace.onDidOpenTextDocument((d) => runDiagnostics(d, diags)),
    vscode.workspace.onDidSaveTextDocument((d) => runDiagnostics(d, diags)),
    vscode.workspace.onDidChangeTextDocument((e) => {
      if (e.document.languageId !== "cplus") return;
      clearTimeout(timer);
      timer = setTimeout(() => runDiagnostics(e.document, diags), 400);
    })
  );

  for (const d of vscode.workspace.textDocuments) {
    runDiagnostics(d, diags);
  }
}

function deactivate() {}

module.exports = { activate, deactivate };
