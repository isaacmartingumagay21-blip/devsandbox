"""Enterprise management, baseline config, 3-minute supervisor review, and ROI telemetry endpoints."""

import ast
import json
import uuid
import re
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException

from app.config import BLOCKCHAIN_LABEL, ISOLATION_LABEL
from app.data.baselines import INDUSTRY_BASELINES
from app.data.labs import PROJECT_STATE_PIPELINES, get_all_labs_dict, get_lab_by_id
from app.database import db_session, new_id, utc_now_iso
from app.engine.agents import compute_unified_diff
from app.engine.auth import get_current_user, require_enterprise
from app.engine.task_access import task_filter, require_report_access
from app.data.career import SKILLS
from app.engine.training_workstations import build_workstations
from app.engine.memory_learning import invalidate_session_knowledge
from app.engine.memory_engine import (
    analyze_norm_conflict,
    consolidate_session_to_sop,
    get_memory_overview,
    query_layered_memory,
    record_supervisor_review_episode,
    upsert_norm_with_consolidation,
)
from app.engine.sanitizer import sanitize_text
from app.engine.scoring import generate_certificate_fingerprint, review_material_checks, current_delivery_report
from app.engine.task_contract_guard import validate_task_lab_consistency
from app.engine.zero_token_gate import run_zero_token_gate
from app.schemas import (
    ArchiveCustomLabRequest,
    CreateCustomLabRequest,
    CreateTaskRequest,
    MemoryQueryRequest,
    NormPreviewRequest,
    SupervisorDecisionRequest,
    KnowledgePublishDecision,
)

router = APIRouter(prefix="/api/enterprise", tags=["enterprise"])


@router.get("/baselines")
def get_baselines(_user: Dict = Depends(get_current_user)) -> Dict:
    with db_session() as conn:
        norms = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM enterprise_norms WHERE (? = 'enterprise' OR access_role = 'all') "
                "ORDER BY status ASC, is_custom ASC, effective_date DESC, code ASC", (_user["role"],)
            ).fetchall()
        ]
    for n in norms:
        n["is_redline"] = bool(n["is_redline"])
        n["is_custom"] = bool(n["is_custom"])
    return {
        "baselines": list(INDUSTRY_BASELINES.values()),
        "norms": norms,
        "pipelines": PROJECT_STATE_PIPELINES,
    }


@router.post("/norms/preview-sanitize")
def preview_sanitize(req: NormPreviewRequest, _user: Dict = Depends(require_enterprise)) -> Dict:
    return sanitize_text(req.content)


@router.post("/norms/check-conflict")
def check_norm_conflict(req: NormPreviewRequest, _user: Dict = Depends(require_enterprise)) -> Dict:
    sanitized = sanitize_text(req.content)
    with db_session() as conn:
        existing = [dict(r) for r in conn.execute("SELECT * FROM enterprise_norms").fetchall()]
    try:
        conflict = analyze_norm_conflict(req.code, req.title, sanitized["sanitized_text"], existing, req.supersedes_codes, req.access_role)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    target = conflict["target_norm"]
    return {
        **sanitized,
        "action": conflict["action"],
        "next_version": conflict["next_version"],
        "reason": conflict["reason"],
        "target_norm_code": f"{target['code']}@{target.get('version', 'v1.0')}" if target else None,
        "target_norm_title": target["title"] if target else None,
        "related_norms": conflict["related_norms"],
    }


