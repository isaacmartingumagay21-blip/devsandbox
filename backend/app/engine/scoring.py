"""Deterministic Python scoring, Red-Line veto, progress delta, and SHA-256 certificate payload."""

import hashlib
import json
from typing import Dict, List, Optional

from app.config import BLOCKCHAIN_LABEL
from app.engine.assessment_policy import assessment, POLICY_VERSION


def required_report_stages(stages):
    return [s for s in stages if not any(k in s for k in ("编码", "修复", "重构", "压测", "测试", "追问"))]


def review_material_checks(row, lab):
    reports = json.loads(row.get("stage_deliverables_json") or "{}")
    qa = json.loads(row.get("qa_answers_json") or "{}")
    missing = [s for s in required_report_stages(lab["pipeline_stages"]) if not isinstance(reports.get(s), dict) or not reports[s].get("content", "").strip()]
    understanding = isinstance(qa, dict) and float(qa.get("understanding_score", 0)) >= 70
    blockers = (["待提交：" + "、".join(missing)] if missing else [])
    if not understanding:
        blockers.append("当前版本代码追问需完成且理解评分达到70分")
    return {"reports_complete": not missing, "understanding_passed": understanding, "blockers": blockers}


def clamp_score(value: float) -> float:
    return round(max(0.0, min(100.0, float(value))), 1)


def compute_weighted_score(stage_scores: Dict[str, float], stage_weights: Dict[str, float]) -> float:
    """Compute exact weighted total score in Python (never rely on LLM arithmetic)."""
    total_weight = sum(float(w) for w in stage_weights.values())
    if total_weight <= 0:
        return 0.0
    weighted_sum = 0.0
    for stage_name, weight in stage_weights.items():
        score = clamp_score(stage_scores.get(stage_name, 0.0))
        weighted_sum += score * (float(weight) / total_weight)
    return round(weighted_sum, 1)


def evaluate_delivery_gate(
    weighted_score: float,
    pass_score: float,
    redline_violations: List[Dict],
    *,
    gate_passed: bool = False,
    sandbox_passed: bool = False,
    scoring_complete: bool = True,
    understanding_passed: bool = True,
) -> Dict:
    """Scores never override the current submission's mandatory technical checks."""
    has_redline = len(redline_violations) > 0
    score_ok = weighted_score >= pass_score
    technical_ok = bool(gate_passed and sandbox_passed)
    delivery_ready = technical_ok and score_ok and (not has_redline) and scoring_complete and understanding_passed

    if not technical_ok:
        status_label = "检查未通过 · 暂不可进入终审"
        summary = "当前版本尚未通过静态检查或必过测试，请修复后重交；总分待全部阶段完成评价后计算。"
    elif not scoring_complete:
        status_label = "材料未齐 · 总分待完成"
        summary = "当前阶段记录已保存，全部报告、技术验证与代码追问完成评价后计算总分。"
    elif not understanding_passed:
        status_label = "理解核验未通过 · 暂不可进入终审"
        summary = "代码追问理解评分需达到70分，请根据反馈补强。"
    elif delivery_ready:
        status_label = "绿灯 · 符合企业交付标准"
        summary = f"加权总分 {weighted_score} 分（达标线 {pass_score} 分），交付红线违规 0 项，允许进入主管终审签批。"
    elif has_redline:
        codes = "、".join(v.get("code", "REDLINE") for v in redline_violations)
        status_label = "红灯阻断 · 触发交付红线一票否决"
        summary = f"加权总分 {weighted_score} 分，但命中交付红线（{codes}），严禁直接交付客户，必须修复后重验。"
    else:
        status_label = "黄灯未达标 · 综合分低于及格线"
        summary = f"加权总分 {weighted_score} 分低于企业设定及格线 {pass_score} 分，建议结合缺陷清单定向补强。"

    return {
        "delivery_ready": delivery_ready,
        "status_label": status_label,
        "summary": summary,
        "score_ok": score_ok,
        "technical_passed": technical_ok,
        "redline_count": len(redline_violations),
        "scoring_complete": scoring_complete,
    }


