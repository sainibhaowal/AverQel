type CodeTokenType =
  | "plain"
  | "comment"
  | "string"
  | "number"
  | "keyword"
  | "function"
  | "property"
  | "variable"
  | "tag"
  | "operator"
  | "punctuation"
  | "bracket";

type CodeToken = {
  value: string;
  type: CodeTokenType;
  bracketDepth?: number;
};


const BRACKET_PALETTE = [
  "var(--code-bracket-0, #4338ca)",
  "var(--code-bracket-1, #7e22ce)",
  "var(--code-bracket-2, #0369a1)",
  "var(--code-bracket-3, #0f766e)",
  "var(--code-bracket-4, #be185d)",
  "var(--code-bracket-5, #c2410c)",
] as const;

const DEFAULT_TOKEN_STYLES: Record<CodeTokenType, string> = {
  plain: "var(--code-plain, #1e293b)",
  comment: "var(--code-comment, #475569)",
  string: "var(--code-string, #047857)",
  number: "var(--code-number, #be185d)",
  keyword: "var(--code-keyword, #4338ca)",
  function: "var(--code-function, #b45309)",
  property: "var(--code-property, #6d28d9)",
  variable: "var(--code-variable, #c2410c)",
  tag: "var(--code-tag, #0e7490)",
  operator: "var(--code-operator, #b91c1c)",
  punctuation: "var(--code-punctuation, #475569)",
  bracket: "var(--code-bracket, #1e293b)",
};

const JS_TS_KEYWORDS = new Set([
  "as",
  "async",
  "await",
  "break",
  "case",
  "catch",
  "class",
  "const",
  "continue",
  "default",
  "delete",
  "do",
  "else",
  "enum",
  "export",
  "extends",
  "false",
  "finally",
  "for",
  "from",
  "function",
  "if",
  "implements",
  "import",
  "in",
  "instanceof",
  "interface",
  "let",
  "new",
  "null",
  "of",
  "private",
  "protected",
  "public",
  "return",
  "static",
  "super",
  "switch",
  "this",
  "throw",
  "true",
  "try",
  "type",
  "typeof",
  "undefined",
  "var",
  "void",
  "while",
  "with",
  "yield",
]);

const PYTHON_KEYWORDS = new Set([
  "and",
  "as",
  "assert",
  "async",
  "await",
  "break",
  "class",
  "continue",
  "def",
  "del",
  "elif",
  "else",
  "except",
  "False",
  "finally",
  "for",
  "from",
  "global",
  "if",
  "import",
  "in",
  "is",
  "lambda",
  "None",
  "nonlocal",
  "not",
  "or",
  "pass",
  "raise",
  "return",
  "True",
  "try",
  "while",
  "with",
  "yield",
]);

const SQL_KEYWORDS = new Set([
  "add",
  "alter",
  "and",
  "as",
  "asc",
  "by",
  "case",
  "create",
  "delete",
  "desc",
  "distinct",
  "drop",
  "else",
  "end",
  "from",
  "group",
  "having",
  "in",
  "inner",
  "insert",
  "into",
  "join",
  "left",
  "limit",
  "not",
  "null",
  "on",
  "or",
  "order",
  "outer",
  "right",
  "select",
  "set",
  "table",
  "then",
  "union",
  "update",
  "values",
  "when",
  "where",
]);

const BASH_KEYWORDS = new Set([
  "case",
  "do",
  "done",
  "elif",
  "else",
  "esac",
  "export",
  "fi",
  "for",
  "function",
  "if",
  "in",
  "local",
  "readonly",
  "return",
  "select",
  "then",
  "time",
  "until",
  "while",
]);

const CSS_KEYWORDS = new Set([
  "@media",
  "@keyframes",
  "@supports",
  "@layer",
  "@import",
  "@font-face",
  "from",
  "to",
]);

const JSON_KEYWORDS = new Set(["true", "false", "null"]);

const C_LIKE_KEYWORDS = new Set([
  "abstract",
  "auto",
  "bool",
  "boolean",
  "break",
  "byte",
  "case",
  "catch",
  "char",
  "class",
  "const",
  "continue",
  "default",
  "delete",
  "do",
  "double",
  "else",
  "enum",
  "extends",
  "final",
  "finally",
  "float",
  "for",
  "foreach",
  "friend",
  "if",
  "implements",
  "import",
  "inline",
  "instanceof",
  "int",
  "interface",
  "namespace",
  "new",
  "null",
  "override",
  "package",
  "private",
  "protected",
  "public",
  "return",
  "short",
  "signed",
  "static",
  "struct",
  "switch",
  "template",
  "this",
  "throw",
  "try",
  "typedef",
  "typename",
  "using",
  "virtual",
  "void",
  "volatile",
  "while",
]);

const GO_KEYWORDS = new Set([
  "break",
  "case",
  "chan",
  "const",
  "continue",
  "default",
  "defer",
  "else",
  "fallthrough",
  "for",
  "func",
  "go",
  "goto",
  "if",
  "import",
  "interface",
  "map",
  "package",
  "range",
  "return",
  "select",
  "struct",
  "switch",
  "type",
  "var",
]);

