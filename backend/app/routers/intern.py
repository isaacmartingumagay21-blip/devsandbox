"""Intern workbench endpoints: labs, sessions, PM chat, progressive hints, submission & anti-copypaste Q&A."""

import json
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException

from app.config import ISOLATION_LABEL
from app.data.labs import (
    PROJECT_STATE_PIPELINES,
    get_all_labs_dict,
    get_lab_by_id,
    lab_contract_summary,
    primary_file_path,
    workspace_files,
)
from app.database import db_session, new_id, utc_now_iso
from app.engine.auth import get_current_user, require_intern
from app.engine.task_access import require_task_access, visible_lab_ids
from app.engine.agents import (
    architect_code_review,
    compute_unified_diff,
    evaluate_stage_deliverable,
    evaluate_targeted_answers,
    generate_targeted_questions,
    pm_chat_reply,
    visible_recalled_decisions,
    progressive_hint,
)
from app.engine.llm_router import get_session_telemetry, record_token_ledger
from app.engine.memory_engine import (
    detect_deprecated_code_patterns,
    get_intern_memory_state,
    record_submission_memory_lifecycle,
)
from app.engine.sandbox import run_isolated_harness
from app.engine.memory_learning import invalidate_session_knowledge
from app.engine.training_workstations import build_workstations, evidence_package
from app.engine.question_context import question_context
from app.engine.scoring import (
    persist_assessment,
    compute_score_delta,
    current_delivery_report,
    required_report_stages,
    compute_weighted_score,
    evaluate_delivery_gate,
    generate_certificate_fingerprint,
)
from app.engine.zero_token_gate import run_zero_token_gate
from app.schemas import (
    ChatRequest,
    JoinTaskRequest,
    HintRequest,
    StageDeliverableRequest,
    StartSessionRequest,
    SubmitCodeRequest,
    TargetedQASubmitRequest,
)

