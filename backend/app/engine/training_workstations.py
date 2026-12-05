"""Four workstations with deterministic source-linked records, not self-issued approval."""
import hashlib
import json

from app.data.labs import get_lab_by_id
from app.database import db_session, utc_now_iso
from app.engine.learning_career import digest
from app.engine.task_contract import public_task_facts
from app.engine.scoring import review_material_checks
from app.engine.assessment_policy import RUBRIC


def _event(conn, session_id, role, event_type, source_ref, payload):
    key = "event_" + digest([session_id, role, event_type, source_ref, payload])[:32]
    conn.execute("INSERT OR IGNORE INTO training_events (id,session_id,role_id,event_type,source_ref,payload_json,created_at) VALUES (?,?,?,?,?,?,?)",
                 (key, session_id, role, event_type, source_ref, json.dumps(payload, ensure_ascii=False), utc_now_iso()))


def build_workstations(session_id):
    with db_session() as conn:
        raw = conn.execute("SELECT s.*,t.title AS task_title,t.lab_id,t.custom_brief,t.weights_json,t.redlines_json,t.pass_score "
                           "FROM sessions s JOIN tasks t ON t.id=s.task_id WHERE s.id=?", (session_id,)).fetchone()
    if not raw:
        raise ValueError("未找到实训会话")
    row = dict(raw)
    lab = get_lab_by_id(row["lab_id"])
    if not lab:
        raise ValueError("未找到对应项目")
    with db_session() as conn:
        contract = conn.execute("SELECT * FROM training_contracts WHERE session_id=?", (session_id,)).fetchone()
        if not contract:
            refs = []
            for code in json.loads(row["redlines_json"]):
                n = conn.execute("SELECT id,code,version,title FROM enterprise_norms WHERE code=? AND status='active' AND access_role='all'", (code,)).fetchone()
                if n:
                    refs.append(dict(n))
            snapshot = {"task_id": row["task_id"], "title": row["task_title"], "goal": lab["brief"] + ("\n【本次补充】\n" + row["custom_brief"] if row["custom_brief"] else ""),
                        "mode": row["mode"], "milestones": lab["pipeline_stages"], "weights": json.loads(row["weights_json"]),
                        "pass_score": row["pass_score"], "norm_refs": refs,
                        "scoring_policy": RUBRIC,
                        "test_harness_hash": hashlib.sha256(lab.get("test_harness_code", "").encode()).hexdigest(),
                        "acceptance": ["提交本人的分析与实现", "通过静态与沙箱检查", "完成当前代码追问且理解评分达到70分", "由主管进行最终复核"],
                        **public_task_facts(lab)}
            conn.execute("INSERT OR IGNORE INTO training_contracts VALUES (?,?,?,?)", (session_id, json.dumps(snapshot, ensure_ascii=False), digest(snapshot), utc_now_iso()))
            contract = conn.execute("SELECT * FROM training_contracts WHERE session_id=?", (session_id,)).fetchone()
        spec = json.loads(contract["snapshot_json"])
        if "interfaces" not in spec:
            spec.update(public_task_facts(lab))
            conn.execute("UPDATE training_contracts SET snapshot_json=?,content_hash=? WHERE session_id=?", (json.dumps(spec,ensure_ascii=False),digest(spec),session_id))
            contract = conn.execute("SELECT * FROM training_contracts WHERE session_id=?", (session_id,)).fetchone()
        _event(conn, session_id, "P-01", "acceptance_defined", row["task_id"], {"contract_hash": contract["content_hash"]})
        subs = [dict(r) for r in conn.execute("SELECT * FROM submissions WHERE session_id=? ORDER BY round_no", (session_id,))]
        for sub in subs:
            _event(conn, session_id, "M-01", "implementation_submitted", sub["id"], {"round_no": sub["round_no"], "code_hash": hashlib.sha256(sub["code"].encode()).hexdigest()})
            _event(conn, session_id, "Q-01", "independent_checks_recorded", sub["id"], {"gate_passed": bool(sub["gate_passed"]), "sandbox_passed": bool(sub["sandbox_passed"]), "redline_count": len(json.loads(sub["redline_violations_json"]))})
        qa = json.loads(row["qa_answers_json"] or "{}")
        latest = subs[-1] if subs else None
        if qa and latest:
            _event(conn, session_id, "Q-01", "understanding_reviewed", latest["id"], {"evaluation_hash": digest(qa), "score": qa.get("understanding_score"), "offline": bool(qa.get("offline_fallback"))})
        for ep in conn.execute("SELECT id,rule_code FROM memory_episodes WHERE session_id=? AND event_type='supervisor_review'", (session_id,)):
            _event(conn, session_id, "human", "supervisor_review", ep["id"], {"decision": ep["rule_code"]})
        cases = [dict(r) for r in conn.execute("SELECT c.id,e.submission_id,c.status,c.sop_id,e.status AS evidence_status "
                                             "FROM memory_case_evidence e JOIN memory_case_studies c ON c.id=e.case_id WHERE e.session_id=?",(session_id,))]
        for c in cases:
            _event(conn, session_id, "D-01", "knowledge_publication_state", c["id"], {"submission_id": c["submission_id"], "status": c["status"], "sop_id": c["sop_id"]})
        references_ok = all(conn.execute("SELECT 1 FROM enterprise_norms WHERE id=?", (ref["id"],)).fetchone() for ref in spec["norm_refs"])
        events = [dict(r) for r in conn.execute("SELECT * FROM training_events WHERE session_id=? ORDER BY rowid", (session_id,))]
    approved = bool(latest and row["supervisor_decision"] == "approved" and row["supervisor_submission_id"] == latest["id"])
    technical_ok = bool(latest and latest["gate_passed"] and latest["sandbox_passed"] and not json.loads(latest["redline_violations_json"]))
    readiness = review_material_checks(row, lab)
    checks = {"reports_complete": readiness["reports_complete"], "contract": True, "code": bool(latest), "test_run": bool(latest), "technical_pass": technical_ok,
              "understanding": readiness["understanding_passed"], "supervisor_approval": approved, "references_resolve": references_ok}
    stations = [
        {"id": "P-01", "title": "客户代表", "actor": "产品经理 Agent", "status": "验收标准已记录", "detail": "澄清业务诉求与边界，保留目标和验收标准；最终签批由主管完成。"},
        {"id": "M-01", "title": "生产者", "actor": "学生 + 分级 AI 提示", "status": f"已提交 {len(subs)} 个版本" if latest else "等待学生实施", "detail": "学生负责方案与实现；训练可用提示，考核限制辅助。实现者不能给自己签批。"},
        {"id": "Q-01", "title": "质检员", "actor": "沙箱 + 多领域评审", "status": "技术检查通过" if technical_ok else "发现问题，需修复" if latest else "等待提交", "detail": "按固定验收脚本独立运行检查，记录结果并进行代码追问；模型评分不替代运行证据。"},
        {"id": "D-01", "title": "档案员", "actor": "证据归档与记忆引擎", "status": "证据齐全" if all(checks.values()) else "草稿，待补充证据", "detail": "校验材料、引用与版本关联，生成证据包；通过验证和主管批准后才发布经验。"},
    ]
    for event in events:
        event["payload"] = json.loads(event.pop("payload_json"))
    return {"contract": spec, "contract_hash": contract["content_hash"], "stations": stations,
            "completeness": checks, "events": events, "cases": cases,
            "test_source": "企业提供的验收脚本" if lab.get("is_custom") else "平台预置验收脚本",
            "test_contract_hash": hashlib.sha256(lab.get("test_harness_code", "").encode()).hexdigest()}