@router.post("/norms")
def create_custom_norm(req: NormPreviewRequest, _user: Dict = Depends(require_enterprise)) -> Dict:
    try:
        return upsert_norm_with_consolidation(
            code=req.code,
            title=req.title,
            category=req.category,
            severity=req.severity,
            is_redline=req.is_redline,
            content=req.content,
            access_role=req.access_role,
            effective_date=req.effective_date,
            supersedes_codes=req.supersedes_codes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/memory/overview")
def memory_overview(_user: Dict = Depends(require_enterprise)) -> Dict:
    return get_memory_overview(role="enterprise")


@router.post("/memory/query")
def memory_query(req: MemoryQueryRequest, _user: Dict = Depends(get_current_user)) -> Dict:
    # Read access follows the authenticated identity, never a role supplied by the browser.
    return query_layered_memory(query=req.query, role=_user["role"], query_type=req.query_type)


@router.post("/labs")
def create_custom_lab(req: CreateCustomLabRequest, _user: Dict = Depends(require_enterprise)) -> Dict:
    project_files = req.project_files or [{"path": "candidate.py", "editable": True, "content": req.starter_code}]
    if not project_files or len(project_files) > 40:
        raise HTTPException(status_code=400, detail="项目文件数量需在 1 到 40 个之间。")
    normalized_files = []
    seen_paths = set()
    for item in project_files:
        path = str(item.get("path") or "").replace("\\", "/").strip("/")
        content = item.get("content")
        if not re.fullmatch(r"[A-Za-z_]\w*(?:/[A-Za-z_]\w*)*\.py", path) or path in {"harness.py", "custom_tests.py", "json.py", "sys.py", "os.py", "time.py"}:
            raise HTTPException(status_code=400, detail="项目文件路径无效。")
        if not path.endswith(".py") or len(path) > 180 or path in seen_paths or not isinstance(content, str):
            raise HTTPException(status_code=400, detail="请使用不重复的 .py 文件路径，并填写文本内容。")
        if len(content) > 200_000:
            raise HTTPException(status_code=400, detail=f"文件 {path} 超过 200 KB。")
        seen_paths.add(path)
        normalized_files.append({"path": path, "editable": bool(item.get("editable", True)), "content": content})
    editable_files = [f for f in normalized_files if f["editable"]]
    if not editable_files:
        raise HTTPException(status_code=400, detail="请指定一个接口入口，以兼容单文件提交。")
    starter_code = editable_files[0]["content"]
    try:
        for f in normalized_files:
            ast.parse(f["content"])
        starter_tree = ast.parse(starter_code)
    except SyntaxError as exc:
        raise HTTPException(status_code=400, detail=f"初始项目代码语法错误（第 {exc.lineno or 1} 行）：{exc.msg}")

    gate = run_zero_token_gate(req.test_harness_code)
    if not gate["passed"]:
        raise HTTPException(
            status_code=400,
            detail=f"自定义测试脚本未通过安全/语法校验：{gate['issues'][0]['plain_explanation']}",
        )

    req_symbols = [s.strip() for s in (req.required_symbols or []) if s and s.strip()]
    if not req_symbols:
        req_symbols = [
            node.name
            for node in starter_tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and not node.name.startswith("_")
        ][:5]

    clean_brief = sanitize_text(req.brief.strip())["sanitized_text"]
    clean_logs = sanitize_text(req.incident_logs.strip())["sanitized_text"] if req.incident_logs.strip() else ""
    lab_id = new_id("lab_custom")
    now = utc_now_iso()

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO custom_labs
            (id, title, project_state, brief, incident_logs, starter_code,
             test_harness_code, reference_code, required_symbols_json, project_files_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                lab_id,
                req.title.strip(),
                req.project_state,
                clean_brief,
                clean_logs,
                starter_code,
                req.test_harness_code,
                req.reference_code,
                json.dumps(req_symbols, ensure_ascii=False),
                json.dumps(normalized_files, ensure_ascii=False),
                now,
            ),
        )
        conn.execute("UPDATE custom_labs SET contract_notes=?,created_by=? WHERE id=?", (sanitize_text(req.contract_notes.strip())["sanitized_text"], _user["id"], lab_id))
    return {"lab": get_lab_by_id(lab_id)}


@router.post("/labs/{lab_id}/archive")
def archive_custom_lab(
    lab_id: str,
    req: ArchiveCustomLabRequest,
    _user: Dict = Depends(require_enterprise),
) -> Dict:
    with db_session() as conn:
        owner = conn.execute("SELECT created_by FROM custom_labs WHERE id=?", (lab_id,)).fetchone()
        if not owner:
            raise HTTPException(status_code=404, detail=f"未找到自定义课题: {lab_id}")
        if owner[0] != _user["id"]:
            raise HTTPException(status_code=403, detail="只能管理自己创建的自定义课题。")
        conn.execute("UPDATE custom_labs SET archived=? WHERE id=?", (1 if req.archived else 0, lab_id))
    return {"id": lab_id, "archived": bool(req.archived)}