const RUST_KEYWORDS = new Set([
  "as",
  "async",
  "await",
  "break",
  "const",
  "continue",
  "crate",
  "dyn",
  "else",
  "enum",
  "extern",
  "fn",
  "for",
  "if",
  "impl",
  "in",
  "let",
  "loop",
  "match",
  "mod",
  "move",
  "mut",
  "pub",
  "ref",
  "return",
  "self",
  "Self",
  "static",
  "struct",
  "trait",
  "type",
  "unsafe",
  "use",
  "where",
  "while",
]);

function getKeywordSet(language: string): Set<string> {
  switch (language) {
    case "javascript":
    case "js":
    case "typescript":
    case "ts":
    case "jsx":
    case "tsx":
      return JS_TS_KEYWORDS;
    case "python":
    case "py":
      return PYTHON_KEYWORDS;
    case "sql":
      return SQL_KEYWORDS;
    case "bash":
    case "sh":
      return BASH_KEYWORDS;
    case "css":
      return CSS_KEYWORDS;
    case "json":
      return JSON_KEYWORDS;
    case "c":
    case "cpp":
    case "c++":
    case "csharp":
    case "cs":
    case "java":
    case "kotlin":
    case "kt":
    case "swift":
      return C_LIKE_KEYWORDS;
    case "go":
      return GO_KEYWORDS;
    case "rust":
    case "rs":
      return RUST_KEYWORDS;
    default:
      return new Set();
  }
}

function isMarkupLanguage(language: string): boolean {
  return ["html", "htm", "xml", "xhtml", "svg", "vue", "svelte", "jsx", "tsx"].includes(language);
}

function isIdentifierStart(char: string): boolean {
  return /[A-Za-z_$@]/.test(char);
}

function isIdentifierPart(char: string): boolean {
  return /[A-Za-z0-9_$.-]/.test(char);
}

function isNumberStart(value: string, index: number): boolean {
  const char = value[index] ?? "";
  if (!/[0-9]/.test(char)) {
    return false;
  }
  const prev = value[index - 1] ?? "";
  return !/[A-Za-z0-9_$]/.test(prev);
}

