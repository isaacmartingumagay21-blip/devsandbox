"""True Multi-Agent Code Review Engine:
3 Permission-Isolated Parallel Domain Specialists (Function Calling / ReAct)
+ 1 Arbiter Reflection Agent (deepseek-reasoner cross-examination & false-positive filtering).
"""

import ast
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List

from app.database import db_session
from app.engine.llm_router import call_agent_with_tools, call_chat_json, call_reasoner
from app.engine.scoring import clamp_score


def _validate_line_no(line_no: Any, total_lines: int) -> int:
    try:
        val = int(line_no)
    except (TypeError, ValueError):
        return 1
    return max(1, min(max(1, total_lines), val))


# ---------------------------------------------------------------------------
# Specialist 1: Security & Compliance Audit Agent (Isolated Tools)
# ---------------------------------------------------------------------------

def _run_security_specialist(
    session_id: str,
    static_prefix: str,
    lab: Dict,
    current_code: str,
    redlines: List[str],
    budget_cny: float,
) -> Dict[str, Any]:
    lines = current_code.splitlines()
    total_lines = max(1, len(lines))

    def search_enterprise_norms(keyword: str = "CWE") -> Dict:
        kw = f"%{(keyword or 'CWE').strip()}%"
        with db_session() as conn:
            rows = conn.execute(
                """
                SELECT code, title, severity, content
                FROM enterprise_norms
                WHERE code LIKE ? OR title LIKE ? OR content LIKE ? OR category LIKE ?
                ORDER BY is_redline DESC, code ASC
                LIMIT 5
                """,
                (kw, kw, kw, kw),
            ).fetchall()
        return {"matched_norms": [dict(r) for r in rows]}

    def scan_sql_and_pii_ast() -> Dict:
        findings = []
        try:
            tree = ast.parse(current_code)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr == "execute" and node.args:
                        arg0 = node.args[0]
                        if isinstance(arg0, (ast.JoinedStr, ast.BinOp)):
                            findings.append(
                                {
                                    "line": node.lineno,
                                    "rule_code": "CWE-89",
                                    "detail": "AST 检测到 `.execute()` 中使用 f-string 或字符串运算符动态拼接 SQL",
                                }
                            )
                        elif isinstance(arg0, ast.Name):
                            # Check if assigned via f-string/concat earlier
                            for idx, ln in enumerate(lines, start=1):
                                if re.search(rf"\b{re.escape(arg0.id)}\s*=\s*f?['\"].*(?:SELECT|UPDATE|INSERT|DELETE)", ln, re.I):
                                    if "{" in ln or "+" in ln or "%" in ln:
                                        findings.append(
                                            {
                                                "line": idx,
                                                "rule_code": "CWE-89",
                                                "detail": f"变量 `{arg0.id}` 使用拼接方式构造 SQL 并传入 `.execute()`",
                                            }
                                        )
                if isinstance(node, ast.Call):
                    fn_name = ""
                    if isinstance(node.func, ast.Name):
                        fn_name = node.func.id
                    elif isinstance(node.func, ast.Attribute):
                        fn_name = node.func.attr
                    if fn_name in ("logger_fn", "print", "info", "warning", "error", "debug"):
                        src_seg = ast.get_source_segment(current_code, node) or ""
                        if "phone" in src_seg and "mask" not in src_seg and "****" not in src_seg:
                            findings.append(
                                {
                                    "line": node.lineno,
                                    "rule_code": "CWE-532",
                                    "detail": f"日志输出 `{fn_name}(...)` 直接引用未脱敏 `phone` 字段",
                                }
                            )
        except SyntaxError:
            pass
        return {"ast_security_findings": findings}

    def inspect_code_lines(start_line: int = 1, end_line: int = 40) -> Dict:
        s = max(1, int(start_line or 1))
        e = min(total_lines, max(s, int(end_line or total_lines)))
        slice_txt = "\n".join(f"L{i:03d}: {lines[i - 1]}" for i in range(s, e + 1))
        return {"start_line": s, "end_line": e, "code_slice": slice_txt}

    tools = [
        {
            "type": "function",
            "function": {
                "name": "search_enterprise_norms",
                "description": "检索企业安全与合规规范库（如 CWE-89、CWE-532、CWE-798）",
                "parameters": {
                    "type": "object",
                    "properties": {"keyword": {"type": "string", "description": "规范编号或关键词"}},
                    "required": ["keyword"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "scan_sql_and_pii_ast",
                "description": "运行本地 Python AST 安全扫描器，检查 SQL 拼接注入和日志敏感信息明文泄露",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "inspect_code_lines",
                "description": "按行号区间查看带 Lxxx 行号的源码切片",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "start_line": {"type": "integer"},
                        "end_line": {"type": "integer"},
                    },
                    "required": ["start_line", "end_line"],
                },
            },
        },
    ]

    handlers: Dict[str, Callable[..., Any]] = {
        "search_enterprise_norms": search_enterprise_norms,
        "scan_sql_and_pii_ast": scan_sql_and_pii_ast,
        "inspect_code_lines": inspect_code_lines,
    }

    prompt = (
        f"你是【🔒 安全合规专员 Agent】。当前任务：{lab['title']}，启用红线：{', '.join(redlines)}。\n"
        f"代码共 {total_lines} 行。请先主动调用 `scan_sql_and_pii_ast` 和 `search_enterprise_norms`（必要时调用 `inspect_code_lines`）取证，\n"
        "再以合法 json 输出你的独立安全审查结论：\n"
        '{"findings": [{"line": 1, "severity": "redline|warning|info", "rule_code": "CWE-89", "title": "...", "plain_explanation": "..."}], "hit_norm_codes": ["..."], "summary": "一句话结论"}'
    )

    t0 = time.perf_counter()
    res = call_agent_with_tools(
        static_prefix=static_prefix,
        user_prompt=prompt,
        tools=tools,
        tool_handlers=handlers,
        agent_name="安全合规专员 Agent",
        session_id=session_id,
        budget_cny=budget_cny,
    )

    if res["ok"] and isinstance(res["data"], dict) and res["data"]:
        data = res["data"]
        return {
            "agent_name": "安全合规专员 Agent",
            "role_badge": "🔒 安全审计",
            "parallel_group": "parallel_specialist",
            "model": "deepseek-chat (Tools)",
            "tools_called": res["tools_called"],
            "latency_ms": res["latency_ms"],
            "findings": data.get("findings", []),
            "hit_norm_codes": data.get("hit_norm_codes", []),
            "summary": str(data.get("summary", "已完成安全规范检索与 AST 审计。")),
            "offline_fallback": False,
        }

    # Offline fallback executing actual local tools directly
    ast_res = scan_sql_and_pii_ast()
    norms_res = search_enterprise_norms("CWE")
    findings = [
        {
            "line": f["line"],
            "severity": "redline",
            "rule_code": f["rule_code"],
            "title": f"AST 检出 {f['rule_code']} 违规",
            "plain_explanation": f["detail"],
        }
        for f in ast_res["ast_security_findings"]
    ]
    return {
        "agent_name": "安全合规专员 Agent",
        "role_badge": "🔒 安全审计",
        "parallel_group": "parallel_specialist",
        "model": "local-tools (离线降级)",
        "tools_called": [
            {"tool": "scan_sql_and_pii_ast", "args": {}, "summary": f"检出 {len(findings)} 项安全特征"},
            {"tool": "search_enterprise_norms", "args": {"keyword": "CWE"}, "summary": f"匹配 {len(norms_res['matched_norms'])} 条规范"},
        ],
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "findings": findings,
        "hit_norm_codes": [f["rule_code"] for f in findings],
        "summary": f"本地安全扫描检出 {len(findings)} 项安全违规。" if findings else "AST 未发现 SQL 拼接与明文敏感日志泄露。",
        "offline_fallback": True,
    }


