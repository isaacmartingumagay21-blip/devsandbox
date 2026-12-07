"""Pre-publish validation between task title/brief overrides and underlying lab contracts."""

import re
from typing import Dict, List

from app.data.labs import lab_contract_summary

COMMON_CALL_NAMES = {
    "max", "min", "int", "float", "str", "dict", "list", "set", "tuple",
    "len", "sum", "round", "type", "bool", "any", "all", "range", "print",
    "abs", "open", "sorted", "zip", "map", "filter", "isinstance", "issubclass",
    "hasattr", "getattr", "setattr", "select", "update", "insert", "delete",
    "where", "values", "from", "count", "avg", "group", "order", "limit",
    "http", "https", "json", "get", "post", "put", "patch", "sleep",
    "assert", "raise",
}

DATA_FIELD_SUFFIXES = (
    "_cents", "_id", "_at", "_json", "_code", "_key", "_url", "_ms", "_cny",
    "_count", "_score", "_status", "_type", "_name", "_path", "_file", "_list",
    "_dict", "_rate", "_limit", "_stock", "_amount", "_total", "_sum", "_time",
    "_date", "_flag", "_mode", "_role", "_hash", "_token", "_error", "_msg",
    "_text", "_log", "_logs", "_note", "_notes",
)

_RE_DEF = re.compile(r"\bdef\s+([A-Za-z_]\w*)\s*\(")
_RE_CALL = re.compile(r"(?<![.\w])([a-z][a-z0-9_]{1,40})\s*\(")
_RE_LABEL = re.compile(r"(?:接口|函数|方法|入口|签名|function)\s*[：:为是]?\s*[`\"'「]?([a-z][a-z0-9_]{1,40})[`\"'」]?")
_RE_BACKTICK_SNAKE = re.compile(r"`([a-z][a-z0-9]*_[a-z0-9_]+)`")


def extract_explicit_interface_names(text: str) -> List[str]:
    """Extract likely interface/function identifiers explicitly referenced in task overrides."""
    raw = text or ""
    found: List[str] = []
    seen = set()

    def _add(name: str) -> None:
        if not name or name in COMMON_CALL_NAMES or name in seen:
            return
        seen.add(name)
        found.append(name)

    for pattern in (_RE_DEF, _RE_CALL, _RE_LABEL):
        for match in pattern.finditer(raw):
            _add(match.group(1))

    for match in _RE_BACKTICK_SNAKE.finditer(raw):
        ident = match.group(1)
        if not ident.endswith(DATA_FIELD_SUFFIXES):
            _add(ident)

    return found


def validate_task_lab_consistency(lab: Dict, title: str = "", custom_brief: str = "") -> Dict:
    """Reject archived labs or task overrides naming code interfaces absent from the bound lab."""
    if lab.get("archived"):
        raise ValueError("该自定义课题已归档隐藏，不能用于发布新任务。请选择其他有效课题或新建课题。")

    summary = lab_contract_summary(lab)
    lab_symbols = list(dict.fromkeys([*summary["required_symbols"], *summary["defined_symbols"]]))

    corpus_parts = [
        lab.get("starter_code") or "",
        lab.get("test_harness_code") or "",
        lab.get("brief") or "",
        lab.get("contract_notes") or "",
        *(str(f.get("content") or "") for f in (lab.get("project_files") or [])),
    ]
    known_tokens = set(lab_symbols)
    for part in corpus_parts:
        known_tokens.update(re.findall(r"[A-Za-z_]\w*", part))

    mentioned = extract_explicit_interface_names(f"{title or ''}\n{custom_brief or ''}")
    mismatched = [sym for sym in mentioned if sym not in known_tokens]

    if mismatched and lab_symbols:
        raise ValueError(
            f"发题前契约核对未通过：任务名称或补充说明提到的接口（{', '.join(mismatched)}）"
            f"与当前所选课题「{lab['title']}」绑定的代码接口（{', '.join(lab_symbols)}）不一致。"
            "修改任务名称或补充说明不会替换底层代码骨架与验收脚本，请切换到对应课题或新建包含该接口的课题后再发布。"
        )

    return {
        "ok": True,
        "lab_symbols": lab_symbols,
        "mentioned_interfaces": mentioned,
    }
