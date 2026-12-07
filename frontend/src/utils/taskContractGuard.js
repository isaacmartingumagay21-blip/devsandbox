const COMMON_CALL_NAMES = new Set([
  "max", "min", "int", "float", "str", "dict", "list", "set", "tuple",
  "len", "sum", "round", "type", "bool", "any", "all", "range", "print",
  "abs", "open", "sorted", "zip", "map", "filter", "isinstance", "issubclass",
  "hasattr", "getattr", "setattr", "select", "update", "insert", "delete",
  "where", "values", "from", "count", "avg", "group", "order", "limit",
  "http", "https", "json", "get", "post", "put", "patch", "sleep",
  "assert", "raise",
]);

const DATA_FIELD_SUFFIXES = [
  "_cents", "_id", "_at", "_json", "_code", "_key", "_url", "_ms", "_cny",
  "_count", "_score", "_status", "_type", "_name", "_path", "_file", "_list",
  "_dict", "_rate", "_limit", "_stock", "_amount", "_total", "_sum", "_time",
  "_date", "_flag", "_mode", "_role", "_hash", "_token", "_error", "_msg",
  "_text", "_log", "_logs", "_note", "_notes",
];

export function extractExplicitInterfaceNames(text) {
  const raw = String(text || "");
  const found = [];
  const seen = new Set();

  const add = (name) => {
    if (!name || COMMON_CALL_NAMES.has(name) || seen.has(name)) return;
    seen.add(name);
    found.push(name);
  };

  const defRegex = /\bdef\s+([A-Za-z_]\w*)\s*\(/g;
  const callRegex = /(?:^|[^.\w])([a-z][a-z0-9_]{1,40})\s*\(/g;
  const labelRegex = /(?:接口|函数|方法|入口|签名|function)\s*[：:为是]?\s*[`"'「]?([a-z][a-z0-9_]{1,40})[`"'」]?/g;
  const backtickSnakeRegex = /`([a-z][a-z0-9]*_[a-z0-9_]+)`/g;

  for (const regex of [defRegex, callRegex, labelRegex]) {
    let match;
    while ((match = regex.exec(raw)) !== null) {
      add(match[1]);
    }
  }

  let btMatch;
  while ((btMatch = backtickSnakeRegex.exec(raw)) !== null) {
    const ident = btMatch[1];
    if (!DATA_FIELD_SUFFIXES.some((suffix) => ident.endsWith(suffix))) {
      add(ident);
    }
  }

  return found;
}

export function detectLabContractMismatch(lab, title = "", customBrief = "") {
  if (!lab) return null;

  const labSymbols = [];
  const seenSymbols = new Set();
  for (const sym of [...(lab.required_symbols || []), ...(lab.defined_symbols || [])]) {
    if (sym && !seenSymbols.has(sym)) {
      seenSymbols.add(sym);
      labSymbols.push(sym);
    }
  }
  if (!labSymbols.length) return null;

  const knownTokens = new Set(labSymbols);
  const parts = [
    ...(lab.interface_signatures || []),
    lab.brief || "",
    lab.contract_notes || "",
    ...(lab.project_files || []).map((f) => String(f?.content || "")),
  ];
  for (const part of parts) {
    const matches = String(part).match(/[A-Za-z_]\w*/g);
    if (matches) {
      for (const token of matches) knownTokens.add(token);
    }
  }

  const mentioned = extractExplicitInterfaceNames(`${title || ""}\n${customBrief || ""}`);
  const mismatched = mentioned.filter((sym) => !knownTokens.has(sym));
  if (!mismatched.length) return null;

  return {
    mismatched,
    labSymbols,
    message:
      `发题前契约核对未通过：任务名称或补充说明提到的接口（${mismatched.join(", ")}）` +
      `与当前所选课题「${lab.title}」绑定的代码接口（${labSymbols.join(", ")}）不一致。` +
      "修改任务名称或补充说明不会替换底层代码骨架与验收脚本，请切换到对应课题或新建包含该接口的课题后再发布。",
  };
}
