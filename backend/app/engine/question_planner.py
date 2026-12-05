"""Choose business-critical questions from published rules and current learner evidence."""
import ast
import hashlib
import json
import re
from app.engine.task_contract import public_task_facts

QUESTION_POLICY_VERSION = "business-core-v3"

# These terms rank actual published clauses and locate their implementation. They
# are not questions or hidden acceptance requirements.
TOPICS = [
    ("discount", "优惠封顶与实际抵扣", ("优惠", "discount", "coupon"), ("discount", "coupon", "min(", "max(")),
    ("settlement", "应付金额与结果一致性", ("实付", "应付", "payable", "merchandise", "结算"), ("payable", "merchandise", "return", "subtotal")),
    ("inventory", "库存与发放的一致性", ("库存", "超卖", "领券", "stock"), ("stock", "rowcount", "UPDATE", "BEGIN", "claims")),
    ("isolation", "查询范围与用户隔离", ("目标用户", "指定用户", "注入", "sql", "查询", "status_filter"), ("execute", "username", "status_filter", "WHERE", "?")),
    ("privacy", "敏感信息输出保护", ("脱敏", "手机号", "敏感"), ("phone", "mask", "logger", "****")),
    ("atomicity", "并发扣减与记录一致性", ("原子", "事务", "发放", "扣减", "一致"), ("BEGIN", "COMMIT", "ROLLBACK", "rowcount", "INSERT")),
    ("shipping", "配送门槛与计费顺序", ("配送", "包邮", "运费", "shipping"), ("shipping", "freight", "merchandise", "9900", "delivery")),
    ("refund", "退款资格与退款金额", ("退款", "拆封", "order_days", "is_opened"), ("refund", "order_days", "is_opened", "approved", "dispatched")),
    ("rate", "请求频率与窗口恢复", ("限流", "窗口", "每秒", "client_id"), ("window", "popleft", "max_requests", "client_id", "429")),
    ("input", "非法输入与合法业务边界", ("非法", "非负", "负数", "整数", "valueerror", "布尔", "none"), ("raise", "ValueError", "_validate", "type(", "isinstance", "< 0")),
]


def topic_for(text):
    lower = text.lower()
    # A demonstrated validation mistake is a core contract issue, not a general
    # invitation to discuss Python type trivia or unrelated architecture.
    if any(k in lower for k in ("isinstance", "valueerror", "bool", "非法输入", "负数", "invalid", "negative", "none")):
        return "input"
    return next((key for key, _, terms, _ in TOPICS if any(t in lower for t in terms)), "business")


def _published_units(lab, context):
    contract = context.get("contract") or {"goal": lab["brief"], **public_task_facts(lab)}
    texts = [contract.get("goal", ""), *contract.get("requirements", [])]
    texts += [item.get("returns", "") for item in contract.get("interfaces", []) if "未声明" not in item.get("returns", "") and "请遵循" not in item.get("returns", "")]
    units = []
    for text in texts:
        for part in re.split(r"[\n。；;]+", str(text)):
            part = part.strip(" -\t")
            if len(part) < 8 or part in units or part.startswith(("{", "项目编号", "【模拟")):
                continue
            if any(k in part for k in ("candidate.py", "__init__.py", "文件路径", "业务逻辑分离", "模块分离", "不得修改验收", "禁止修改验收")):
                continue
            units.append(part[:500])
    return units or [str(contract.get("goal") or lab["brief"])[:500]]


def _anchor(code, terms):
    lines = code.splitlines() or [""]
    functions = []
    executable = set()
    try:
        tree = ast.parse(code)
        functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        executable = {n.lineno for n in ast.walk(tree) if isinstance(n, ast.stmt)
                      and not isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                      and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str))}
    except SyntaxError:
        pass
    best = None
    for number, line in enumerate(lines, 1):
        if executable and number not in executable:
            continue
        if not line.strip() or line.lstrip().startswith(("#", "import ", "from ", '"""')):
            continue
        score = sum(3 for term in terms if term.lower() in line.lower())
        if line.lstrip().startswith("return "):
            score += 2
        for function in functions:
            if not (function.lineno <= number <= (function.end_lineno or function.lineno)):
                continue
            body = [node for node in function.body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))]
            if len(body) == 1 and isinstance(body[0], ast.Return) and isinstance(body[0].value, ast.Call):
                callee = body[0].value.func
                if not isinstance(callee, ast.Name) or callee.id not in ("min", "max", "sum", "round", "len", "abs"):
                    score -= 10
        if line.lstrip().startswith("def "):
            score -= 2
        if best is None or score > best[0]:
            best = (score, number, line.strip())
    _, number, excerpt = best or (0, 1, lines[0])
    containing = [n for n in functions if n.lineno <= number <= (n.end_lineno or n.lineno)]
    function = min(containing, key=lambda n: (n.end_lineno or n.lineno)-n.lineno) if containing else None
    path, header = "candidate.py", 0
    for index, line in enumerate(lines[:number], 1):
        match = re.fullmatch(r"# --- (.+) ---", line.strip())
        if match:
            path, header = match.group(1), index
    return {"line": number, "excerpt": excerpt[:300], "symbol": function.name if function else "当前实现", "path": path, "file_line": number-header,
            "start": function.lineno if function else number, "end": function.end_lineno if function else number}