# ---------------------------------------------------------------------------
# Specialist 2: Concurrency & Performance Agent (Isolated Tools)
# ---------------------------------------------------------------------------

def _run_concurrency_specialist(
    session_id: str,
    static_prefix: str,
    lab: Dict,
    current_code: str,
    sandbox_result: Dict,
    budget_cny: float,
) -> Dict[str, Any]:
    lines = current_code.splitlines()

    def inspect_stress_metrics() -> Dict:
        return {
            "passed": bool(sandbox_result.get("passed", False)),
            "initial_stock": sandbox_result.get("initial_stock"),
            "final_stock": sandbox_result.get("final_stock"),
            "total_claims": sandbox_result.get("total_claims"),
            "db_errors": sandbox_result.get("db_errors"),
            "elapsed_ms": sandbox_result.get("elapsed_ms"),
            "detected_rule_codes": sandbox_result.get("detected_rule_codes", []),
            "stdout": sandbox_result.get("stdout", ""),
        }

    def analyze_transaction_and_locking() -> Dict:
        signals = {
            "has_begin_immediate": False,
            "has_conditional_stock_update": False,
            "has_rowcount_check": False,
            "has_rollback": False,
            "has_sleep_in_code": False,
            "sleep_lines": [],
            "has_sliding_window_deque": False,
            "suspicious_lines": [],
        }
        for idx, ln in enumerate(lines, start=1):
            upper = ln.upper()
            if "BEGIN IMMEDIATE" in upper:
                signals["has_begin_immediate"] = True
            if "WHERE" in upper and "STOCK > 0" in upper:
                signals["has_conditional_stock_update"] = True
            if "rowcount" in ln:
                signals["has_rowcount_check"] = True
            if "ROLLBACK" in upper:
                signals["has_rollback"] = True
            if "time.sleep" in ln:
                signals["has_sleep_in_code"] = True
                signals["sleep_lines"].append(idx)
                signals["suspicious_lines"].append(idx)
            if "deque" in ln or "popleft" in ln:
                signals["has_sliding_window_deque"] = True
        return signals

    tools = [
        {
            "type": "function",
            "function": {
                "name": "inspect_stress_metrics",
                "description": "获取受限进程隔离压测的真实并发库存、SQL注入拦截、限流放行和耗时指标",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "analyze_transaction_and_locking",
                "description": "静态分析代码中的数据库事务锁、条件原子更新、回滚与限流窗口实现特征",
                "parameters": {"type": "object", "properties": {}},
            },
        },
    ]

    handlers: Dict[str, Callable[..., Any]] = {
        "inspect_stress_metrics": inspect_stress_metrics,
        "analyze_transaction_and_locking": analyze_transaction_and_locking,
    }

    prompt = (
        f"你是【⚡ 并发与性能专员 Agent】。当前任务：{lab['title']}。\n"
        "请先主动调用 `inspect_stress_metrics` 与 `analyze_transaction_and_locking` 获取真实运行指标与锁机制分析，\n"
        "再以合法 json 输出你的并发/可靠性审查结论：\n"
        '{"findings": [{"line": 1, "severity": "redline|warning|info", "rule_code": "CWE-362|ENG-01|ENG-02|ENG-03", "title": "...", "plain_explanation": "..."}], "performance_score": 85, "hit_norm_codes": ["..."], "summary": "一句话结论"}'
    )

    t0 = time.perf_counter()
    res = call_agent_with_tools(
        static_prefix=static_prefix,
        user_prompt=prompt,
        tools=tools,
        tool_handlers=handlers,
        agent_name="并发与性能专员 Agent",
        session_id=session_id,
        budget_cny=budget_cny,
    )

    if res["ok"] and isinstance(res["data"], dict) and res["data"]:
        data = res["data"]
        return {
            "agent_name": "并发与性能专员 Agent",
            "role_badge": "⚡ 并发压测",
            "parallel_group": "parallel_specialist",
            "model": "deepseek-chat (Tools)",
            "tools_called": res["tools_called"],
            "latency_ms": res["latency_ms"],
            "findings": data.get("findings", []),
            "performance_score": clamp_score(data.get("performance_score", 85 if sandbox_result.get("passed") else 50)),
            "hit_norm_codes": data.get("hit_norm_codes", []),
            "summary": str(data.get("summary", "已完成并发事务与压测指标核验。")),
            "offline_fallback": False,
        }

    # Offline fallback executing local tools directly
    metrics = inspect_stress_metrics()
    tx_sig = analyze_transaction_and_locking()
    findings = []
    if not metrics["passed"]:
        rule = (metrics["detected_rule_codes"] or ["ENG-01"])[0]
        findings.append(
            {
                "line": tx_sig["sleep_lines"][0] if tx_sig["sleep_lines"] else 1,
                "severity": "redline" if rule in ("CWE-362", "CWE-89", "CWE-532") else "warning",
                "rule_code": rule,
                "title": "并发或可靠性隔离压测未通过",
                "plain_explanation": metrics["stdout"],
            }
        )
    return {
        "agent_name": "并发与性能专员 Agent",
        "role_badge": "⚡ 并发压测",
        "parallel_group": "parallel_specialist",
        "model": "local-tools (离线降级)",
        "tools_called": [
            {"tool": "inspect_stress_metrics", "args": {}, "summary": f"passed={metrics['passed']}"},
            {"tool": "analyze_transaction_and_locking", "args": {}, "summary": f"BEGIN_IMMEDIATE={tx_sig['has_begin_immediate']}"},
        ],
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "findings": findings,
        "performance_score": 92.0 if metrics["passed"] else 48.0,
        "hit_norm_codes": metrics["detected_rule_codes"],
        "summary": metrics["stdout"],
        "offline_fallback": True,
    }