router = APIRouter(
    prefix="/api/intern",
    tags=["intern"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/labs")
def list_labs(current_user: Dict = Depends(get_current_user)) -> Dict:
    labs_out = []
    visible = visible_lab_ids(current_user)
    for lab in get_all_labs_dict().values():
        if lab.get("archived"):
            continue
        if lab.get("is_custom") and lab["id"] not in visible:
            continue
        summary = lab_contract_summary(lab)
        labs_out.append(
            {
                "id": lab["id"],
                "title": lab["title"],
                "project_state": lab["project_state"],
                "state_label": lab["state_label"],
                "pipeline_stages": lab["pipeline_stages"],
                "default_weights": lab["default_weights"],
                "brief": lab["brief"],
                "incident_logs": lab["incident_logs"],
                "project_files": workspace_files(lab),
                "is_custom": bool(lab.get("is_custom", False)),
                "entry_file": summary["entry_file"],
                "required_symbols": summary["required_symbols"],
                "defined_symbols": summary["defined_symbols"],
                "interface_signatures": summary["interface_signatures"],
                "contract_notes": summary["contract_notes"],
            }
        )
    return {"labs": labs_out, "pipelines": PROJECT_STATE_PIPELINES}


@router.get("/tasks/by-code/{invite_code}")
def get_task_by_invite_code(invite_code: str) -> Dict:
    code = invite_code.strip().upper()
    if not code:
        raise HTTPException(status_code=400, detail="请输入考核口令。")
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE UPPER(invite_code) = ? ORDER BY created_at DESC LIMIT 1",
            (code,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"未找到口令 `{code}` 对应的实训/考核任务，请核对后重试。")
    item = dict(row)
    item["weights"] = json.loads(item.pop("weights_json"))
    item["redlines"] = json.loads(item.pop("redlines_json"))
    lab = get_lab_by_id(item["lab_id"]) or {}
    item["state_label"] = lab.get("state_label", item["project_state"])
    item["pipeline_stages"] = lab.get("pipeline_stages", [])
    return {"task": item}


@router.post("/tasks/join")
def join_task(req: JoinTaskRequest, current_user: Dict = Depends(require_intern)) -> Dict:
    if current_user["role"] != "intern":
        raise HTTPException(status_code=403, detail="请使用学生账号领取任务。")
    result = get_task_by_invite_code(req.invite_code)
    with db_session() as conn:
        conn.execute("INSERT OR IGNORE INTO task_memberships(user_id,task_id,joined_at) VALUES (?,?,?)",
                     (current_user["id"], result["task"]["id"], utc_now_iso()))
    return result


@router.get("/sessions")
def list_my_sessions(current_user: Dict = Depends(get_current_user)) -> Dict:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT s.id AS session_id, s.task_id, s.mode, s.status, s.latest_score,
                   s.supervisor_decision, s.supervisor_note, s.updated_at,
                   t.title AS task_title, t.invite_code
            FROM sessions s
            JOIN tasks t ON s.task_id = t.id
            WHERE s.user_id = ?
            ORDER BY s.updated_at DESC
            """,
            (current_user["id"],),
        ).fetchall()
    return {"sessions": [dict(r) for r in rows]}


def _load_session_and_task(session_id: str, current_user: Optional[Dict] = None) -> Dict:
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT s.*, t.title AS task_title, t.lab_id, t.project_state, t.custom_brief,
                   t.weights_json, t.redlines_json, t.budget_cny, t.pass_score, t.invite_code
            FROM sessions s
            JOIN tasks t ON s.task_id = t.id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到实训会话")
        if (
            current_user
            and current_user.get("role") == "intern"
            and row["user_id"]
            and row["user_id"] != current_user["id"]
        ):
            raise HTTPException(status_code=403, detail="权限不足：仅可查看或操作本人的实训会话。")
        subs = conn.execute(
            "SELECT * FROM submissions WHERE session_id = ? ORDER BY round_no DESC",
            (session_id,),
        ).fetchall()
    if current_user and current_user["role"] == "enterprise":
        require_task_access(row["task_id"], current_user)
    return {"row": dict(row), "subs": [dict(s) for s in subs]}


def _serialize_session(bundle: Dict) -> Dict:
    row = bundle["row"]
    subs = bundle["subs"]
    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    telemetry = get_session_telemetry(row["id"])
    latest_report = json.loads(row["latest_report_json"] or "{}")
    latest_sub = subs[0] if subs else None
    latest_report = current_delivery_report(row, latest_sub)
    # A matching past repair can contain the answer. Reveal it only after a learner
    # explicitly requests coaching; an exam must not preload it at all.
    recalled_decisions = (
        detect_deprecated_code_patterns(row["current_code"], row["lab_id"], record_hit=False)
        if row["mode"] == "training" and row["hint_level_used"] > 0 else []
    )
    recalled_decisions = visible_recalled_decisions(recalled_decisions, row["hint_level_used"])
    intern_memory = get_intern_memory_state(row.get("user_id", ""))

    saved_files = json.loads(row.get("project_files_json") or "[]")
    project_files = workspace_files(lab, saved_files)
    if not saved_files:
        for f in project_files:
            if f["path"] == primary_file_path(lab):
                f["content"] = row["current_code"]
    current_code = project_files[0]["content"] if project_files else row["current_code"]
    qa_evaluation = json.loads(row["qa_answers_json"] or "{}")
    return {
        "session_id": row["id"],
        "task_id": row["task_id"],
        "task_title": row["task_title"],
        "intern_name": row["intern_name"],
        "lab_id": row["lab_id"],
        "project_state": row["project_state"],
        "state_label": lab["state_label"],
        "mode": row["mode"],
        "pipeline_stages": lab["pipeline_stages"],
        "current_step_idx": row["current_step_idx"],
        "status": row["status"],
        "brief": row["custom_brief"] or lab["brief"],
        "incident_logs": lab["incident_logs"],
        "project_files": project_files,
        "starter_project_files": workspace_files(lab),
        "current_code": current_code,
        "messages": json.loads(row["messages_json"] or "[]"),
        "hint_level_used": row["hint_level_used"],
        "paste_events_count": row["paste_events_count"],
        "qa_questions": json.loads(row["qa_questions_json"] or "[]"),
        "qa_evaluation": qa_evaluation if isinstance(qa_evaluation, dict) else {},
        "stage_deliverables": json.loads(row.get("stage_deliverables_json") or "{}"),
        "weights": json.loads(row["weights_json"]),
        "redlines": json.loads(row["redlines_json"]),
        "budget_cny": row["budget_cny"],
        "pass_score": row["pass_score"],
        "latest_score": latest_report.get("weighted_score"),
        "assessment": latest_report,
        "latest_report": latest_report,
        "latest_submission": {
            "round_no": latest_sub["round_no"],
            "gate_passed": bool(latest_sub["gate_passed"]),
            "gate_issues": json.loads(latest_sub["gate_issues_json"]),
            "sandbox_passed": bool(latest_sub["sandbox_passed"]),
            "sandbox_output": json.loads(latest_sub["sandbox_output_json"]),
            "agent_review": json.loads(latest_sub["agent_review_json"]),
            "weighted_score": latest_report.get("weighted_score"),
            "redline_violations": json.loads(latest_sub["redline_violations_json"]),
            "delivery_ready": bool(latest_report.get("delivery_ready")),
        }
        if latest_sub
        else None,
        "telemetry": telemetry,
        "memory_context": {
            "recalled_decisions": recalled_decisions,
            "intern_memory": intern_memory,
            "paged_tokens": sum(len(d.get("why_abandoned", "")) for d in recalled_decisions) // 2,
            "zero_extra_api": True,
        },
        "supervisor_decision": row["supervisor_decision"],
        "supervisor_note": row["supervisor_note"],
        "isolation_label": ISOLATION_LABEL,
        "workstations": build_workstations(row["id"]),
    }


@router.post("/sessions")
def start_session(req: StartSessionRequest, current_user: Dict = Depends(require_intern)) -> Dict:
    if current_user["role"] != "intern":
        raise HTTPException(status_code=403, detail="请使用学生账号开始实训。")
    require_task_access(req.task_id, current_user)
    with db_session() as conn:
        task = conn.execute("SELECT * FROM tasks WHERE id = ?", (req.task_id,)).fetchone()
        if not task:
            raise HTTPException(status_code=404, detail=f"未找到任务 {req.task_id}")
        lab = get_lab_by_id(task["lab_id"])
        if not lab:
            raise HTTPException(status_code=404, detail=f"未找到实验靶场: {task['lab_id']}")
        session_id = new_id("sess")
        now = utc_now_iso()
        # Real-name binding tied strictly to authenticated account
        intern_name = current_user["display_name"]
        init_messages = [
            {
                "role": "pm",
                "speaker": "产品经理 Agent",
                "content": (
                    f"欢迎进入【{lab['title']}】实训工坊（{lab['state_label']}）。"
                    "请先仔细阅读左侧任务说明与系统报警日志；如有需求口径或边界疑问，随时在这里向我提问澄清。"
                ),
                "timestamp": now,
            }
        ]
        conn.execute(
            """
            INSERT INTO sessions
            (id, task_id, user_id, intern_name, mode, current_step_idx, status, messages_json,
             current_code, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 0, 'in_progress', ?, ?, ?, ?)
            """,
            (
                session_id,
                task["id"],
                current_user["id"],
                intern_name,
                task["mode"],
                json.dumps(init_messages, ensure_ascii=False),
                lab["starter_code"],
                now,
                now,
            ),
        )
    return _serialize_session(_load_session_and_task(session_id, current_user))


@router.get("/sessions/{session_id}")
def get_session(session_id: str, current_user: Dict = Depends(get_current_user)) -> Dict:
    return _serialize_session(_load_session_and_task(session_id, current_user))


@router.get("/sessions/{session_id}/evidence-package")
def get_evidence_package(session_id: str, user: Dict = Depends(get_current_user)) -> Dict:
    bundle = _load_session_and_task(session_id, user)
    if user["role"] != "enterprise" and bundle["row"]["user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="仅可导出本人的实训证据")
    return evidence_package(session_id)


@router.post("/sessions/{session_id}/chat")
def chat_with_pm(session_id: str, req: ChatRequest, current_user: Dict = Depends(require_intern)) -> Dict:
    bundle = _load_session_and_task(session_id, current_user)
    row = bundle["row"]
    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    messages = json.loads(row["messages_json"] or "[]")
    now = utc_now_iso()

    messages.append({"role": "intern", "speaker": row["intern_name"], "content": req.message.strip(), "timestamp": now})
    intern_turns = sum(1 for m in messages if m.get("role") == "intern")

    pm_res = pm_chat_reply(
        session_id=session_id,
        lab=lab,
        user_message=req.message.strip(),
        chat_history=messages,
        budget_cny=float(row["budget_cny"]),
        turn_count=intern_turns,
        mode=row["mode"],
        contract=build_workstations(session_id)["contract"],
    )

    messages.append({"role": "pm", "speaker": "产品经理 Agent", "content": pm_res["reply"], "timestamp": utc_now_iso()})
    if pm_res.get("incident_message") and not any(m.get("is_incident") for m in messages):
        messages.append(
            {
                "role": "incident",
                "speaker": "混沌事件注入 Agent",
                "content": pm_res["incident_message"],
                "is_incident": True,
                "timestamp": utc_now_iso(),
            }
        )

    new_step = max(row["current_step_idx"], 1)
    with db_session() as conn:
        conn.execute(
            "UPDATE sessions SET messages_json = ?, current_step_idx = ?, updated_at = ? WHERE id = ?",
            (json.dumps(messages, ensure_ascii=False), new_step, utc_now_iso(), session_id),
        )

    return {
        "messages": messages,
        "pm_reply": pm_res,
        "telemetry": get_session_telemetry(session_id),
    }


@router.post("/sessions/{session_id}/hint")
def get_progressive_hint(session_id: str, req: HintRequest, current_user: Dict = Depends(require_intern)) -> Dict:
    bundle = _load_session_and_task(session_id, current_user)
    row = bundle["row"]
    if row["mode"] == "exam":
        raise HTTPException(status_code=403, detail="当前处于【企业正式考核闭卷模式】，渐进式提示已锁死！")

    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    code = req.code if req.code is not None else row["current_code"]
    hint_res = progressive_hint(
        session_id=session_id,
        lab=lab,
        current_code=code,
        hint_level=req.level,
        budget_cny=float(row["budget_cny"]),
        user_id=row.get("user_id", ""),
    )

    messages = json.loads(row["messages_json"] or "[]")
    messages.append(
        {
            "role": "mentor",
            "speaker": f"导师提示 ({hint_res['hint_title']})",
            "content": hint_res["hint_content"],
            "timestamp": utc_now_iso(),
        }
    )
    with db_session() as conn:
        conn.execute(
            "UPDATE sessions SET hint_level_used = MAX(hint_level_used, ?), messages_json = ?, updated_at = ? WHERE id = ?",
            (req.level, json.dumps(messages, ensure_ascii=False), utc_now_iso(), session_id),
        )
    intern_memory = get_intern_memory_state(row.get("user_id", ""))
    return {
        "hint": hint_res,
        "messages": messages,
        "telemetry": get_session_telemetry(session_id),
        "memory_context": {
            "recalled_decisions": hint_res.get("recalled_decisions", []),
            "intern_memory": intern_memory,
            "paged_tokens": hint_res.get("paged_tokens", 0),
            "zero_extra_api": True,
        },
    }


@router.post("/sessions/{session_id}/submit")
def submit_code(session_id: str, req: SubmitCodeRequest, current_user: Dict = Depends(require_intern)) -> Dict:
    bundle = _load_session_and_task(session_id, current_user)
    row = bundle["row"]
    prev_subs = bundle["subs"]
    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    weights = json.loads(row["weights_json"])
    redlines = json.loads(row["redlines_json"])
    messages = json.loads(row["messages_json"] or "[]")
    round_no = (prev_subs[0]["round_no"] + 1) if prev_subs else 1
    submitted_files = req.project_files or []
    if not submitted_files:
        # Legacy clients may submit one function, but cannot bypass project integration.
        submitted_files = workspace_files(lab, json.loads(row.get("project_files_json") or "[]"))
        for f in submitted_files:
            if f["path"] == primary_file_path(lab):
                f["content"] = req.code
    if submitted_files:
        expected = {f["path"]: f for f in lab.get("project_files", [])}
        supplied = {str(f.get("path", "")): f for f in submitted_files}
        if len(supplied) != len(submitted_files) or set(supplied) != set(expected):
            raise HTTPException(status_code=400, detail="提交文件必须与课题项目目录一致。")
        clean_files = []
        for path, original in expected.items():
            content = supplied[path].get("content", "")
            if not isinstance(content, str) or len(content) > 200_000:
                raise HTTPException(status_code=400, detail="项目文件必须为文本且不超过 200 KB。")
            clean_files.append({"path": path, "editable": True, "content": content})
        submitted_files = clean_files
        primary = next((f["content"] for f in clean_files if f["path"] == primary_file_path(lab)), req.code)
        stored_code = primary
        review_code = "\n\n".join(f"# --- {f['path']} ---\n{f['content']}" for f in clean_files if f["editable"])
    else:
        primary = req.code
        stored_code = req.code
        review_code = req.code
    if submitted_files:
        stored_code = review_code
    starter_review = "\n\n".join(f"# --- {f['path']} ---\n{f['content']}" for f in workspace_files(lab)) if submitted_files else lab["starter_code"]
    diff_text = compute_unified_diff(starter_review, review_code)
    stage_deliverables = json.loads(row.get("stage_deliverables_json") or "{}")

    if submitted_files:
        with db_session() as conn:
            conn.execute("UPDATE sessions SET project_files_json = ? WHERE id = ?", (json.dumps(submitted_files, ensure_ascii=False), session_id))

    # 1. Zero-Token Gatekeeper (AST + Regex secrets + signature)
    gate_parts = []
    if submitted_files:
        for f in submitted_files:
            if f["path"].endswith(".py") and f["content"].strip():
                part = run_zero_token_gate(f["content"])
                for issue in part["issues"]:
                    issue["path"] = f["path"]
                    issue["plain_explanation"] = f"{f['path']}: {issue['plain_explanation']}"
                gate_parts.append(part)
        python_code = "\n\n".join(f["content"] for f in submitted_files if f["path"].endswith(".py"))
        if lab.get("required_symbols"):
            symbol_gate = run_zero_token_gate(python_code, lab["required_symbols"])
            if not symbol_gate["passed"]:
                gate_parts.append(symbol_gate)
    else:
        gate_parts = [run_zero_token_gate(req.code, lab.get("required_symbols"))]
    gate_res = {"passed": all(g["passed"] for g in gate_parts), "issues": [i for g in gate_parts for i in g.get("issues", [])], "estimated_saved_tokens": sum(g.get("estimated_saved_tokens", 0) for g in gate_parts)}
    if not gate_res["passed"]:
        saved_tok = int(gate_res["estimated_saved_tokens"])
        record_token_ledger(
            session_id=session_id,
            agent_name="0 词元前置门禁 (Zero-Token Gate)",
            model="local-ast-gate",
            prompt_tokens=0,
            cache_hit_tokens=0,
            cache_miss_tokens=0,
            completion_tokens=0,
            cost_cny=0.0,
            latency_ms=3,
            saved_by_gate_tokens=saved_tok,
        )
        gate_defects = [
            {
                "line": i["line"],
                "severity": i["severity"],
                "rule_code": i["rule_code"],
                "title": i["title"],
                "plain_explanation": i["plain_explanation"],
            }
            for i in gate_res["issues"]
        ]
        stage_scores = {s: 45.0 for s in lab["pipeline_stages"]}
        for s_name, meta in stage_deliverables.items():
            if s_name in stage_scores and isinstance(meta, dict) and meta.get("score") is not None:
                stage_scores[s_name] = float(meta["score"])
        weighted_score = compute_weighted_score(stage_scores, weights)
        redline_violations = [
            {"code": i["rule_code"], "title": i["title"], "detail": i["plain_explanation"]}
            for i in gate_res["issues"]
            if i["severity"] == "redline"
        ]
        delivery_gate = evaluate_delivery_gate(weighted_score, float(row["pass_score"]), redline_violations, gate_passed=gate_res["passed"], sandbox_passed=False)
        agent_review = {
            "stage_scores": stage_scores,
            "project_defects": gate_defects,
            "personal_gaps": ["提交前未做基础语法与敏感凭据自检，被 0 词元前置门禁拦截（节省 2,800 Tokens）。"],
            "hit_norm_codes": [i["rule_code"] for i in gate_res["issues"]],
            "architect_summary": f"【0 词元前置熔断】本地静态扫描拦截 {len(gate_defects)} 项阻断问题，未消耗大模型词元。",
            "offline_fallback": False,
        }
        sandbox_res = {
            "passed": False,
            "isolation_label": ISOLATION_LABEL,
            "stdout": "[BLOCKED BY ZERO-TOKEN GATE] 代码未通过前置静态/安全门禁，已跳过沙盒压测与大模型评审以节省词元。",
            "detected_rule_codes": [i["rule_code"] for i in gate_res["issues"]],
        }
    else:
        # 2. Process-Isolated Test Harness
        sandbox_res = run_isolated_harness(lab["id"], primary, submitted_files or None)
        # 3. Multi-Agent Code Review
        agent_review = architect_code_review(
            session_id=session_id,
            lab=lab,
            current_code=review_code,
            diff_text=diff_text,
            sandbox_result=sandbox_res,
            chat_history=messages,
            redlines=redlines,
            budget_cny=float(row["budget_cny"]),
        )
        stage_scores = agent_review["stage_scores"]
        for s_name, meta in stage_deliverables.items():
            if s_name in stage_scores and isinstance(meta, dict) and meta.get("score") is not None:
                stage_scores[s_name] = float(meta["score"])
        agent_review["stage_scores"] = stage_scores
        weighted_score = compute_weighted_score(stage_scores, weights)

        # Deterministic Redline Detection combining sandbox rules + agent defects
        redline_violations = []
        seen_codes = set()
        for code in sandbox_res.get("detected_rule_codes", []):
            if code in redlines and code not in seen_codes:
                seen_codes.add(code)
                redline_violations.append(
                    {"code": code, "title": f"触发企业交付红线 {code}", "detail": sandbox_res.get("stdout", "")}
                )
        for d in agent_review.get("project_defects", []):
            code = d.get("rule_code")
            if d.get("severity") == "redline" and code in redlines and code not in seen_codes:
                seen_codes.add(code)
                redline_violations.append(
                    {"code": code, "title": d.get("title", code), "detail": d.get("plain_explanation", "")}
                )

        delivery_gate = evaluate_delivery_gate(weighted_score, float(row["pass_score"]), redline_violations, gate_passed=gate_res["passed"], sandbox_passed=bool(sandbox_res.get("passed")))

    prev_score = row["latest_score"]
    prev_defects_count = None
    if prev_subs:
        prev_rev = json.loads(prev_subs[0]["agent_review_json"] or "{}")
        prev_defects_count = len(prev_rev.get("project_defects", []))

    score_delta = compute_score_delta(
        prev_score,
        weighted_score,
        prev_defects_count,
        len(agent_review.get("project_defects", [])),
    )

    messages.append(
        {
            "role": "sandbox" if gate_res["passed"] else "gate",
            "speaker": "混沌压测与评审汇报" if gate_res["passed"] else "0词元前置门禁",
            "content": f"[第 {round_no} 轮验证 · 综合得分 {weighted_score} 分] {sandbox_res.get('stdout', '')}\n{agent_review.get('architect_summary', '')}",
            "timestamp": utc_now_iso(),
        }
    )

    report_payload = {
        "session_id": session_id,
        "task_id": row["task_id"],
        "intern_name": row["intern_name"],
        "weighted_score": weighted_score,
        "delivery_ready": delivery_gate["delivery_ready"],
        "delivery_gate": delivery_gate,
        "score_delta": score_delta,
        "timestamp": utc_now_iso(),
    }
    cert = generate_certificate_fingerprint(report_payload)
    report_payload["certificate"] = cert

    # Advance pipeline step
    total_stages = len(lab["pipeline_stages"])
    next_step = total_stages - 1 if sandbox_res.get("passed") else min(total_stages - 2, max(1, row["current_step_idx"] + 1))

    prev_code = prev_subs[0]["code"] if prev_subs else lab["starter_code"]
    record_submission_memory_lifecycle(
        user_id=row.get("user_id", ""),
        intern_name=row["intern_name"],
        session_id=session_id,
        lab_id=row["lab_id"],
        prev_code=prev_code,
        new_code=stored_code,
        sandbox_passed=bool(sandbox_res.get("passed")),
        detected_rules=list(sandbox_res.get("detected_rule_codes", [])),
    )

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO submissions
            (id, session_id, round_no, code, diff_text, gate_passed, gate_issues_json,
             sandbox_passed, sandbox_output_json, agent_review_json, weighted_score,
             redline_violations_json, delivery_ready, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("sub"),
                session_id,
                round_no,
                stored_code,
                diff_text,
                1 if gate_res["passed"] else 0,
                json.dumps(gate_res["issues"], ensure_ascii=False),
                1 if sandbox_res.get("passed") else 0,
                json.dumps(sandbox_res, ensure_ascii=False),
                json.dumps(agent_review, ensure_ascii=False),
                weighted_score,
                json.dumps(redline_violations, ensure_ascii=False),
                1 if delivery_gate["delivery_ready"] else 0,
                utc_now_iso(),
            ),
        )
        conn.execute(
            """
            UPDATE sessions
            SET current_code = ?,
                current_step_idx = ?,
                paste_events_count = paste_events_count + ?,
                messages_json = ?,
                latest_score = ?,
                latest_report_json = ?,
                supervisor_decision = 'pending',
                supervisor_submission_id = '',
                supervisor_note = '',
                qa_questions_json = '[]',
                qa_answers_json = '{}',
                status = 'in_progress',
                updated_at = ?
            WHERE id = ?
            """,
            (
                stored_code,
                next_step,
                max(0, req.paste_events_count),
                json.dumps(messages, ensure_ascii=False),
                weighted_score,
                json.dumps(report_payload, ensure_ascii=False),
                utc_now_iso(),
                session_id,
            ),
        )

        invalidate_session_knowledge(conn, session_id)

    persist_assessment(session_id)
    return _serialize_session(_load_session_and_task(session_id))


@router.post("/sessions/{session_id}/stage-deliverable")
def submit_stage_deliverable(
    session_id: str,
    req: StageDeliverableRequest,
    current_user: Dict = Depends(require_intern),
) -> Dict:
    bundle = _load_session_and_task(session_id, current_user)
    row = bundle["row"]
    subs = bundle["subs"]
    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    stages = lab["pipeline_stages"]
    if req.stage_name not in required_report_stages(stages):
        raise HTTPException(status_code=400, detail=f"无效阶段名称：{req.stage_name}")

    messages = json.loads(row["messages_json"] or "[]")
    eval_res = evaluate_stage_deliverable(
        session_id=session_id,
        lab=lab,
        stage_name=req.stage_name,
        content=req.content.strip(),
        chat_history=messages,
        budget_cny=float(row["budget_cny"]),
    )

    deliverables = json.loads(row.get("stage_deliverables_json") or "{}")
    deliverables[req.stage_name] = {
        "content": req.content.strip(),
        "score": eval_res["score"],
        "summary": eval_res["summary"],
        "strengths": eval_res["strengths"],
        "improvements": eval_res["improvements"],
        "offline_fallback": eval_res["offline_fallback"],
        "evaluation_evidence_hash": eval_res.get("evaluation_evidence_hash"),
        "evaluation_reused": bool(eval_res.get("evaluation_reused")),
        "updated_at": utc_now_iso(),
    }

    stage_idx = stages.index(req.stage_name)
    next_step = max(int(row["current_step_idx"]), min(len(stages) - 1, stage_idx + 1))

    with db_session() as conn:
        invalidate_session_knowledge(conn, session_id)
        conn.execute("UPDATE sessions SET supervisor_decision='pending',supervisor_submission_id='',supervisor_note='' WHERE id=?", (session_id,))
        if subs:
            latest_sub = subs[0]
            agent_review = json.loads(latest_sub["agent_review_json"])
            stage_scores = agent_review.get("stage_scores", {})
            stage_scores[req.stage_name] = eval_res["score"]
            agent_review["stage_scores"] = stage_scores

            weights = json.loads(row["weights_json"])
            redline_violations = json.loads(latest_sub["redline_violations_json"])
            weighted_score = compute_weighted_score(stage_scores, weights)
            delivery_gate = evaluate_delivery_gate(
                weighted_score, float(row["pass_score"]), redline_violations,
                gate_passed=bool(latest_sub["gate_passed"]), sandbox_passed=bool(latest_sub["sandbox_passed"])
            )
            report_payload = json.loads(row["latest_report_json"] or "{}")
            report_payload["weighted_score"] = weighted_score
            report_payload["delivery_ready"] = delivery_gate["delivery_ready"]
            report_payload["delivery_gate"] = delivery_gate

            conn.execute(
                """
                UPDATE submissions
                SET agent_review_json = ?, weighted_score = ?, delivery_ready = ?
                WHERE id = ?
                """,
                (
                    json.dumps(agent_review, ensure_ascii=False),
                    weighted_score,
                    1 if delivery_gate["delivery_ready"] else 0,
                    latest_sub["id"],
                ),
            )
            conn.execute(
                """
                UPDATE sessions
                SET stage_deliverables_json = ?,
                    current_step_idx = ?,
                    latest_score = ?,
                    latest_report_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(deliverables, ensure_ascii=False),
                    next_step,
                    weighted_score,
                    json.dumps(report_payload, ensure_ascii=False),
                    utc_now_iso(),
                    session_id,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE sessions
                SET stage_deliverables_json = ?,
                    current_step_idx = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(deliverables, ensure_ascii=False),
                    next_step,
                    utc_now_iso(),
                    session_id,
                ),
            )

    persist_assessment(session_id)
    return _serialize_session(_load_session_and_task(session_id))