function isFunctionNameToken(
  source: string,
  start: number,
  end: number,
  language: string,
  previousSignificantToken: CodeToken | null,
): boolean {
  const identifier = source.slice(start, end);
  const after = source.slice(end);
  const before = source.slice(0, start);
  const nextNonSpace = after.match(/^\s*([(<])/);
  const previousWord = before.match(/([A-Za-z_][\w$-]*)\s*$/)?.[1] ?? "";
  const languageIsPython = language === "python" || language === "py";

  if (previousWord === "function" || previousWord === "def" || previousWord === "class") {
    return true;
  }
  if (previousSignificantToken?.type === "property") {
    return false;
  }
  if (nextNonSpace?.[1] === "(") {
    return true;
  }
  if (languageIsPython && nextNonSpace?.[1] === "(") {
    return true;
  }
  return identifier[0] === identifier[0]?.toUpperCase() && nextNonSpace?.[1] === "(";
}

function tokenizeCode(value: string, language: string): CodeToken[] {
  const tokens: CodeToken[] = [];
  const keywords = getKeywordSet(language);
  const markupLanguage = isMarkupLanguage(language);
  let index = 0;
  let bracketDepth = 0;
  let inMarkupTag = false;
  let markupTagNamePending = false;
  let previousSignificantToken: CodeToken | null = null;

  const pushToken = (token: CodeToken) => {
    tokens.push(token);
    if (token.type !== "plain" || token.value.trim()) {
      previousSignificantToken = token.value.trim() ? token : previousSignificantToken;
    }
  };

  while (index < value.length) {
    const char = value[index] ?? "";
    const next = value[index + 1] ?? "";

    if (char === "\n") {
      tokens.push({ value: "\n", type: "plain" });
      index += 1;
      continue;
    }

    if (/\s/.test(char)) {
      let end = index + 1;
      while (end < value.length && /\s/.test(value[end] ?? "") && value[end] !== "\n") {
        end += 1;
      }
      tokens.push({ value: value.slice(index, end), type: "plain" });
      index = end;
      continue;
    }

    if (
      (char === "/" && next === "/") ||
      (char === "#" && !(language === "css" && value.slice(index).startsWith("#")))
    ) {
      let end = index + 1;
      while (end < value.length && value[end] !== "\n") {
        end += 1;
      }
      pushToken({ value: value.slice(index, end), type: "comment" });
      index = end;
      continue;
    }

    if (markupLanguage && value.slice(index, index + 4) === "<!--") {
      const end = value.indexOf("-->", index + 4);
      const commentEnd = end === -1 ? value.length : end + 3;
      pushToken({ value: value.slice(index, commentEnd), type: "comment" });
      index = commentEnd;
      continue;
    }

    if (markupLanguage && char === "<") {
      inMarkupTag = true;
      markupTagNamePending = true;
      pushToken({ value: char, type: "punctuation" });
      index += 1;
      continue;
    }

    if (markupLanguage && inMarkupTag && char === ">") {
      inMarkupTag = false;
      markupTagNamePending = false;
      pushToken({ value: char, type: "punctuation" });
      index += 1;
      continue;
    }

    if (char === "/" && next === "*") {
      let end = index + 2;
      while (end < value.length && !(value[end] === "*" && value[end + 1] === "/")) {
        end += 1;
      }
      end = Math.min(value.length, end + 2);
      pushToken({ value: value.slice(index, end), type: "comment" });
      index = end;
      continue;
    }

    if (char === "'" || char === '"' || char === "`") {
      const quote = char;
      let end = index + 1;
      let escaped = false;
      while (end < value.length) {
        const current = value[end] ?? "";
        if (escaped) {
          escaped = false;
          end += 1;
          continue;
        }
        if (current === "\\") {
          escaped = true;
          end += 1;
          continue;
        }
        if (current === quote) {
          end += 1;
          break;
        }
        end += 1;
      }
      pushToken({ value: value.slice(index, end), type: "string" });
      index = end;
      continue;
    }

    if (isNumberStart(value, index)) {
      let end = index + 1;
      while (end < value.length && /[0-9._xXa-fA-F]/.test(value[end] ?? "")) {
        end += 1;
      }
      pushToken({ value: value.slice(index, end), type: "number" });
      index = end;
      continue;
    }

    if ("([{".includes(char)) {
      pushToken({
        value: char,
        type: "bracket",
        bracketDepth: bracketDepth++,
      });
      index += 1;
      continue;
    }

    if (")]}".includes(char)) {
      bracketDepth = Math.max(0, bracketDepth - 1);
      pushToken({
        value: char,
        type: "bracket",
        bracketDepth,
      });
      index += 1;
      continue;
    }

    if (isIdentifierStart(char)) {
      let end = index + 1;
      while (end < value.length && isIdentifierPart(value[end] ?? "")) {
        end += 1;
      }
      const identifier = value.slice(index, end);
      const normalizedIdentifier = language === "sql" ? identifier.toLowerCase() : identifier;
      const before = value[index - 1] ?? "";
      const after = value[end] ?? "";
      let type: CodeTokenType = "plain";

      if (keywords.has(normalizedIdentifier)) {
        type = "keyword";
      } else if (markupLanguage && inMarkupTag && markupTagNamePending) {
        type = "tag";
        markupTagNamePending = false;
      } else if (markupLanguage && inMarkupTag && after === "=") {
        type = "property";
      } else if (before === ".") {
        type = "property";
      } else if (after === ":") {
        type =
          language === "json" || language === "yaml" || language === "yml" ? "property" : "plain";
      } else if (isFunctionNameToken(value, index, end, language, previousSignificantToken)) {
        type = "function";
      } else if (!markupLanguage || language === "jsx" || language === "tsx") {
        type = "variable";
      }

      pushToken({ value: identifier, type });
      index = end;
      continue;
    }

    if (/[=+\-*/%<>!&|^~?:;,.[\]]/.test(char)) {
      let end = index + 1;
      while (end < value.length && /[=+\-*/%<>!&|^~?:]/.test(value[end] ?? "")) {
        end += 1;
      }
      pushToken({
        value: value.slice(index, end),
        type: /[;,:.]/.test(char) ? "punctuation" : "operator",
      });
      index = end;
      continue;
    }

    pushToken({ value: char, type: "plain" });
    index += 1;
  }

  return tokens;
}

function getTokenColor(token: CodeToken): string {
  if (token.type === "bracket") {
    return (
      BRACKET_PALETTE[(token.bracketDepth ?? 0) % BRACKET_PALETTE.length] ??
      DEFAULT_TOKEN_STYLES.bracket
    );
  }
  return DEFAULT_TOKEN_STYLES[token.type] ?? DEFAULT_TOKEN_STYLES.plain;
}

export function renderHighlightedCode(value: string, language: string) {
  const tokens = tokenizeCode(value, language);
  const lines: CodeToken[][] = [[]];

  for (const token of tokens) {
    if (token.value === "\n") {
      lines.push([]);
      continue;
    }
    lines[lines.length - 1]?.push(token);
  }

  return lines.map((line, lineIndex) => (
    <div key={`code-line-${lineIndex}`} className="min-h-[1.25rem]">
      {line.length === 0 ? <span>&nbsp;</span> : null}
      {line.map((token, tokenIndex) => (
        <span
          key={`code-token-${lineIndex}-${tokenIndex}`}
          style={{ color: getTokenColor(token) }}
          className={
            token.type === "function"
              ? "font-semibold"
              : token.type === "comment"
                ? "italic"
                : undefined
          }
        >
          {token.value}
        </span>
      ))}
    </div>
  ));
}