# ---------------------------------------------------------------------------
# Specialist 3: Contract & Engineering Process Agent (Isolated Tools)
# ---------------------------------------------------------------------------

def _run_contract_specialist(
    session_id: str,
    static_prefix: str,
    lab: Dict,
    diff_text: str,
    chat_history: List[Dict],
    budget_cny: float,
) -> Dict[str, Any]:
    def inspect_dialogue_clarification() -> Dict:
        intern_msgs = [m["content"] for m in chat_history if m.get("role") == "intern"]
        return {
            "project_state": lab["project_state"],
            "intern_turns": len(intern_msgs),
            "intern_questions": intern_msgs[-6:],
            "hidden_requirements": lab.get("hidden_requirements", []),
        }

    def inspect_code_diff() -> Dict:
        diff_lines = diff_text.splitlines()
        added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
        removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
        return {
            "added_lines": added,
            "removed_lines": removed,
            "unified_diff": diff_text[:2500],
        }

    tools = [
        {
            "type": "function",
            "function": {
                "name": "inspect_dialogue_clarification",
                "description": "获取实习生在需求澄清/排障阶段的提问记录以及任务隐藏边界契约",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "inspect_code_diff",
                "description": "获取候选代码相对初始版本的 Unified Diff 与改动行数统计",
                "parameters": {"type": "object", "properties": {}},
            },
        },
    ]

    handlers: Dict[str, Callable[..., Any]] = {
        "inspect_dialogue_clarification": inspect_dialogue_clarification,
        "inspect_code_diff": inspect_code_diff,
    }

    prompt = (
        f"你是【📋 业务契约与流程专员 Agent】。当前任务：{lab['title']}（{lab['state_label']}）。\n"
        "请先调用 `inspect_dialogue_clarification` 与 `inspect_code_diff` 审查需求澄清深度和增量改动规范性，\n"
        "再以合法 json 输出你的工程流程审查结论：\n"
        '{"clarification_score": 85, "personal_gaps": ["对实习生工程习惯/需求沟通的具体建议（1~2条）"], "findings": [], "summary": "一句话结论"}'
    )

    t0 = time.perf_counter()
    res = call_agent_with_tools(
        static_prefix=static_prefix,
        user_prompt=prompt,
        tools=tools,
        tool_handlers=handlers,
        agent_name="业务契约与流程专员 Agent",
        session_id=session_id,
        budget_cny=budget_cny,
    )

    if res["ok"] and isinstance(res["data"], dict) and res["data"]:
        data = res["data"]
        return {
            "agent_name": "业务契约与流程专员 Agent",
            "role_badge": "📋 契约流程",
            "parallel_group": "parallel_specialist",
            "model": "deepseek-chat (Tools)",
            "tools_called": res["tools_called"],
            "latency_ms": res["latency_ms"],
            "clarification_score": clamp_score(data.get("clarification_score", 80)),
            "personal_gaps": [str(g) for g in data.get("personal_gaps", [])[:3]],
            "findings": data.get("findings", []),
            "summary": str(data.get("summary", "已完成需求澄清与代码变更范围审查。")),
            "offline_fallback": False,
        }

    # Offline fallback executing local tools directly
    dlg = inspect_dialogue_clarification()
    diff_info = inspect_code_diff()
    turns = dlg["intern_turns"]
    clar_score = 90.0 if turns >= 2 else (82.0 if turns == 1 else 72.0)
    gaps = (
        ["需求沟通主动性强，能围绕边界条件确认后再推进修改。"]
        if turns >= 1
        else ["流程习惯建议：本次未向产品经理澄清边界即直接编码，建议复杂需求先对齐输入/异常契约。"]
    )
    return {
        "agent_name": "业务契约与流程专员 Agent",
        "role_badge": "📋 契约流程",
        "parallel_group": "parallel_specialist",
        "model": "local-tools (离线降级)",
        "tools_called": [
            {"tool": "inspect_dialogue_clarification", "args": {}, "summary": f"提问轮次={turns}"},
            {"tool": "inspect_code_diff", "args": {}, "summary": f"+{diff_info['added_lines']}/-{diff_info['removed_lines']} 行"},
        ],
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "clarification_score": clar_score,
        "personal_gaps": gaps,
        "findings": [],
        "summary": f"实习生澄清提问 {turns} 轮，代码变更 +{diff_info['added_lines']}/-{diff_info['removed_lines']} 行。",
        "offline_fallback": True,
    }