@router.get("/tasks")
def list_tasks(_user: Dict = Depends(get_current_user)) -> Dict:
    all_labs = get_all_labs_dict(include_archived=True)
    clause, params = task_filter(_user)
    with db_session() as conn:
        rows = conn.execute(f"SELECT t.* FROM tasks t WHERE {clause} ORDER BY t.created_at DESC", params).fetchall()
    tasks = []
    for r in rows:
        item = dict(r)
        item["weights"] = json.loads(item.pop("weights_json"))
        item["redlines"] = json.loads(item.pop("redlines_json"))
        lab = all_labs.get(item["lab_id"], {})
        item["state_label"] = lab.get("state_label", item["project_state"])
        item["pipeline_stages"] = lab.get("pipeline_stages", [])
        tasks.append(item)
    return {"tasks": tasks}


@router.post("/tasks")
def create_task(req: CreateTaskRequest, _user: Dict = Depends(require_enterprise)) -> Dict:
    if req.competency_tags is not None and any(tag not in SKILLS for tag in req.competency_tags):
        raise HTTPException(status_code=422, detail="能力标签无效")
    lab = get_lab_by_id(req.lab_id)
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {req.lab_id}")
    if lab.get("is_custom"):
        with db_session() as conn:
            owner = conn.execute("SELECT created_by FROM custom_labs WHERE id=?", (lab["id"],)).fetchone()
        if not owner or owner[0] != _user["id"]:
            raise HTTPException(status_code=403, detail="只能使用自己创建的自定义课题。")
    try:
        validate_task_lab_consistency(lab, req.title or "", req.custom_brief or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    baseline = INDUSTRY_BASELINES.get(req.baseline_id, INDUSTRY_BASELINES["anti_loss"])

    stages = lab["pipeline_stages"]
    if req.weights:
        total_w = sum(float(req.weights.get(s, 0)) for s in stages)
        if abs(total_w - 100.0) > 0.5:
            raise HTTPException(status_code=400, detail=f"各阶段权重之和必须等于 100%，当前为 {total_w:.1f}%")
        weights_dict = {s: float(req.weights.get(s, 0)) for s in stages}
    else:
        raw_w = baseline["weights_by_state"][lab["project_state"]]
        weights_dict = dict(zip(stages, raw_w))

    redlines = req.redlines if req.redlines is not None else baseline["redlines"]
    sanitized_brief = sanitize_text(req.custom_brief)["sanitized_text"] if req.custom_brief else ""
    task_id = new_id("task")
    invite_code = f"{lab['project_state'][:3].upper()}-{uuid.uuid4().hex[:4].upper()}"
    title = req.title.strip() if req.title else f"{lab['title']}（{'训练模式' if req.mode == 'training' else '正式考核'}）"

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO tasks
            (id, title, lab_id, project_state, mode, baseline_id, custom_brief,
             weights_json, redlines_json, budget_cny, pass_score, invite_code, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                title,
                req.lab_id,
                lab["project_state"],
                req.mode if req.mode in ("training", "exam") else "training",
                baseline["id"],
                sanitized_brief,
                json.dumps(weights_dict, ensure_ascii=False),
                json.dumps(redlines, ensure_ascii=False),
                req.budget_cny,
                req.pass_score,
                invite_code,
                utc_now_iso(),
            ),
        )

        conn.execute("UPDATE tasks SET competency_tags_json=?,created_by=?,visibility=? WHERE id=?", (json.dumps(req.competency_tags or []), _user["id"], req.visibility, task_id))

    return {
        "id": task_id,
        "title": title,
        "lab_id": req.lab_id,
        "project_state": lab["project_state"],
        "mode": req.mode,
        "invite_code": invite_code,
        "weights": weights_dict,
        "redlines": redlines,
        "competency_tags": req.competency_tags or [],
        "visibility": req.visibility,
    }