def evidence_package(session_id):
    state = build_workstations(session_id)
    with db_session() as conn:
        row = conn.execute("SELECT id,task_id,user_id,intern_name,mode,supervisor_decision,supervisor_submission_id,updated_at,stage_deliverables_json,qa_answers_json FROM sessions WHERE id=?", (session_id,)).fetchone()
        subs = [dict(r) for r in conn.execute("SELECT id,round_no,code,diff_text,gate_passed,gate_issues_json,sandbox_passed,sandbox_output_json,created_at FROM submissions WHERE session_id=? ORDER BY round_no", (session_id,))]
    for sub in subs:
        sub["gate_issues"] = json.loads(sub.pop("gate_issues_json"))
        sub["sandbox_output"] = json.loads(sub.pop("sandbox_output_json"))
    packet = {"schema": "devsandbox.training-evidence.v1", "session": {k: row[k] for k in ("id", "task_id", "intern_name", "mode", "supervisor_decision", "supervisor_submission_id", "updated_at")},
              "state": state, "submissions": subs, "deliverables": json.loads(row["stage_deliverables_json"]),
              "understanding": json.loads(row["qa_answers_json"]),
              "status": "reviewed" if all(state["completeness"].values()) else "draft",
              "scope": "实训交付与能力复核材料；不代表已上线的生产技能或正式职业资质。"}
    return {**packet, "content_sha256": digest(packet)}