# ---------------------------------------------------------------------------
# Coordinator & Agent 4: Arbiter Reflection Synthesis
# ---------------------------------------------------------------------------

_META_CRITIQUE_MARKERS = (
    "专员",
    "Agent",
    "Arbiter",
    "驳回",
    "误提升",
    "误报",
    "总审",
    "仲裁",
)


def _clean_personal_gaps(raw_gaps: object, fallback_gaps: object) -> List[str]:
    """Strip any Arbiter meta-critiques about specialist agents from student personal_gaps."""
    def _filter_list(items: object) -> List[str]:
        if not isinstance(items, list):
            return []
        cleaned: List[str] = []
        seen = set()
        for entry in items:
            text = str(entry or "").strip()
            if not text:
                continue
            if any(marker in text for marker in _META_CRITIQUE_MARKERS):
                continue
            if text not in seen:
                seen.add(text)
                cleaned.append(text)
        return cleaned[:4]

    primary = _filter_list(raw_gaps)
    if primary:
        return primary
    return _filter_list(fallback_gaps)


def run_multi_agent_review(
    session_id: str,
    static_prefix: str,
    lab: Dict,
    current_code: str,
    numbered_code: str,
    diff_text: str,
    sandbox_result: Dict,
    chat_history: List[Dict],
    redlines: List[str],
    budget_cny: float,
    offline_fallback_fn: Callable[[], Dict],
) -> Dict:
    """Execute 3 isolated specialists in parallel, then run Arbiter reflection synthesis."""
    total_lines = max(1, len(current_code.splitlines()))
    stages = lab["pipeline_stages"]
    sandbox_passed = bool(sandbox_result.get("passed", False))
    sandbox_rules = sandbox_result.get("detected_rule_codes", [])

    # 1. Parallel execution of 3 domain specialists with isolated Function Calling tools
    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_sec = pool.submit(
            _run_security_specialist, session_id, static_prefix, lab, current_code, redlines, budget_cny
        )
        fut_conc = pool.submit(
            _run_concurrency_specialist, session_id, static_prefix, lab, current_code, sandbox_result, budget_cny
        )
        fut_proc = pool.submit(
            _run_contract_specialist, session_id, static_prefix, lab, diff_text, chat_history, budget_cny
        )
        sec_rep = fut_sec.result()
        conc_rep = fut_conc.result()
        proc_rep = fut_proc.result()

    specialist_reports = [sec_rep, conc_rep, proc_rep]

    # 2. Agent 4: Arbiter Reflection (deepseek-reasoner cross-examination + deepseek-chat JSON synthesis)
    t_arb = time.perf_counter()
    arbiter_prompt = (
        f"你是【⚖️ 总审仲裁 Agent（Arbiter）】。当前任务：{lab['title']}（{lab['state_label']}）。\n"
        f"企业红线：{', '.join(redlines)}\n"
        f"确定性隔离压测实测：passed={sandbox_passed}, detected_rules={sandbox_rules}, stdout={sandbox_result.get('stdout', '')}\n\n"
        "三位并行专员各自调用工具取证后的独立报告如下：\n"
        f"1. {sec_rep['agent_name']}（调用工具 {[t['tool'] for t in sec_rep['tools_called']]}）：\n"
        f"   {json.dumps({'findings': sec_rep['findings'], 'summary': sec_rep['summary']}, ensure_ascii=False)}\n"
        f"2. {conc_rep['agent_name']}（调用工具 {[t['tool'] for t in conc_rep['tools_called']]}）：\n"
        f"   {json.dumps({'findings': conc_rep['findings'], 'performance_score': conc_rep['performance_score'], 'summary': conc_rep['summary']}, ensure_ascii=False)}\n"
        f"3. {proc_rep['agent_name']}（调用工具 {[t['tool'] for t in proc_rep['tools_called']]}）：\n"
        f"   {json.dumps({'clarification_score': proc_rep['clarification_score'], 'personal_gaps': proc_rep['personal_gaps'], 'summary': proc_rep['summary']}, ensure_ascii=False)}\n\n"
        "请你执行交叉质证与误报过滤：\n"
        "- 若确定性压测已全绿通过，且不存在真实 CWE 红线违规，请主动驳回专员报告中的过度挑剔/误报（写入 dismissed_false_positives）；\n"
        "- 若存在压测失败或明确 CWE 红线违规，必须严格采纳并准确定位行号。\n"
        "给出客观的最终裁决说明。"
    )
    arbiter_reasoner = call_reasoner(static_prefix, arbiter_prompt, "总审仲裁 Agent (Arbiter-Reasoner)", session_id, budget_cny)
    reasoning_excerpt = arbiter_reasoner.get("reasoning_content", "")[:600]
    arbiter_text = arbiter_reasoner.get("content", "")

    stages_schema = {s: "0到100之间的整数" for s in stages}
    proc_gaps_hint = json.dumps(proc_rep.get("personal_gaps", []), ensure_ascii=False)
    synth_prompt = (
        f"任务：{lab['title']}，阶段列表：{json.dumps(stages, ensure_ascii=False)}\n"
        f"确定性压测：passed={sandbox_passed}, rules={sandbox_rules}\n"
        f"总行数：{total_lines}\n"
        f"带行号代码：\n{numbered_code}\n\n"
        f"业务契约专员初筛的实习生个人能力短板（请据此精炼）：{proc_gaps_hint}\n"
        f"总审仲裁 Agent 交叉质证结论：\n{arbiter_text or json.dumps(specialist_reports, ensure_ascii=False)}\n\n"
        "请严格按如下 json 输出最终裁决（不要算加权总分，后端会确定性算分）：\n"
        "{\n"
        f'  "stage_scores": {json.dumps(stages_schema, ensure_ascii=False)},\n'
        '  "project_defects": [\n'
        '    {"line": 1, "severity": "redline | warning | info", "rule_code": "...", "title": "...", "plain_explanation": "..."}\n'
        "  ],\n"
        '  "personal_gaps": ["仅针对实习生本人的工程思维/流程短板（1-3条），严禁写入对专员Agent的批评、误报驳回或仲裁过程"],\n'
        '  "hit_norm_codes": ["..."],\n'
        '  "arbitration_summary": "一句话说明如何综合三位专员并驳回/采纳意见",\n'
        '  "dismissed_false_positives": ["被总审驳回的误报点（可为空数组）"],\n'
        '  "architect_summary": "一句话总评"\n'
        "}"
    )
    synth_res = call_chat_json(static_prefix, synth_prompt, "总审结构化合成 (Arbiter-JSON)", session_id, budget_cny)
    arb_latency = int((time.perf_counter() - t_arb) * 1000)

    if synth_res["ok"] and isinstance(synth_res["data"], dict):
        d = synth_res["data"]
        raw_scores = d.get("stage_scores", {})
        cleaned_scores = {}
        for idx, s in enumerate(stages):
            base_val = raw_scores.get(s, 86 if sandbox_passed else 52)
            try:
                num = float(base_val)
            except (TypeError, ValueError):
                num = 86.0 if sandbox_passed else 52.0
            if not sandbox_passed and idx in (1, 2):
                num = min(num, 58.0)
            cleaned_scores[s] = clamp_score(num)

        defects = []
        for item in d.get("project_defects", [])[:6]:
            if not isinstance(item, dict):
                continue
            defects.append(
                {
                    "line": _validate_line_no(item.get("line", 1), total_lines),
                    "severity": item.get("severity", "warning")
                    if item.get("severity") in ("redline", "warning", "info")
                    else "warning",
                    "rule_code": str(item.get("rule_code", "ENG-01")),
                    "title": str(item.get("title", "工程规范待优化")),
                    "plain_explanation": str(item.get("plain_explanation", "")),
                }
            )

        arb_summary = str(d.get("arbitration_summary", "总审仲裁已综合 3 位专员意见并完成压测实据对齐。"))
        dismissed = [str(x) for x in d.get("dismissed_false_positives", [])[:4]]
        agent_trace = [
            {
                "agent_name": r["agent_name"],
                "role_badge": r["role_badge"],
                "parallel_group": r["parallel_group"],
                "model": r["model"],
                "tools_called": r["tools_called"],
                "latency_ms": r["latency_ms"],
                "conclusion": r["summary"],
                "offline_fallback": r["offline_fallback"],
            }
            for r in specialist_reports
        ]
        agent_trace.append(
            {
                "agent_name": "总审仲裁 Agent (Arbiter)",
                "role_badge": "⚖️ 冲突仲裁",
                "parallel_group": "arbiter_reflection",
                "model": "deepseek-reasoner + chat" if arbiter_reasoner.get("ok") else "deepseek-chat",
                "tools_called": [
                    {"tool": "cross_examine_specialists", "args": {"count": 3}, "summary": f"驳回误报 {len(dismissed)} 项"},
                ],
                "latency_ms": arb_latency,
                "conclusion": arb_summary,
                "offline_fallback": False,
            }
        )

        all_hit_codes = set(str(c) for c in d.get("hit_norm_codes", []))
        all_hit_codes.update(sandbox_rules)
        for r in specialist_reports:
            all_hit_codes.update(str(c) for c in r.get("hit_norm_codes", []))

        return {
            "stage_scores": cleaned_scores,
            "project_defects": defects,
            "personal_gaps": _clean_personal_gaps(
                d.get("personal_gaps", []),
                proc_rep.get("personal_gaps", []),
            ),
            "hit_norm_codes": sorted(all_hit_codes),
            "architect_summary": str(d.get("architect_summary", arb_summary)),
            "arbitration_summary": arb_summary,
            "dismissed_false_positives": dismissed,
            "reasoning_excerpt": reasoning_excerpt,
            "agent_trace": agent_trace,
            "offline_fallback": False,
        }

    # Offline fallback still keeps genuine specialist tool traces + deterministic arbiter synthesis
    fallback = offline_fallback_fn()
    fallback["arbitration_summary"] = (
        "[离线降级] 总审仲裁已汇集 3 位专员本地工具检测结果，并依据隔离压测实据完成终局裁决。"
    )
    fallback["dismissed_false_positives"] = []
    fallback["agent_trace"] = [
        {
            "agent_name": r["agent_name"],
            "role_badge": r["role_badge"],
            "parallel_group": r["parallel_group"],
            "model": r["model"],
            "tools_called": r["tools_called"],
            "latency_ms": r["latency_ms"],
            "conclusion": r["summary"],
            "offline_fallback": True,
        }
        for r in specialist_reports
    ]
    fallback["agent_trace"].append(
        {
            "agent_name": "总审仲裁 Agent (Arbiter)",
            "role_badge": "⚖️ 冲突仲裁",
            "parallel_group": "arbiter_reflection",
            "model": "deterministic-arbiter (离线降级)",
            "tools_called": [{"tool": "cross_examine_specialists", "args": {"count": 3}, "summary": f"压测={sandbox_passed}"}],
            "latency_ms": arb_latency,
            "conclusion": fallback["arbitration_summary"],
            "offline_fallback": True,
        }
    )
    return fallback
