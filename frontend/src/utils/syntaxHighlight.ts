export interface HighlightToken {
  text: string;
  className: string;
}

const PY_KEYWORDS = new Set([
  "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del",
  "elif", "else", "except", "False", "finally", "for", "from", "global", "if", "import",
  "in", "is", "lambda", "None", "nonlocal", "not", "or", "pass", "raise", "return",
  "True", "try", "while", "with", "yield", "match", "case",
]);

const JS_KEYWORDS = new Set([
  "async", "await", "break", "case", "catch", "class", "const", "continue", "default",
  "delete", "do", "else", "enum", "export", "extends", "false", "finally", "for",
  "from", "function", "if", "implements", "import", "in", "instanceof", "interface",
  "let", "new", "null", "of", "private", "protected", "public", "readonly", "return",
  "static", "super", "switch", "this", "throw", "true", "try", "type", "typeof",
  "undefined", "var", "void", "while", "yield", "as",
]);

const CSS_KEYWORDS = new Set(["@media", "@import", "@keyframes", "@tailwind", "@layer", "@apply", "!important"]);

export function detectHighlightLanguage(path: string, langHint?: string | null): string {
  const lower = path.toLowerCase();
  if (lower.endsWith(".py") || langHint === "python") return "python";
  if (lower.endsWith(".tsx")) return "tsx";
  if (lower.endsWith(".jsx")) return "jsx";
  if (lower.endsWith(".ts") || lower.endsWith(".mts") || lower.endsWith(".cts") || langHint === "typescript") {
    return "typescript";
  }
  if (lower.endsWith(".js") || lower.endsWith(".mjs") || lower.endsWith(".cjs") || langHint === "javascript") {
    return "javascript";
  }
  if (lower.endsWith(".html") || lower.endsWith(".htm") || langHint === "html") return "html";
  if (lower.endsWith(".css") || lower.endsWith(".scss") || langHint === "css") return "css";
  if (lower.endsWith(".json") || langHint === "json") return "json";
  if (lower.endsWith(".md") || lower.endsWith(".markdown") || langHint === "markdown") return "markdown";
  return "text";
}

export function tokenizeLine(line: string, lang: string): HighlightToken[] {
  if (!line) return [{ text: "", className: "" }];

  if (lang === "markdown") {
    if (/^\s*#{1,6}\s/.test(line)) return [{ text: line, className: "text-cyan-300 font-semibold" }];
    if (/^\s*```/.test(line)) return [{ text: line, className: "text-purple-300" }];
    if (/^\s*[-*+]\s/.test(line)) return [{ text: line, className: "text-emerald-300" }];
    return [{ text: line, className: "text-slate-200" }];
  }

  if (lang === "html") {
    const tokens: HighlightToken[] = [];
    const regex = /(<!--.*?-->|<\/?[A-Za-z0-9_-]+|\s+[A-Za-z0-9_:-]+(?==)|"[^"]*"|'[^']*'|\/?>)/g;
    let last = 0;
    let m: RegExpExecArray | null;
    while ((m = regex.exec(line)) !== null) {
      if (m.index > last) tokens.push({ text: line.slice(last, m.index), className: "text-slate-200" });
      const txt = m[0];
      let cls = "text-slate-200";
      if (txt.startsWith("<!--")) cls = "text-slate-500 italic";
      else if (txt.startsWith("<") || txt === ">" || txt === "/>") cls = "text-cyan-300";
      else if (txt.startsWith('"') || txt.startsWith("'")) cls = "text-emerald-300";
      else cls = "text-amber-300";
      tokens.push({ text: txt, className: cls });
      last = regex.lastIndex;
    }
    if (last < line.length) tokens.push({ text: line.slice(last), className: "text-slate-200" });
    return tokens;
  }

  const isPy = lang === "python";
  const isJs = lang === "javascript" || lang === "typescript" || lang === "jsx" || lang === "tsx";
  const isJson = lang === "json";
  const isCss = lang === "css";

  const commentRe = isPy ? "#.*$" : "(?://.*$|/\\*.*?\\*/)";
  const tokenRe = new RegExp(
    `(${commentRe}|"(?:\\\\.|[^"\\\\])*"|'(?:\\\\.|[^'\\\\])*'|\`(?:\\\\.|[^\`\\\\])*\`|@[A-Za-z0-9_.-]+|\\b\\d+(?:\\.\\d+)?\\b|\\b[A-Za-z_][A-Za-z0-9_]*\\b)`,
    "g"
  );

  const tokens: HighlightToken[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(line)) !== null) {
    if (match.index > last) {
      tokens.push({ text: line.slice(last, match.index), className: "text-slate-300" });
    }
    const word = match[0];
    let cls = "text-slate-200";
    if ((isPy && word.startsWith("#")) || (!isPy && (word.startsWith("//") || word.startsWith("/*")))) {
      cls = "text-slate-500 italic";
    } else if (word.startsWith('"') || word.startsWith("'") || word.startsWith("`")) {
      if (isJson && line.slice(tokenRe.lastIndex).trimStart().startsWith(":")) {
        cls = "text-cyan-300";
      } else {
        cls = "text-emerald-300";
      }
    } else if (word.startsWith("@")) {
      cls = isCss && CSS_KEYWORDS.has(word) ? "text-purple-300" : "text-amber-300";
    } else if (/^\d/.test(word)) {
      cls = "text-orange-300";
    } else if ((isPy && PY_KEYWORDS.has(word)) || (isJs && JS_KEYWORDS.has(word)) || (isJson && (word === "true" || word === "false" || word === "null"))) {
      cls = "text-purple-300 font-medium";
    } else if (/^[A-Z][A-Za-z0-9_]*$/.test(word)) {
      cls = "text-cyan-200";
    } else if (line.slice(tokenRe.lastIndex, tokenRe.lastIndex + 1) === "(") {
      cls = "text-sky-300";
    }
    tokens.push({ text: word, className: cls });
    last = tokenRe.lastIndex;
  }
  if (last < line.length) {
    tokens.push({ text: line.slice(last), className: "text-slate-300" });
  }
  return tokens;
}
