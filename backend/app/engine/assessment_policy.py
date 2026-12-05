"""Evidence-backed stage grades. Model advice never creates a test or Q&A grade."""
import json

POLICY_VERSION = "evidence-grading-v1"
RUBRIC = {
    "version": POLICY_VERSION,
    "implementation": "技术验收分：静态检查40分，已发布用例通过60分；不等同于代码质量满分。",
    "testing": "已发布必过用例全部通过100分，运行失败0分，未运行待完成；不代表未执行的并发或性能测试。",
    "reports": "仅评价实际提交的报告：需求准确性、接口与边界覆盖、结构与验证方案；不增加工单外要求。",
    "qa": "仅评价当前代码对应的实际追问回答，理解评分达到70分才可进入终审。",
    "total": "所有必需阶段均评价后，按企业发布的权重计算总分；AI改进建议不计分。",
}


def stage_kind(name):
    if "追问" in name:
        return "qa"
    if any(k in name for k in ("压测", "测试")):
        return "testing"
    if any(k in name for k in ("编码", "修复", "重构")):
        return "coding"
    return "report"


def assessment(row, lab, latest):
    reports = json.loads(row.get("stage_deliverables_json") or "{}")
    qa = json.loads(row.get("qa_answers_json") or "{}")
    scores, states = {}, {}
    sandbox = json.loads(latest.get("sandbox_output_json") or "{}") if latest else {}
    for stage in lab["pipeline_stages"]:
        kind = stage_kind(stage)
        score, source = None, "pending"
        if kind == "report" and reports.get(stage, {}).get("content", "").strip():
            score = reports[stage].get("score")
            source = "local_rubric" if reports[stage].get("offline_fallback") else "report_evaluation"
        elif kind == "coding" and latest:
            score = (40 if latest["gate_passed"] else 0) + (60 if latest["sandbox_passed"] else 0)
            source = "static_and_published_tests"
        elif kind == "testing" and latest and latest["gate_passed"]:
            score = 100 if latest["sandbox_passed"] else 0
            source = "published_test_run"
        elif kind == "qa" and latest:
            score = qa.get("understanding_score")
            source = "local_rubric" if qa.get("offline_fallback") else "submitted_answers"
        if score is not None:
            scores[stage] = round(max(0, min(100, float(score))), 1)
        states[stage] = {"status": "evaluated" if score is not None else "pending", "score": scores.get(stage), "source": source}
    weights = json.loads(row["weights_json"])
    complete = bool(latest and len(scores) == len(lab["pipeline_stages"]))
    weight_sum = sum(float(w) for w in weights.values())
    total = round(sum(scores.get(s, 0) * float(w) for s, w in weights.items()) / weight_sum, 1) if complete and weight_sum > 0 else None
    return {"policy_version": POLICY_VERSION, "scoring_complete": complete, "stage_scores": scores,
            "stage_states": states, "weighted_score": total, "rubric": RUBRIC,
            "test_evidence": {"passed": bool(latest and latest["sandbox_passed"]), "elapsed_ms": sandbox.get("elapsed_ms"),
                              "scope": "企业发布用例" if lab.get("is_custom") else "平台固定用例",
                              "performance_claim": "仅记录本次用例执行耗时，不推断未测试的性能或并发能力"}}


def ground_code_review(review, lab, sandbox):
    """Keep raw model conclusions auditable, separate from reproducible defects."""
    review = dict(review)
    review["raw_model_stage_scores"] = review.get("stage_scores", {})
    review["raw_model_summary"] = review.get("architect_summary", "")
    review["review_suggestions"] = review.get("project_defects", [])
    review["project_defects"] = [] if sandbox.get("passed") else [{
        "line": 1, "severity": "warning", "rule_code": "TEST-FAIL", "title": "已发布验收用例未通过",
        "plain_explanation": sandbox.get("stdout", "请查看运行证据"), "evidence_source": "published_test_run",
    }]
    review["stage_scores"] = {}
    review["personal_gaps"] = []
    review["architect_summary"] = ("已发布验收用例全部通过。" if sandbox.get("passed") else "已发布验收用例未通过，请按运行证据修正。") + "技术分由静态检查与固定用例计算；AI建议不计分，未完成阶段不评分。"
    review["assessment_policy"] = POLICY_VERSION
    return review