def build_question_plan(lab, code, diff, context=None):
    context = context or {}
    units = _published_units(lab, context)
    weak = set(context.get("weak_topics", []))
    failed = "\n".join(item.get("stdout", "") for item in context.get("previous_failures", []))
    if failed:
        weak.add(topic_for(failed))
    asked = context.get("previous_questions", [])
    added = {line[1:].strip() for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")}
    candidates = []
    whole_scope = "\n".join(units).lower()
    for key, title, terms, code_terms in TOPICS:
        if key in ("discount", "settlement") and not any(term in whole_scope for term in ("金额", "实付", "抵扣", "满减", "discount", "payable", "subtotal")):
            continue
        if key == "atomicity" and not any(term in whole_scope for term in ("库存", "事务", "原子", "并发", "扣减")):
            continue
        relevant = []
        for unit in units:
            lower = unit.lower()
            if not any(term in lower for term in terms):
                continue
            # "本版不收配送费" cannot create a shipping implementation requirement.
            if key in ("shipping", "refund", "rate") and re.search(r"(?:不(?:涉及|需要|要求|实现|收)|无(?:需|须|退款))[^。\n]{0,25}(?:配送|运费|退款|限流)|(?:配送|退款|限流).{0,5}(?:不要求|不涉及)", unit):
                continue
            priority = 45 if key == "input" else 80
            priority += sum(4 for term in terms if term in lower)
            priority += 12 if any(t in lower for t in ("等于", "不能超过", "不超过", "允许", "拒绝", "最多", "min(", "max(", "保持", "一致")) else 0
            if any(term in unit for term in ("客户变更", "新增要求", "本轮新增", "需求变更")):
                priority += 35
            if "返回" in unit and any(t in lower for t in ("code=", "错误码", "valueerror")):
                priority -= 10
            relevant.append((priority, unit))
        if not relevant:
            continue
        priority, quote = max(relevant, key=lambda item: item[0])
        anchor = _anchor(code, code_terms)
        reasons = ["本工单核心业务规则"]
        if anchor["excerpt"] in added:
            priority += 8
            reasons.append("本次关键实现改动")
        if key in weak:
            priority += 50
            reasons.append("此前验证或答辩暴露的薄弱点")
        if context.get("hint_level", 0) >= 2:
            reasons.append("核验接受提示后的独立解释")
        candidates.append({"focus_id": key, "focus": title, "source_rule": quote, "priority": priority,
                           "code": anchor, "selection_reason": "；".join(reasons)})
    # First question stays on the main business outcome. A failed validation can
    # influence the second question without taking both questions off the main path.
    candidates.sort(key=lambda item: item["priority"], reverse=True)
    primary = next((item for item in candidates if item["focus_id"] != "input"), candidates[0] if candidates else None)
    selected = [primary] if primary else []
    selected += [item for item in candidates if item is not primary][:1]
    while len(selected) < 2:
        index = len(selected)
        rule = units[min(index, len(units)-1)]
        selected.append({"focus_id": f"business_{index+1}", "focus": "核心业务结果" if index == 0 else "关键路径验证",
                         "source_rule": rule, "priority": 30, "code": _anchor(code, ("return", "if ", "raise", "=")),
                         "selection_reason": "依据当前工单规则与实际实现"})
    binding = hashlib.sha256(json.dumps([code, diff, context], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"version": QUESTION_POLICY_VERSION, "binding_hash": binding, "focuses": selected, "previous_questions": asked[-6:],
            "previous_failures": context.get("previous_failures", [])[:2], "weak_feedback": context.get("weak_feedback", [])[:3], "hint_level": context.get("hint_level", 0)}


def _question(plan, item, index, text, line):
    binding = hashlib.sha256(json.dumps([plan, item["focus_id"], line], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    return {"id": f"q_{binding}_{index+1}", "line_ref": f"L{line:03d}", "question": text,
            "file_path": item["code"]["path"], "file_line": item["code"]["file_line"] + line-item["code"]["line"],
            "focus_id": item["focus_id"], "focus": item["focus"], "source_rule": item["source_rule"],
            "selection_reason": item["selection_reason"], "question_policy": QUESTION_POLICY_VERSION}


def fallback_questions(plan):
    result = []
    for index, item in enumerate(plan["focuses"]):
        anchor = item["code"]
        prefix = f"结合 {anchor['path']} 第{anchor['file_line']}行（L{anchor['line']:03d}）附近的 {anchor['symbol']}，本题关注“{item['focus']}”。工单规定：{item['source_rule']}。"
        if index == 0:
            detail = "请选取一个会影响核心业务结果的具体输入，沿当前代码推演关键值和最终结果；解释这条规则如何防止业务出错，以及当前实现中的哪一步保障了它。"
        elif "薄弱点" in item["selection_reason"] and plan["previous_failures"]:
            detail = "结合此前出错的情况说明现在会走哪条代码路径，原问题为什么不会再次发生；给出能区分修改前后的回归例子与预期结果。"
        elif "薄弱点" in item["selection_reason"]:
            detail = "针对上一轮解释不清的这个业务点，说明当前实现的因果关系；给出可检验的输入与输出，并解释如何核对，而不是重复概念。"
        else:
            detail = "请给出这条规则成立与不成立时的两个业务输入及各自结果，解释对应判断或计算，并说明你如何用验证证据确认，而不是只凭代码看起来正确。"
        result.append(_question(plan, item, index, prefix + detail, anchor["line"]))
    return result


def normalize_core_questions(raw, plan, code):
    if not isinstance(raw, list) or len(raw) != 2:
        return None
    result, texts = [], set()
    for index, focus in enumerate(plan["focuses"]):
        matches = [q for q in raw if isinstance(q, dict) and q.get("focus_id") == focus["focus_id"]]
        if len(matches) != 1:
            return None
        item = matches[0]
        text = str(item.get("question", "")).strip()
        if len(text) < 20 or text in texts:
            return None
        # Model sees aggregate line numbers; only the server owns their mapping
        # to file-local locations. Avoid contradictory locations in prose.
        if re.search(r"第\s*\d+\s*行|(?<![A-Za-z0-9_])L\d+(?![A-Za-z0-9_])", text):
            return None
        core_terms = next((terms + code_terms for key, _, terms, code_terms in TOPICS if key == focus["focus_id"]), ())
        synonyms = {"settlement": ("金额", "支付"), "inventory": ("抢券", "超发", "余量", "数量"),
                    "atomicity": ("并发", "同时", "回滚"), "isolation": ("用户", "越权", "参数化"),
                    "privacy": ("个人信息", "手机", "phone"), "rate": ("请求", "次数", "频率"),
                    "input": ("输入", "参数", "边界", "非法", "合法")}
        core_terms += synonyms.get(focus["focus_id"], ())
        if core_terms and not any(term in text.lower() for term in core_terms):
            return None
        for feature in ("库存", "限流", "配送费", "退款", "手机号"):
            if feature in text and feature not in focus["source_rule"] and feature not in focus["focus"]:
                return None
        if any(term in text and term not in focus["source_rule"] for term in ("装饰器", "新入口", "另一入口", "另一个入口", "其他入口", "函数分层", "模块分层", "命名规范", "日志格式", "100万", "100 万", "百万", "产品明天要求", "最小扩展")):
            return None
        ref = re.fullmatch(r"L?(\d+)", str(item.get("line_ref", "")))
        if not ref:
            return None
        line = int(ref.group(1))
        if not (focus["code"]["start"] <= line <= focus["code"]["end"] and 1 <= line <= len(code.splitlines())):
            return None
        if not code.splitlines()[line-1].strip() or code.splitlines()[line-1].lstrip().startswith("#"):
            return None
        result.append(_question(plan, focus, index, text, line))
        texts.add(text)
    return result
