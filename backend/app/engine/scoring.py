"""Deterministic Python scoring, Red-Line veto, progress delta, and SHA-256 certificate payload."""

import hashlib
import json
from typing import Dict, List, Optional

from app.config import BLOCKCHAIN_LABEL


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
) -> Dict:
    """Red-Line one-vote veto: delivery_ready requires BOTH score >= pass_score AND 0 redline violations."""
    has_redline = len(redline_violations) > 0
    score_ok = weighted_score >= pass_score
    delivery_ready = score_ok and (not has_redline)

    if delivery_ready:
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
        "redline_count": len(redline_violations),
    }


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