@router.get("/reports")
def list_reports(_user: Dict = Depends(require_enterprise)) -> Dict:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT s.*, t.title AS task_title, t.lab_id, t.project_state, t.pass_score, t.redlines_json, t.weights_json
            FROM sessions s
            JOIN tasks t ON s.task_id = t.id
            WHERE t.created_by=? AND EXISTS (SELECT 1 FROM submissions sub WHERE sub.session_id = s.id)
            ORDER BY s.updated_at DESC
            """, (_user["id"],)
        ).fetchall()

    reports = []
    for r in rows:
        latest_report = json.loads(r["latest_report_json"] or "{}")
        with db_session() as conn:
            latest = conn.execute("SELECT * FROM submissions WHERE session_id=? ORDER BY round_no DESC LIMIT 1", (r["id"],)).fetchone()
        gate = current_delivery_report(dict(r), dict(latest) if latest else None).get("delivery_gate", {})
        reports.append(
            {
                "session_id": r["id"],
                "intern_name": r["intern_name"],
                "task_id": r["task_id"],
                "task_title": r["task_title"],
                "lab_id": r["lab_id"],
                "project_state": r["project_state"],
                "mode": r["mode"],
                "status": r["status"],
                "latest_score": r["latest_score"],
                "pass_score": r["pass_score"],
                "delivery_ready": bool(gate.get("delivery_ready", False)),
                "status_label": gate.get("status_label", "实训进行中"),
                "redline_count": gate.get("redline_count", 0),
                "paste_events_count": r["paste_events_count"],
                "total_tokens": r["total_tokens"],
                "total_cost_cny": r["total_cost_cny"],
                "supervisor_decision": r["supervisor_decision"],
                "updated_at": r["updated_at"],
            }
        )
    return {"reports": reports}


@router.get("/reports/{session_id}")
def get_report_detail(session_id: str, _user: Dict = Depends(require_enterprise)) -> Dict:
    require_report_access(session_id, _user)
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT s.*, t.title AS task_title, t.lab_id, t.project_state, t.pass_score,
                   t.weights_json, t.redlines_json, t.budget_cny
            FROM sessions s
            JOIN tasks t ON s.task_id = t.id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到对应实训会话")
        subs = conn.execute(
            "SELECT * FROM submissions WHERE session_id = ? ORDER BY round_no DESC",
            (session_id,),
        ).fetchall()

    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise HTTPException(status_code=404, detail=f"未找到实验靶场: {row['lab_id']}")
    latest_report = json.loads(row["latest_report_json"] or "{}")
    latest_sub = dict(subs[0]) if subs else None
    latest_report = current_delivery_report(dict(row), latest_sub)
    diff_text = compute_unified_diff(lab["starter_code"], row["current_code"])

    sandbox_output = json.loads(latest_sub["sandbox_output_json"]) if latest_sub else {}
    agent_review = json.loads(latest_sub["agent_review_json"]) if latest_sub else {}
    redline_violations = json.loads(latest_sub["redline_violations_json"]) if latest_sub else []
    qa_questions = json.loads(row["qa_questions_json"] or "[]")
    qa_answers = json.loads(row["qa_answers_json"] or "{}")

    cert = latest_report.get("certificate")
    if not cert and latest_sub and latest_report.get("scoring_complete"):
        cert = generate_certificate_fingerprint(
            {
                "session_id": session_id,
                "task_id": row["task_id"],
                "intern_name": row["intern_name"],
                "weighted_score": row["latest_score"],
                "delivery_ready": bool(latest_sub["delivery_ready"]),
                "timestamp": row["updated_at"],
            }
        )

    return {
        "session_id": session_id,
        "intern_name": row["intern_name"],
        "workstations": build_workstations(session_id),
        "review_readiness": review_material_checks(dict(row), lab),
        "task_title": row["task_title"],
        "lab_id": row["lab_id"],
        "project_state": row["project_state"],
        "state_label": lab["state_label"],
        "mode": row["mode"],
        "status": row["status"],
        "pass_score": row["pass_score"],
        "weights": json.loads(row["weights_json"]),
        "redlines": json.loads(row["redlines_json"]),
        "latest_score": latest_report.get("weighted_score"),
        "delivery_gate": latest_report.get("delivery_gate", {}),
        "stage_scores": latest_report.get("stage_scores", {}),
        "assessment": latest_report,
        "review_suggestions": agent_review.get("review_suggestions", []),
        "project_defects": agent_review.get("project_defects", []),
        "personal_gaps": agent_review.get("personal_gaps", []),
        "agent_trace": agent_review.get("agent_trace", []),
        "arbitration_summary": agent_review.get("arbitration_summary", ""),
        "redline_violations": redline_violations,
        "sandbox_output": sandbox_output,
        "code_diff": diff_text,
        "messages": json.loads(row["messages_json"] or "[]"),
        "qa_questions": qa_questions,
        "qa_evaluation": qa_answers if isinstance(qa_answers, dict) else {},
        "paste_events_count": row["paste_events_count"],
        "total_tokens": row["total_tokens"],
        "cache_hit_tokens": row["cache_hit_tokens"],
        "saved_gate_tokens": row["saved_gate_tokens"],
        "total_cost_cny": row["total_cost_cny"],
        "budget_cny": row["budget_cny"],
        "supervisor_decision": row["supervisor_decision"],
        "supervisor_note": row["supervisor_note"],
        "certificate": cert,
        "isolation_label": ISOLATION_LABEL,
        "blockchain_label": BLOCKCHAIN_LABEL,
        "rounds_count": len(subs),
    }


@router.post("/reports/{session_id}/decision")
def submit_supervisor_decision(
    session_id: str,
    req: SupervisorDecisionRequest,
    _user: Dict = Depends(require_enterprise),
) -> Dict:
    require_report_access(session_id, _user)
    if req.decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision 必须为 approved 或 rejected")
    with db_session() as conn:
        row = conn.execute("SELECT s.*,t.lab_id FROM sessions s JOIN tasks t ON t.id=s.task_id WHERE s.id=?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到对应实训会话")
        latest = conn.execute("SELECT * FROM submissions WHERE session_id=? ORDER BY round_no DESC LIMIT 1", (session_id,)).fetchone()
        if req.decision == "approved" and (not latest or not latest["gate_passed"] or not latest["sandbox_passed"] or not latest["delivery_ready"]):
            raise HTTPException(status_code=409, detail="最新提交必须通过静态检查、必过测试并达到交付要求，才能验收通过。")
        if req.decision == "approved":
            readiness = review_material_checks(dict(row), get_lab_by_id(row["lab_id"]))
            if readiness["blockers"]:
                raise HTTPException(status_code=409, detail="；".join(readiness["blockers"]))
        if req.decision == "rejected":
            invalidate_session_knowledge(conn, session_id)
        conn.execute(
            """
            UPDATE sessions
            SET supervisor_decision = ?, supervisor_note = ?, updated_at = ?, supervisor_submission_id = ?
            WHERE id = ?
            """,
            (req.decision, req.note.strip(), utc_now_iso(), latest["id"] if latest else "", session_id),
        )
    record_supervisor_review_episode(
        session_id=session_id,
        decision=req.decision,
        note=req.note,
        supervisor_name=_user.get("display_name", "王主管"),
    )
    return {"session_id": session_id, "supervisor_decision": req.decision, "supervisor_note": req.note.strip()}


@router.post("/reports/{session_id}/consolidate-sop/preview")
def preview_case_publication(session_id: str, _user: Dict = Depends(require_enterprise)) -> Dict:
    require_report_access(session_id,_user)
    from app.engine.memory_learning import preview_publication
    try:return preview_publication(session_id)
    except ValueError as exc:raise HTTPException(status_code=404,detail=str(exc))

@router.post("/reports/{session_id}/consolidate-sop")
def api_consolidate_sop(session_id: str, decision: Optional[KnowledgePublishDecision] = None, _user: Dict = Depends(require_enterprise)) -> Dict:
    require_report_access(session_id, _user)
    try:
        return consolidate_session_to_sop(session_id,decision.model_dump() if decision else None)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/roi-telemetry")
def get_roi_telemetry(_user: Dict = Depends(require_enterprise)) -> Dict:
    with db_session() as conn:
        sessions = [dict(r) for r in conn.execute("SELECT s.* FROM sessions s JOIN tasks t ON t.id=s.task_id WHERE t.created_by=?", (_user["id"],))]
        ledger = [dict(r) for r in conn.execute("SELECT l.* FROM token_ledger l JOIN sessions s ON s.id=l.session_id JOIN tasks t ON t.id=s.task_id WHERE t.created_by=?", (_user["id"],))]
        subs = [dict(r) for r in conn.execute("SELECT sub.* FROM submissions sub JOIN sessions s ON s.id=sub.session_id JOIN tasks t ON t.id=s.task_id WHERE t.created_by=?", (_user["id"],))]
    api_rows = [r for r in ledger if r["execution_type"] == "model_api"]
    prompt_sum = sum(r["prompt_tokens"] for r in api_rows)
    hit_sum = sum(r["cache_hit_tokens"] for r in api_rows)
    total_tokens = sum(r["prompt_tokens"] + r["completion_tokens"] for r in api_rows)
    total_cost = round(sum(r["cost_cny"] for r in api_rows), 6)
    saved_tokens = sum(r["saved_by_gate_tokens"] for r in ledger if r["execution_type"] == "local_check")
    active_count = len({r["session_id"] for r in subs})
    rule_counts = {"CWE-362": 0, "CWE-89": 0, "CWE-532": 0, "CWE-798": 0, "ENG-02": 0, "ENG-03": 0}
    offline_count = 0
    for sub in subs:
        review = json.loads(sub["agent_review_json"] or "{}")
        offline_count += int(bool(review.get("offline_fallback")))
        codes = set(review.get("hit_norm_codes", []))
        codes.update(d.get("rule_code") for d in review.get("project_defects", []))
        codes.update(d.get("code") for d in json.loads(sub["redline_violations_json"] or "[]"))
        for code in codes:
            if code in rule_counts:
                rule_counts[code] += 1
    for session in sessions:
        qa = json.loads(session["qa_answers_json"] or "{}")
        offline_count += int(isinstance(qa, dict) and bool(qa.get("offline_fallback")))
        offline_count += sum(bool(v.get("offline_fallback")) for v in json.loads(session["stage_deliverables_json"] or "{}").values() if isinstance(v, dict))
    return {
        "session_count": active_count,
        "api_calls_count": len(api_rows),
        "successful_api_calls_count": sum(r["execution_status"] == "completed" for r in api_rows),
        "failed_api_calls_count": sum(r["execution_status"] == "error" for r in api_rows),
        "unknown_usage_calls_count": sum(not r["usage_known"] for r in api_rows),
        "local_checks_count": sum(r["execution_type"] == "local_check" for r in ledger),
        "offline_evaluations_count": offline_count,
        "total_tokens": total_tokens,
        "cache_hit_tokens": hit_sum,
        "cumulative_cache_hit_rate": round(hit_sum/prompt_sum, 4) if prompt_sum else 0,
        "saved_gate_tokens": saved_tokens,
        "saved_gate_cny": round(saved_tokens/1_000_000*2.5, 4),
        "total_cost_cny": total_cost,
        "roi_comparison": {"ai_sandbox_cny_per_intern": round(total_cost/active_count, 6) if active_count else 0},
        "weakness_heatmap": [{"rule_code": k, "count": v} for k,v in rule_counts.items()],
        "data_provenance_label": "当前账号名下任务的实训记录；模型费用按已返回用量和配置单价估算，未返回用量的请求单列。",
        "isolation_label": ISOLATION_LABEL,
    }

