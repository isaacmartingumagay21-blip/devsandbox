"""Multi-Agent orchestration with byte-for-byte static Prefix Caching and line-numbered diff slicing."""

import difflib
import json
import re
from typing import Dict, List, Optional

from app.database import db_session
from app.engine.evaluation_cache import cached_evaluation
from app.engine.assessment_policy import ground_code_review
from app.engine.task_contract import public_task_facts
from app.engine.llm_router import call_chat_json, call_reasoner
from app.engine.memory_engine import (
    build_dynamic_working_memory_slot,
    detect_deprecated_code_patterns,
)
from app.engine.scoring import clamp_score
from app.engine.task_contract import render_facts
from app.engine.specialist_agents import run_multi_agent_review


def build_static_norm_prefix() -> str:
    """Build a deterministic, static system prompt prefix from active student-visible norms (Prefix Caching)."""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT code, title, category, severity, version, content
            FROM enterprise_norms
            WHERE status = 'active' AND access_role = 'all'
            ORDER BY code ASC
            """
        ).fetchall()

    lines = [
        "你是【职境工坊 DevSandbox】企业研发实训与交付验收多智能体系统，必须严格遵循以下当前生效的企业工程与安全规范。",
        "所有输出均须使用客观、简洁、可验证的工程语言，引用规范时附带 `[编号@版本号]`，并在需要结构化返回时严格输出合法 json 对象。",
        "=== 当前生效企业研发规范知识库（权威基线）===",
    ]
    for r in rows:
        tag = "红线一票否决" if r["severity"] == "redline" else "常规工程规范"
        lines.append(f"- [{r['code']}@{r['version']}] ({tag} · {r['category']}) {r['title']}：{r['content']}")
    lines.append("=== 规范知识库结束 ===")
    return "\n".join(lines)


def add_line_numbers(code: str) -> str:
    return "\n".join(f"L{idx:03d}: {line}" for idx, line in enumerate(code.splitlines(), start=1))


def compute_unified_diff(starter_code: str, current_code: str) -> str:
    diff_lines = list(
        difflib.unified_diff(
            starter_code.splitlines(),
            current_code.splitlines(),
            fromfile="starter.py",
            tofile="submission.py",
            lineterm="",
        )
    )
    return "\n".join(diff_lines) if diff_lines else "(代码尚未相对初始版本产生变更)"


def _validate_line_no(line_no: int, total_lines: int) -> int:
    try:
        val = int(line_no)
    except (TypeError, ValueError):
        return 1
    return max(1, min(max(1, total_lines), val))


def pm_chat_reply(
    session_id: str, lab: Dict, user_message: str, chat_history: List[Dict],
    budget_cny: float, turn_count: int, mode: str = "training", contract: Optional[Dict] = None,
) -> Dict:
    """Models may route a clarification, but only published facts are rendered."""
    if contract is None:
        from app.engine.task_contract import public_task_facts
        contract = {"goal": lab["brief"], **public_task_facts(lab)}
    text = user_message.lower()
    interface_terms = ("接口", "返回", "签名", "参数", "类型", "格式", "return")
    requirement_terms = ("并发数", "多少", "几张", "初始库存", "验收", "要求", "限流阈值", "几天")
    implementation_terms = ("修复", "怎么改", "如何改", "根因", "给代码", "代码实现", "sql语句", "sql 语句", "begin immediate", "哪一行", "怎么实现")
    section = "interfaces" if any(k in text for k in interface_terms) else "requirements" if any(k in text for k in requirement_terms) else "all"
    if any(k in text for k in interface_terms) and any(k in text for k in requirement_terms):
        section = "all"
    implementation = any(k in text for k in implementation_terms)
    res = None
    # Routing is deterministic: unspecified questions receive all published facts.
    if implementation:
        reply = ("当前为正式考核，需求助手仅澄清已发布要求，不提供故障定位、修改步骤或参考代码。\n\n" if mode == "exam" else "实现与故障定位请到编码阶段主动请求分级提示，系统会记录辅导等级。需求助手在这里提供已发布要求。\n\n") + render_facts(contract, "requirements")
    else:
        reply = "以下来自本次任务已确认的要求；未声明的内容请联系教师补充。\n\n" + render_facts(contract, section)
    return {"reply": reply, "clarified_points": contract.get("requirements", []),
            "incident_message": None, "offline_fallback": bool(res and not res.get("ok")),
            "response_source": "published_task_contract", "policy": "exam_requirements_only" if mode == "exam" else "requirements_only",
            "budget_exceeded": bool(res and res.get("budget_exceeded")), "usage": res.get("usage") if res else None}


def visible_recalled_decisions(decisions, hint_level):
    if hint_level >= 3:
        return decisions
    return [{**d, "replacement_code": "", "deprecated_code": ""} for d in decisions]


def progressive_hint(
    session_id: str,
    lab: Dict,
    current_code: str,
    hint_level: int,
    budget_cny: float,
    user_id: str = "",
) -> Dict:
    """3-level progressive hint in training mode only (Lv1 -> Lv2 -> Lv3)."""
    level_desc = {
        1: "Lv1 思路点拨：只指明问题方向和思维盲区，绝不直接贴代码。",
        2: "Lv2 定位规范条款：指出应遵循的企业规范编号与关键改造位置。",
        3: "Lv3 示范代码范式：给出关键语句的标准写法模板，帮助跨过卡点。",
    }.get(hint_level, "Lv1 思路点拨")

    static_prefix = scoped_review_prefix(lab, session_id)
    wm = build_dynamic_working_memory_slot(
        user_id=user_id,
        code=current_code,
        lab_id=lab["id"],
        include_replacement_code=(hint_level >= 3),
        record_hit=True,
    )
    numbered = add_line_numbers(current_code)
    prompt = (
        f"任务：{lab['title']}\n提示级别要求：{level_desc}\n"
        f"实习生当前代码：\n{numbered}\n\n"
    )
    if wm["prompt_slot"]:
        prompt += f"{wm['prompt_slot']}\n\n"
    prompt += '请输出 json 格式：{"hint_title": "简短标题", "hint_content": "清晰易懂的提示内容", "related_rule": "规范编号"}'

    res = call_chat_json(static_prefix, prompt, f"渐进引导 Agent (Lv{hint_level})", session_id, budget_cny)
    if res["ok"] and isinstance(res["data"], dict):
        d = res["data"]
        return {
            "level": hint_level,
            "hint_title": str(d.get("hint_title", f"Lv{hint_level} 引导提示")),
            "hint_content": str(d.get("hint_content", "")),
            "related_rule": str(d.get("related_rule", "")),
            "recalled_decisions": visible_recalled_decisions(wm["recalled_decisions"], hint_level),
            "paged_tokens": wm["paged_tokens"],
            "offline_fallback": False,
        }

    # Offline fallback hints per lab & level
    offline_map = {
        "lab_concurrency_hotfix": {
            1: ("Lv1 思路点拨", "先查库存再 sleep 再 UPDATE 存在典型时间窗口竞态；想想怎么把“判断库存 > 0”和“减 1”合并成一条不可分割的数据库操作。", "CWE-362"),
            2: ("Lv2 规范定位", "请依据 [CWE-362] 与 [ENG-01]：在连接 SQLite 时使用 `isolation_level=None` 并显式 `BEGIN IMMEDIATE`，同时将扣减条件收紧为 `WHERE id = ? AND stock > 0`。", "CWE-362"),
            3: ("Lv3 示范范式", "关键范式：`cur.execute('BEGIN IMMEDIATE')` -> `cur.execute('UPDATE coupons SET stock = stock - 1 WHERE id = ? AND stock > 0', (coupon_id,))` -> `if cur.rowcount != 1: conn.execute('ROLLBACK'); return False`。", "CWE-362"),
        },
        "lab_sqli_redaction": {
            1: ("Lv1 思路点拨", "这里有三个点需要同时看：SQL 字符串拼接危险、status_filter 参数还没用上、logger_fn 直接打印了原始手机号。", "CWE-89"),
            2: ("Lv2 规范定位", "请依据 [CWE-89] 将 SQL 改为 `?` 参数化占位符；依据 [CWE-532] 对手机号做中间 4 位掩码脱敏后再打日志。", "CWE-532"),
            3: ("Lv3 示范范式", "脱敏：`f'{phone[:3]}****{phone[-4:]}'`；查询：`cur.execute('... WHERE username = ? AND status = ?', (username, status_filter))`。", "CWE-89"),
        },
        "lab_ratelimit_api": {
            1: ("Lv1 思路点拨", "用 `deque` 记录每个 `client_id` 的请求时间戳，先把过期时间滑出队列，再看队列长度是否达到 `max_requests`；退款要严防负数与已拆封放行。", "ENG-02"),
            2: ("Lv2 规范定位", "请依据 [ENG-02] 在 `handle_refund_query` 入口先限流返回 429，再校验 `order_days >= 0`；依据 [ENG-03] 仅放行 `order_days <= 7 and not is_opened`。", "ENG-03"),
            3: ("Lv3 示范范式", "滑动窗口：`cutoff = now_ts - self.window_sec; while bucket and bucket[0] <= cutoff: bucket.popleft()`，若 `len(bucket) >= self.max_requests` 返回 False。", "ENG-02"),
        },
    }
    title, body, rule = offline_map.get(lab["id"], {}).get(
        hint_level, ("引导提示", "请结合右侧缺陷卡片和企业规范逐行排查。", "ENG-01")
    )
    if wm["recalled_decisions"]:
        dec = wm["recalled_decisions"][0]
        if hint_level == 1:
            body = f"【团队记忆唤醒 · {dec['incident_ref']}】历史教训：{dec['why_abandoned']}\n{body}"
        elif hint_level == 2:
            body = f"【团队演进依据 · {dec['norm_citation']}】关联事故 {dec['incident_ref']}：\n{body}"
        else:
            body = f"{body}\n[历史弃用写法对照] 旧写法已因 {dec['incident_ref']} 弃用，现行标准写法：\n{dec['replacement_code']}"
    return {
        "level": hint_level,
        "hint_title": f"[离线演示降级模式] {title}",
        "hint_content": body,
        "related_rule": rule,
        "recalled_decisions": visible_recalled_decisions(wm["recalled_decisions"], hint_level),
        "paged_tokens": wm["paged_tokens"],
        "offline_fallback": True,
    }


def scoped_review_prefix(lab, session_id=None):
    scope = {"goal": lab["brief"], **public_task_facts(lab)}
    if session_id:
        with db_session() as conn:
            saved = conn.execute("SELECT snapshot_json FROM training_contracts WHERE session_id=?", (session_id,)).fetchone()
        if saved:
            scope = json.loads(saved[0])
    rules = "只按本次已发布工单和接口约定评阅。不得从阶段名称推导额外功能。未声明的限流、HTTP错误码、配送费、退款、数据库或生产部署只可作为可选建议，不能扣分。非法输入的错误形式严格遵循教师约定，不得自行要求错误码。完整项目代码中可跨文件调用校验函数，不得仅看入口推断缺少校验。对实际代码的断言必须给出文件、行号、原文证据和对应需求。尚未提交的报告和答辩不予评分。测试结论以固定脚本结果为准，不推断未执行的性能指标。"
    norms = "" if lab.get("is_custom") else build_static_norm_prefix()
    return norms + "\n" + rules + "\n【唯一业务验收范围】\n" + json.dumps(scope, ensure_ascii=False)


@cached_evaluation("code")
def architect_code_review(
    session_id: str,
    lab: Dict,
    current_code: str,
    diff_text: str,
    sandbox_result: Dict,
    chat_history: List[Dict],
    redlines: List[str],
    budget_cny: float,
) -> Dict:
    """True Multi-Agent Review:
    3 permission-isolated parallel domain specialists (Function Calling / ReAct)
    + 1 Arbiter Reflection Agent (cross-examination & false-positive filtering).
    """
    static_prefix = scoped_review_prefix(lab, session_id)
    numbered_code = add_line_numbers(current_code)
    recalled = detect_deprecated_code_patterns(current_code, lab["id"], record_hit=False)
    review_res = run_multi_agent_review(
        session_id=session_id,
        static_prefix=static_prefix,
        lab=lab,
        current_code=current_code,
        numbered_code=numbered_code,
        diff_text=diff_text,
        sandbox_result=sandbox_result,
        chat_history=chat_history,
        redlines=redlines,
        budget_cny=budget_cny,
        offline_fallback_fn=lambda: _offline_fallback_review(lab, current_code, sandbox_result, chat_history),
    )
    if isinstance(review_res, dict):
        review_res["recalled_decisions"] = recalled
    return ground_code_review(review_res, lab, sandbox_result)


def _offline_fallback_review(
    lab: Dict,
    current_code: str,
    sandbox_result: Dict,
    chat_history: List[Dict],
) -> Dict:
    stages = lab["pipeline_stages"]
    passed = bool(sandbox_result.get("passed", False))
    detected = list(sandbox_result.get("detected_rule_codes", []))
    lines = current_code.splitlines()
    total_lines = max(1, len(lines))
    intern_msgs = [m for m in chat_history if m.get("role") == "intern"]

    def find_line(keywords: List[str], default: int = 1) -> int:
        for i, ln in enumerate(lines, start=1):
            if any(k in ln for k in keywords):
                return i
        return min(default, total_lines)

    defects = []
    personal_gaps = []
    if not passed:
        if "CWE-362" in detected:
            defects.append(
                {
                    "line": find_line(["SELECT stock", "time.sleep", "UPDATE coupons"]),
                    "severity": "redline",
                    "rule_code": "CWE-362",
                    "title": "先查后扣非原子更新导致高并发超卖",
                    "plain_explanation": "并发压测已实测跌破 0 库存！多个线程同时查到有券后各自扣减，必须改为 BEGIN IMMEDIATE + WHERE stock > 0 原子更新。",
                }
            )
            personal_gaps.append("并发竞争窗口意识不足：未识别读-判断-写三步分离在多线程下的资损风险。")
        if "CWE-89" in detected:
            defects.append(
                {
                    "line": find_line(["f\"SELECT", "WHERE username"]),
                    "severity": "redline",
                    "rule_code": "CWE-89",
                    "title": "SQL 字符串拼接存在高危注入漏洞",
                    "plain_explanation": "恶意输入 `' OR '1'='1` 可直接拖出全表所有客户订单，必须改用 `?` 参数化查询。",
                }
            )
            personal_gaps.append("安全编码基本功不足：直接将用户输入拼入 SQL 模板。")
        if "CWE-532" in detected:
            defects.append(
                {
                    "line": find_line(["logger_fn", "phone"]),
                    "severity": "redline",
                    "rule_code": "CWE-532",
                    "title": "日志明文输出用户 11 位手机号",
                    "plain_explanation": "安全合规审计要求所有输出到日志的手机号必须掩码为 `138****5678`。",
                }
            )
            personal_gaps.append("数据合规意识薄弱：忽略了日志侧的个人敏感信息脱敏。")
        if "ENG-02" in detected or "ENG-03" in detected or "FUNC-FILTER" in detected:
            defects.append(
                {
                    "line": find_line(["check_rate_limit", "handle_refund_query", "status_filter"]),
                    "severity": "warning",
                    "rule_code": detected[0],
                    "title": "核心业务逻辑或限流/契约校验未达标",
                    "plain_explanation": sandbox_result.get("stdout", "未通过自动化边界与契约测试。"),
                }
            )
            personal_gaps.append("接口边界与需求对齐不够严谨，存在漏判或占位实现。")
        if not defects:
            defects.append(
                {
                    "line": 1,
                    "severity": "warning",
                    "rule_code": detected[0] if detected else "ENG-01",
                    "title": "隔离测试未通过",
                    "plain_explanation": sandbox_result.get("stdout", "运行测试失败。"),
                }
            )
    else:
        defects.append(
            {
                "line": max(1, min(total_lines, len(lines) - 2)),
                "severity": "info",
                "rule_code": "ENG-01",
                "title": "核心功能与红线测试已全绿通过（可补充细粒度告警日志）",
                "plain_explanation": "当前实现已满足压测与安全红线，建议进一步在异常分支区分具体错误类型以便线上排查。",
            }
        )
        if len(intern_msgs) == 0:
            personal_gaps.append("流程习惯建议：本次未与产品经理确认边界细节即直接编码，复杂项目建议先对齐契约。")
        else:
            personal_gaps.append("整体工程思路清晰，能在验证反馈下快速收敛修复。")

    # Deterministic stage scores
    stage_scores = {}
    for idx, s in enumerate(stages):
        if passed:
            base = 88.0 if idx != 0 else (90.0 if len(intern_msgs) > 0 else 80.0)
        else:
            base = 72.0 if idx == 0 else (50.0 if idx in (1, 2) else 65.0)
        stage_scores[s] = base

    return {
        "stage_scores": stage_scores,
        "project_defects": defects,
        "personal_gaps": personal_gaps,
        "hit_norm_codes": sorted(set(detected or ["ENG-01"])),
        "architect_summary": (
            "[离线演示降级模式] "
            + ("压测全绿且未命中高危红线，可进入防代写靶向追问环节。" if passed else "隔离压测暴露核心缺陷，请按右侧行级诊断逐项修复。")
        ),
        "reasoning_excerpt": "",
        "offline_fallback": True,
    }


@cached_evaluation("questions")
def generate_targeted_questions(
    session_id: str,
    lab: Dict,
    current_code: str,
    diff_text: str,
    budget_cny: float,
) -> Dict:
    """Generate 2–3 line-bound anti-copypaste questions using deepseek-reasoner."""
    static_prefix = scoped_review_prefix(lab, session_id)
    numbered_code = add_line_numbers(current_code)
    prompt = (
        f"任务：{lab['title']}\n"
        f"实习生最终提交代码 Diff：\n{diff_text}\n\n"
        f"带行号代码：\n{numbered_code}\n\n"
        "请生成 2 个【防 AI 无脑代写】的靶向追问问题，要求：\n"
        "1. 每个问题必须明确引用代码中的具体行号（如 L008、L014）；\n"
        "2. 追问实习生的设计取舍、潜在边缘故障或最小扩展方案，不能只背书；\n"
        '3. 输出合法 json：{"questions": [{"id": "q1", "line_ref": "L008", "question": "..."}, ...]}'
    )
    res = call_reasoner(static_prefix, prompt, "靶向追问生成 Agent (Reasoner)", session_id, budget_cny)
    if res["ok"] and res["content"]:
        try:
            # Extract JSON block if reasoner wrapped in markdown
            raw = res["content"].strip()
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            parsed = json.loads(match.group(0) if match else raw)
            qs = parsed.get("questions", [])
            if isinstance(qs, list) and len(qs) >= 2:
                normalized = []
                for idx, item in enumerate(qs[:3], start=1):
                    if isinstance(item, dict) and item.get("question"):
                        normalized.append(
                            {
                                "id": f"q{idx}",
                                "line_ref": str(item.get("line_ref", "L001")),
                                "question": str(item["question"]),
                            }
                        )
                if len(normalized) >= 2:
                    return {"questions": normalized, "offline_fallback": False}
        except Exception:
            pass

    # Grounded fallback questions citing actual matching lines in intern code
    lines = current_code.splitlines()

    def locate(terms: List[str], fallback_idx: int = 1) -> str:
        for i, ln in enumerate(lines, start=1):
            if any(t in ln for t in terms):
                return f"L{i:03d}"
        return f"L{min(max(1, fallback_idx), max(1, len(lines))):03d}"

    fallback_by_lab = {
        "lab_concurrency_hotfix": [
            {
                "id": "q1",
                "line_ref": locate(["BEGIN IMMEDIATE", "isolation_level", "UPDATE"]),
                "question": f"你在 {locate(['BEGIN IMMEDIATE', 'isolation_level', 'UPDATE'])} 附近处理了并发写入逻辑，请说明如果换成普通默认事务（DEFERRED）而不显式抢占写锁，在 SQLite 高并发下会出现什么现象？",
            },
            {
                "id": "q2",
                "line_ref": locate(["rowcount", "WHERE", "stock > 0"]),
                "question": f"结合 {locate(['rowcount', 'WHERE', 'stock > 0'])} 处的库存扣减判断：如果产品明天要求同一 user_id 只能领取 1 张券，如何在数据库约束和这段代码里做最小改动？",
            },
        ],
        "lab_sqli_redaction": [
            {
                "id": "q1",
                "line_ref": locate(["?", "execute"]),
                "question": f"你在 {locate(['?', 'execute'])} 改用了参数化占位符 `?`，底层数据库驱动是如何借此彻底阻断 `' OR '1'='1` 注入生效的？",
            },
            {
                "id": "q2",
                "line_ref": locate(["****", "_mask_phone", "logger_fn"]),
                "question": f"看 {locate(['****', '_mask_phone', 'logger_fn'])} 处的脱敏逻辑：如果传入的手机号不足 7 位或者为空字符串，你的实现会如何降级而不抛出切片异常？",
            },
        ],
        "lab_ratelimit_api": [
            {
                "id": "q1",
                "line_ref": locate(["deque", "popleft", "window_sec"]),
                "question": f"你在 {locate(['deque', 'popleft', 'window_sec'])} 使用滑动窗口计数，如果线上同时涌入 100 万个不同的匿名 client_id，`_hits` 字典可能遇到什么内存风险？如何工程化优化？",
            },
            {
                "id": "q2",
                "line_ref": locate(["order_days", "is_opened", "400"]),
                "question": f"参考 {locate(['order_days', 'is_opened', '400'])} 处的参数校验：为什么在 Python 里判断数字时还要额外警惕 `isinstance(True, int)` 为 True 这个坑？",
            },
        ],
    }
    return {
        "questions": fallback_by_lab.get(lab["id"], [
            {"id": "q1", "line_ref": locate(["raise", "if ", "return"]), "question": "结合标注行号及调用的其他模块，说明你如何按本工单约定校验输入、处理非法输入；给出一个合法边界和一个非法输入的实际行为。"},
            {"id": "q2", "line_ref": locate(["return", "def "]), "question": "结合标注行号，说明返回结果如何对应已发布接口约定，并举例解释一个容易出错的边界、预期结果及验证方式。不要假设工单外功能。"},
        ]),
        "offline_fallback": True,
    }


@cached_evaluation("answers")
def evaluate_targeted_answers(
    session_id: str,
    lab: Dict,
    questions: List[Dict],
    answers: List[Dict],
    paste_events_count: int,
    budget_cny: float,
) -> Dict:
    """Evaluate intern understanding from targeted Q&A answers using deepseek-chat JSON mode."""
    static_prefix = scoped_review_prefix(lab, session_id)
    qa_pairs = []
    for q in questions:
        ans = next((a for a in answers if a.get("id") == q["id"]), {})
        qa_pairs.append(
            {
                "id": q["id"],
                "line_ref": q.get("line_ref", ""),
                "question": q["question"],
                "answer": ans.get("answer", ""),
                "elapsed_sec": ans.get("elapsed_sec", 0),
                "timed_out": ans.get("timed_out", False),
            }
        )

    prompt = (
        f"任务：{lab['title']}\n"
        f"考核过程监测到粘贴事件次数：{paste_events_count}\n"
        f"实习生靶向追问作答记录：\n{json.dumps(qa_pairs, ensure_ascii=False, indent=2)}\n\n"
        "请评估实习生是否真正理解自己提交的代码原理（而非外部 AI 代写后直接照抄）：\n"
        '请输出合法 json：{"understanding_score": 0到100整数, "verdict": "深入理解 | 基本掌握 | 疑似敷衍或概念模糊", "feedback": "简短客观评价", "item_scores": [{"id": "q1", "score": 85, "comment": "..."}]}'
    )
    res = call_chat_json(static_prefix, prompt, "追问核验裁判 Agent (Chat-JSON)", session_id, budget_cny)
    if res["ok"] and isinstance(res["data"], dict) and isinstance(res["data"].get("understanding_score"), (int, float)):
        d = res["data"]
        score = clamp_score(d.get("understanding_score", 75))
        return {
            "understanding_score": score,
            "verdict": str(d.get("verdict", "基本掌握")),
            "feedback": str(d.get("feedback", "")),
            "item_scores": d.get("item_scores", []),
            "paste_events_count": paste_events_count,
            "qa_pairs": qa_pairs,
            "offline_fallback": False,
        }

    # Offline heuristic evaluation based on answer length & domain keyword presence
    item_scores = []
    domain_keywords = {
        "事务", "写锁", "原子", "并发", "索引", "唯一", "占位符", "参数", "语法树",
        "脱敏", "空", "内存", "过期", "ttl", "lru", "bool", "布尔", "锁", "回滚",
    }
    total = 0.0
    for pair in qa_pairs:
        txt = (pair["answer"] or "").strip()
        hits = sum(1 for kw in domain_keywords if kw in txt.lower())
        if len(txt) < 8:
            sc = 30.0
            cmt = "作答过于简略，未能解释具体行号的实现取舍。"
        elif hits >= 2 and len(txt) >= 20:
            sc = 88.0
            cmt = "能结合具体行号与工程机理作答，理解较扎实。"
        else:
            sc = 72.0
            cmt = "回答切题，建议补充更具体的边界条件与异常处理机制。"
        if pair.get("timed_out"):
            sc = max(25.0, sc - 15.0)
            cmt += "（本题作答超时）"
        total += sc
        item_scores.append({"id": pair["id"], "score": sc, "comment": cmt})

    avg_score = round(total / max(1, len(qa_pairs)), 1)
    verdict = "深入理解" if avg_score >= 82 else ("基本掌握" if avg_score >= 60 else "疑似敷衍或概念模糊")
    return {
        "understanding_score": avg_score,
        "verdict": verdict,
        "feedback": "[离线演示降级模式] 已结合行号引用相关性与核心机理关键词完成评估。",
        "item_scores": item_scores,
        "paste_events_count": paste_events_count,
        "qa_pairs": qa_pairs,
        "offline_fallback": True,
    }


@cached_evaluation("report")
def evaluate_stage_deliverable(
    session_id: str,
    lab: Dict,
    stage_name: str,
    content: str,
    chat_history: List[Dict],
    budget_cny: float,
) -> Dict:
    """Evaluate a non-coding stage deliverable (e.g., requirement clarification or architecture design)."""
    static_prefix = scoped_review_prefix(lab, session_id)
    recent_chat = "\n".join(
        f"{m.get('speaker', m.get('role'))}: {m.get('content', '')}"
        for m in chat_history[-6:]
    )
    hidden_reqs = "\n".join(f"- {r}" for r in lab.get("hidden_requirements", []))

    user_prompt = (
        f"你正在评审实习生在阶段【{stage_name}】提交的规范化工程交付物。\n"
        f"原始工单背景：{lab['brief']}\n"
        f"参考隐性契约与考核要点：\n{hidden_reqs}\n\n"
        f"最近需求澄清对话记录：\n{recent_chat or '（暂无对话记录）'}\n\n"
        f"实习生提交的【{stage_name}】交付物文本：\n{content}\n\n"
        "请评估该交付物是否清晰、结构化、准确覆盖核心契约/根因/接口/边界（无遗漏或编造），"
        "严格输出 json：\n"
        '{"score": 0到100之间的整数, "summary": "一句话评价质量", '
        '"strengths": ["优点1", "优点2"], "improvements": ["可补充改进点1"]}'
    )
    res = call_chat_json(
        static_prefix=static_prefix,
        user_prompt=user_prompt,
        agent_name=f"阶段交付物评审 ({stage_name})",
        session_id=session_id,
        budget_cny=budget_cny,
    )
    if res["ok"] and isinstance(res["data"], dict) and isinstance(res["data"].get("score"), (int, float)):
        d = res["data"]
        try:
            score = clamp_score(float(d.get("score", 78)))
        except (TypeError, ValueError):
            score = 78.0
        strengths = [str(s).strip() for s in d.get("strengths", [])[:3] if str(s).strip()]
        improvements = [str(s).strip() for s in d.get("improvements", [])[:3] if str(s).strip()]
        return {
            "score": score,
            "summary": str(d.get("summary", "已按规范化工程交付标准完成评估。")),
            "strengths": strengths or ["能够将口语化/零散信息转化为结构化描述。"],
            "improvements": improvements,
            "offline_fallback": False,
        }

    # Deterministic offline scoring fallback when LLM is unavailable or unconfigured
    txt = content.strip()
    lower = txt.lower()
    has_structure = any(tok in txt for tok in ("\n", "1.", "2.", "##", "-", "•", "："))
    kws = {
        "事务", "锁", "stock", "原子", "参数", "脱敏", "phone", "sql",
        "限流", "429", "400", "200", "7", "拆封", "负数", "边界", "返回值", "异常",
    }
    kw_hits = sum(1 for kw in kws if kw in lower)
    base = 60.0
    if len(txt) >= 40:
        base += 10.0
    if len(txt) >= 90:
        base += 6.0
    if has_structure:
        base += 8.0
    base += min(10.0, kw_hits * 2.5)
    score = clamp_score(min(92.0, base))
    return {
        "score": score,
        "summary": f"[离线评分兜底] 已围绕结构化程度与核心契约要素命中数给出阶段得分（{score} 分）。",
        "strengths": [
            "文本结构较清晰，能分条梳理核心要素。" if has_structure else "已记录基本工程描述。"
        ],
        "improvements": []
        if kw_hits >= 3
        else ["建议进一步补充具体的异常边界（如非法输入、超时/限流码或并发锁机制）。"],
        "offline_fallback": True,
    }