def current_delivery_report(row, latest):
    """Re-evaluate stored reports as well, so legacy green labels cannot bypass policy."""
    report = json.loads(row.get("latest_report_json") or "{}")
    if latest:
        from app.data.labs import get_lab_by_id
        lab = get_lab_by_id(row["lab_id"])
        evidence = assessment(row, lab, latest)
        qa = json.loads(row.get("qa_answers_json") or "{}")
        gate = evaluate_delivery_gate(evidence["weighted_score"] or 0, float(row["pass_score"]),
                                     json.loads(latest["redline_violations_json"]),
                                     gate_passed=bool(latest["gate_passed"]), sandbox_passed=bool(latest["sandbox_passed"]),
                                     scoring_complete=evidence["scoring_complete"], understanding_passed=float(qa.get("understanding_score", 0)) >= 70)
        report.update(evidence, delivery_gate=gate, delivery_ready=gate["delivery_ready"], delivery_policy_version=3)
        report.pop("certificate", None)
        if evidence["scoring_complete"]:
            report["certificate"] = generate_certificate_fingerprint(report)
    return report


def persist_assessment(session_id):
    from app.database import db_session
    with db_session() as conn:
        raw = conn.execute("SELECT s.*,t.lab_id,t.pass_score,t.weights_json FROM sessions s JOIN tasks t ON t.id=s.task_id WHERE s.id=?", (session_id,)).fetchone()
        latest = conn.execute("SELECT * FROM submissions WHERE session_id=? ORDER BY round_no DESC LIMIT 1", (session_id,)).fetchone()
        if not raw or not latest:
            return
        row, latest = dict(raw), dict(latest)
        report = current_delivery_report(row, latest)
        review = json.loads(latest["agent_review_json"])
        review.update(stage_scores=report["stage_scores"], assessment_policy=POLICY_VERSION)
        conn.execute("UPDATE submissions SET agent_review_json=?,weighted_score=?,delivery_ready=? WHERE id=?", (json.dumps(review,ensure_ascii=False), report["weighted_score"] or 0, int(report["delivery_ready"]), latest["id"]))
        conn.execute("UPDATE sessions SET latest_score=?,latest_report_json=?,status=? WHERE id=?", (report["weighted_score"], json.dumps(report,ensure_ascii=False), "completed" if report["scoring_complete"] else "in_progress", session_id))


def compute_score_delta(
    prev_score: Optional[float],
    curr_score: float,
    prev_defects_count: Optional[int],
    curr_defects_count: int,
) -> Dict:
    if prev_score is None:
        return {
            "has_previous": False,
            "prev_score": None,
            "curr_score": curr_score,
            "score_delta": None,
            "resolved_defects": 0,
        }
    delta = round(curr_score - prev_score, 1)
    resolved = max(0, (prev_defects_count or 0) - curr_defects_count)
    return {
        "has_previous": True,
        "prev_score": prev_score,
        "curr_score": curr_score,
        "score_delta": delta,
        "resolved_defects": resolved,
    }


def generate_certificate_fingerprint(report_payload: Dict) -> Dict:
    """Compute deterministic local SHA-256 fingerprint & People-Chain-ready payload."""
    canonical = json.dumps(report_payload, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {
        "sha256": digest,
        "status": "local_sha256_ready_for_people_chain",
        "label": BLOCKCHAIN_LABEL,
        "people_chain_payload": {
            "schema_version": "devsandbox.cert.v1",
            "adapter_target": "people_chain_open_attestation_reserved",
            "content_sha256": digest,
            "canonical_summary": {
                "session_id": report_payload.get("session_id"),
                "task_id": report_payload.get("task_id"),
                "intern_name": report_payload.get("intern_name"),
                "weighted_score": report_payload.get("weighted_score"),
                "delivery_ready": report_payload.get("delivery_ready"),
                "timestamp": report_payload.get("timestamp"),
            },
        },
    }