@router.post("/sessions/{session_id}/targeted-qa/generate")
def api_generate_targeted_qa(session_id: str, current_user: Dict = Depends(require_intern)) -> Dict:
    bundle = _load_session_and_task(session_id, current_user)
    row = bundle["row"]
    if not bundle["subs"]:
        raise HTTPException(status_code=400, detail="请先提交代码并通过验证，再生成针对当前版本的追问。")
    if not bundle["subs"][0]["gate_passed"] or not bundle["subs"][0]["sandbox_passed"]:
        raise HTTPException(status_code=409, detail="当前版本尚未通过检查，请修复后再生成代码追问。")
    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    existing = json.loads(row["qa_questions_json"] or "[]")
    if existing:
        return {"questions": existing, "offline_fallback": all(q.get("generation_source") == "evidence_rule_fallback" for q in existing),
                "reused_current_set": True, "telemetry": get_session_telemetry(session_id)}
    diff_text = bundle["subs"][0]["diff_text"]
    qa_res = generate_targeted_questions(
        session_id=session_id,
        lab=lab,
        current_code=row["current_code"],
        diff_text=diff_text,
        budget_cny=float(row["budget_cny"]),
        question_context=question_context(bundle),
    )
    with db_session() as conn:
        conn.execute(
            "UPDATE sessions SET qa_questions_json = ?, updated_at = ? WHERE id = ? AND qa_questions_json = ?",
            (json.dumps(qa_res["questions"], ensure_ascii=False), utc_now_iso(), session_id, row["qa_questions_json"]),
        )
        saved = json.loads(conn.execute("SELECT qa_questions_json FROM sessions WHERE id=?", (session_id,)).fetchone()[0])
    return {
        "questions": saved,
        "offline_fallback": qa_res["offline_fallback"],
        "telemetry": get_session_telemetry(session_id),
    }


