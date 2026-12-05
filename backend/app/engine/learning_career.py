"""Training recommendations from actual submissions; optional questions never gate practice."""

import hashlib
import json
from app.engine.task_access import task_filter
from typing import Dict

from app.data.career import DIAGNOSTIC, LAB_SKILLS, SKILLS
from app.database import db_session, new_id, utc_now_iso


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def public_catalog():
    return {"skills": [{"id": key, "title": value} for key, value in SKILLS.items()],
            "diagnostic": [{k: v for k, v in q.items() if k not in ("answer", "feedback")} for q in DIAGNOSTIC]}


def profile_for(user_id):
    with db_session() as conn:
        row = conn.execute("SELECT focus_skills_json,weekly_hours,diagnostic_json,updated_at FROM learning_profiles WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return {"focus_skills": [], "weekly_hours": 3, "diagnostic": {}}
    diagnostic = json.loads(row["diagnostic_json"] or "{}")
    if diagnostic:
        diagnostic = {"items": [{k: value for k, value in item.items() if k in ("question_id", "skill", "correct", "feedback")} for item in diagnostic.get("items", [])],
                      "completed_at": diagnostic.get("completed_at"), "note": "可选练习热身，仅作提示参考，实际实训记录优先。"}
    return {"focus_skills": json.loads(row["focus_skills_json"] or "[]"), "weekly_hours": row["weekly_hours"],
            "diagnostic": diagnostic, "updated_at": row["updated_at"]}


def save_profile(user_id, req):
    if any(skill not in SKILLS for skill in req.focus_skills):
        raise ValueError("训练重点无效")
    with db_session() as conn:
        conn.execute("INSERT INTO learning_profiles (user_id,focus_skills_json,weekly_hours,updated_at) VALUES (?,?,?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET focus_skills_json=excluded.focus_skills_json,weekly_hours=excluded.weekly_hours,updated_at=excluded.updated_at",
                     (user_id, json.dumps(list(dict.fromkeys(req.focus_skills))), req.weekly_hours, utc_now_iso()))
    return profile_for(user_id)


def score_diagnostic(user_id, answers):
    questions = {q["id"]: q for q in DIAGNOSTIC}
    if not answers or any(key not in questions for key in answers):
        raise ValueError("可选择任意题目作答；请先回答至少一题")
    items = []
    for key, answer in answers.items():
        q = questions[key]
        if answer not in {opt["id"] for opt in q["options"]}:
            raise ValueError("练习选项无效")
        items.append({"question_id": key, "skill": q["skill"], "correct": answer == q["answer"], "feedback": q["feedback"]})
    result = {"items": items, "completed_at": utc_now_iso(), "note": "可选练习热身，仅作提示参考；无需做完全部题目，不计入实训评分。"}
    with db_session() as conn:
        conn.execute("INSERT INTO learning_profiles (user_id,diagnostic_json,updated_at) VALUES (?,?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET diagnostic_json=excluded.diagnostic_json,updated_at=excluded.updated_at",
                     (user_id, json.dumps(result, ensure_ascii=False), utc_now_iso()))
    return result


def _observations(user_id):
    with db_session() as conn:
        rows = conn.execute("SELECT s.*,t.lab_id,t.title AS task_title,t.competency_tags_json,"
                            "sub.id AS submission_id,sub.round_no,sub.gate_passed,sub.sandbox_passed,sub.weighted_score,"
                            "sub.agent_review_json,sub.redline_violations_json "
                            "FROM sessions s JOIN tasks t ON t.id=s.task_id "
                            "JOIN submissions sub ON sub.session_id=s.id AND sub.round_no=(SELECT MAX(round_no) FROM submissions WHERE session_id=s.id) "
                            "WHERE s.user_id=? ORDER BY s.updated_at DESC,s.id ASC", (user_id,)).fetchall()
    observed, portfolio = {}, []
    for raw in rows:
        r = dict(raw)
        qa = json.loads(r["qa_answers_json"] or "{}")
        review = json.loads(r["agent_review_json"] or "{}")
        declared = json.loads(r["competency_tags_json"] or "[]") or LAB_SKILLS.get(r["lab_id"], ["requirements", "implementation", "testing", "explanation"])
        qa_score = qa.get("understanding_score")
        passed = bool(r["gate_passed"] and r["sandbox_passed"] and not json.loads(r["redline_violations_json"] or "[]"))
        bound_approval = r["supervisor_decision"] == "approved" and r["supervisor_submission_id"] == r["submission_id"]
        # Guided practice is kept separate from independently reviewed training evidence.
        independent = passed and r["mode"] == "exam" and bound_approval and qa_score is not None and qa_score >= 70 and not qa.get("offline_fallback") and not review.get("offline_fallback")
        quality = "主管复核考核" if independent else "实训参考证据"
        source = {"session_id": r["id"], "task_id": r["task_id"], "submission_id": r["submission_id"], "round_no": r["round_no"],
                  "task_title": r["task_title"], "mode": r["mode"], "updated_at": r["updated_at"],
                  "sandbox_passed": bool(r["sandbox_passed"]), "gate_passed": bool(r["gate_passed"]),
                  "supervisor_approved": bound_approval, "quality": quality,
                  "hint_level": r["hint_level_used"], "offline_evaluation": bool(qa.get("offline_fallback") or review.get("offline_fallback"))}
        portfolio.append(source)
        def add(skill, score, note, verified_override=True):
            if skill in declared and skill not in observed:
                observed[skill] = {"score": round(max(0, min(100, float(score))), 1), "verified": independent and verified_override,
                                   "source": source, "note": note}
        implementation = next((float(score) for stage, score in review.get("stage_scores", {}).items() if any(k in stage for k in ("编码", "修复", "重构"))), 0.0)
        if not passed:
            implementation = min(40, implementation)
        elif r["mode"] == "training" and r["hint_level_used"] >= 3:
            implementation = min(70, implementation)
        add("implementation", implementation, "最近一次实现的评分；验证未通过时最高40，使用示范提示的训练最高70。")
        add("testing", 85 if passed else 30, "根据静态与沙箱结果形成的规则分，不等同于全面测试设计能力。")
        for skill in ("security", "concurrency"):
            if skill in declared:
                add(skill, implementation, "仅覆盖该任务声明的能力范围，结合实现与验证结果。")
        deliverables = json.loads(r["stage_deliverables_json"] or "{}")
        scores = [v["score"] for name, v in deliverables.items() if any(k in name for k in ("需求", "设计", "定位", "解读")) and isinstance(v, dict) and v.get("score") is not None]
        if scores:
            add("requirements", sum(scores)/len(scores), "仅使用实际提交并评阅的需求、设计或分析交付物。",
                not any(v.get("offline_fallback") for name,v in deliverables.items() if isinstance(v,dict) and any(k in name for k in ("需求","设计","定位","解读"))))
        if qa_score is not None:
            add("explanation", qa_score, "来自当前提交对应的代码追问；离线规则评价只作训练参考。")
    return observed, portfolio


def build_dashboard(user_id):
    profile = profile_for(user_id)
    observed, portfolio = _observations(user_id)
    warmup = {item["skill"]: item for item in profile["diagnostic"].get("items", [])}
    rows, priority = [], {}
    for skill, title in SKILLS.items():
        obs = observed.get(skill)
        score = obs["score"] if obs else None
        priority[skill] = max(0, 70-score) + (40 if score < 70 else 10) if obs else 40
        if skill in profile["focus_skills"]:
            priority[skill] += 50
        # Optional question feedback is a small tie-breaker only when no actual evidence exists.
        if not obs and skill in warmup and not warmup[skill]["correct"]:
            priority[skill] += 5
        rows.append({"id": skill, "title": title, "score": score,
                     "state": "已复核" if obs and obs["verified"] else "待补强" if obs and score < 70 else "有实训证据" if obs else "待验证",
                     "evidence": obs, "feedback": obs["note"] if obs else "通过实际任务建立证据；无需先完成测评。"})
    clause, params = task_filter({"id": user_id, "role": "intern"}, "t")
    with db_session() as conn:
        tasks = [dict(r) for r in conn.execute("SELECT t.id,t.title,t.lab_id,t.mode,t.competency_tags_json FROM tasks t WHERE " + clause +
                                              " ORDER BY CASE WHEN t.id LIKE 'task_default_%' THEN 0 ELSE 1 END,t.created_at,t.id", params)]
        saved = conn.execute("SELECT id,created_at,evidence_hash FROM learning_plan_runs WHERE user_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1", (user_id,)).fetchone()
    ranked, seen_labs = [], set()
    for task in tasks:
        if task["mode"] != "training" or task["lab_id"] in seen_labs:
            continue
        tags = json.loads(task["competency_tags_json"] or "[]") or LAB_SKILLS.get(task["lab_id"], ["implementation", "testing"])
        focus = sorted((key for key in tags if key in priority), key=lambda key: priority[key], reverse=True)
        if not focus:
            continue
        seen_labs.add(task["lab_id"])
        relevant_sources = [observed[key]["source"] for key in focus if key in observed]
        failed = any(not s["gate_passed"] or not s["sandbox_passed"] for s in relevant_sources)
        reason = ("最近提交未通过检查，建议先补强" if failed else "结合最近实训记录，建议继续练习" if relevant_sources else "尚无对应实训记录，可直接开始练习")
        reason += "：" + "、".join(SKILLS[key] for key in focus[:2]) + "。"
        ranked.append({"task_id": task["id"], "title": task["title"], "focus": [{"id": key, "title": SKILLS[key]} for key in focus[:2]],
                       "priority": max(priority[key] for key in focus)+0.1*sum(priority[key] for key in focus)/len(focus), "reason": reason,
                       "source_session_ids": list(dict.fromkeys(s["session_id"] for s in relevant_sources))})
    ranked.sort(key=lambda item: (-item["priority"], item["task_id"]))
    remaining, plan = profile["weekly_hours"]*60, []
    for task in ranked[:3]:
        if remaining <= 0:
            break
        minutes = min(60, remaining)
        remaining -= minutes
        plan.append({**task, "suggested_minutes": minutes})
    focus = sorted(SKILLS, key=lambda key: priority[key], reverse=True)
    return {"profile": profile, "competencies": rows, "plan": plan, "portfolio": portfolio,
            "saved_plan": dict(saved) if saved else None, "next_focus": [SKILLS[key] for key in focus[:2]],
            "evidence_hash": digest({"observed": observed, "profile": profile}),
            "method_note": "优先参考真实提交、运行检查与代码追问。可选热身不计分，不作为开始实训的前置条件。"}


def save_plan(user_id):
    result = build_dashboard(user_id)
    plan_id = new_id("plan")
    with db_session() as conn:
        conn.execute("INSERT INTO learning_plan_runs (id,user_id,snapshot_json,evidence_hash,created_at) VALUES (?,?,?,?,?)",
                     (plan_id, user_id, json.dumps(result, ensure_ascii=False), result["evidence_hash"], utc_now_iso()))
    return {"id": plan_id, "evidence_hash": result["evidence_hash"], "plan": result["plan"]}