@router.post("/sessions/{session_id}/targeted-qa/submit")
def api_submit_targeted_qa(
    session_id: str,
    req: TargetedQASubmitRequest,
    current_user: Dict = Depends(require_intern),
) -> Dict:
    bundle = _load_session_and_task(session_id, current_user)
    row = bundle["row"]
    subs = bundle["subs"]
    if not subs:
        raise HTTPException(status_code=400, detail="请先提交代码完成沙盒压测后再提交靶向追问。")
    if not subs[0]["gate_passed"] or not subs[0]["sandbox_passed"]:
        raise HTTPException(status_code=409, detail="当前版本尚未通过静态检查和必过测试，请修复后再进行代码追问。")

    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    questions = json.loads(row["qa_questions_json"] or "[]")
    if not questions:
        raise HTTPException(status_code=400, detail="尚未生成靶向追问题目。")

    expected_ids = {q["id"] for q in questions}
    actual_ids = [a.id for a in req.answers]
    if len(actual_ids) != len(set(actual_ids)) or set(actual_ids) != expected_ids or any(not a.answer.strip() for a in req.answers):
        raise HTTPException(status_code=400, detail="请完整回答本轮全部追问；不接受缺失、重复或不属于当前轮次的答案。")

    total_paste = int(row["paste_events_count"]) + max(0, int(req.paste_events_count))
    eval_res = evaluate_targeted_answers(
        session_id=session_id,
        lab=lab,
        questions=questions,
        answers=[a.model_dump() for a in req.answers],
        paste_events_count=total_paste,
        budget_cny=float(row["budget_cny"]),
    )

    # Update final stage score in latest submission & recompute deterministic weighted score
    latest_sub = subs[0]
    agent_review = json.loads(latest_sub["agent_review_json"])
    final_stage_name = lab["pipeline_stages"][-1]
    agent_review["qa_evaluation"] = eval_res
    stage_scores = agent_review.get("stage_scores", {})
    stage_scores[final_stage_name] = eval_res["understanding_score"]
    agent_review["stage_scores"] = stage_scores

    weights = json.loads(row["weights_json"])
    redline_violations = json.loads(latest_sub["redline_violations_json"])
    weighted_score = compute_weighted_score(stage_scores, weights)
    delivery_gate = evaluate_delivery_gate(weighted_score, float(row["pass_score"]), redline_violations, gate_passed=bool(latest_sub["gate_passed"]), sandbox_passed=bool(latest_sub["sandbox_passed"]))

    report_payload = json.loads(row["latest_report_json"] or "{}")
    report_payload["weighted_score"] = weighted_score
    report_payload["delivery_ready"] = delivery_gate["delivery_ready"]
    report_payload["delivery_gate"] = delivery_gate
    report_payload["qa_evaluation"] = eval_res
    report_payload["timestamp"] = utc_now_iso()
    report_payload["certificate"] = generate_certificate_fingerprint(
        {
            "session_id": session_id,
            "task_id": row["task_id"],
            "intern_name": row["intern_name"],
            "weighted_score": weighted_score,
            "delivery_ready": delivery_gate["delivery_ready"],
            "timestamp": report_payload["timestamp"],
        }
    )

    with db_session() as conn:
        invalidate_session_knowledge(conn, session_id)
        conn.execute("UPDATE sessions SET supervisor_decision='pending',supervisor_submission_id='',supervisor_note='' WHERE id=?", (session_id,))
        conn.execute(
            """
            UPDATE submissions
            SET agent_review_json = ?, weighted_score = ?, delivery_ready = ?
            WHERE id = ?
            """,
            (
                json.dumps(agent_review, ensure_ascii=False),
                weighted_score,
                1 if delivery_gate["delivery_ready"] else 0,
                latest_sub["id"],
            ),
        )
        conn.execute(
            """
            UPDATE sessions
            SET status = 'completed',
                paste_events_count = ?,
                qa_answers_json = ?,
                latest_score = ?,
                latest_report_json = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                total_paste,
                json.dumps(eval_res, ensure_ascii=False),
                weighted_score,
                json.dumps(report_payload, ensure_ascii=False),
                utc_now_iso(),
                session_id,
            ),
        )

    persist_assessment(session_id)
    return _serialize_session(_load_session_and_task(session_id))
