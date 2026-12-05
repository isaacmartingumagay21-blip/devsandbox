"""Evidence-based training recommendations and explicit prototype job matching rules."""

import hashlib
import json
from typing import Dict

from app.data.career import DIAGNOSTIC, LAB_SKILLS, ROLES, SKILLS
from app.database import db_session, new_id, utc_now_iso


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def public_catalog():
    return {"skills": [{"id": key, "title": value} for key, value in SKILLS.items()],
            "roles": [{"id": key, **value} for key, value in ROLES.items()],
            "diagnostic": [{k: v for k, v in q.items() if k not in ("answer", "feedback")} for q in DIAGNOSTIC]}


def profile_for(user_id):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM learning_profiles WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        return {"target_role": "backend", "weekly_hours": 3, "share_with_enterprise": False, "diagnostic": {}}
    item = dict(row)
    item["share_with_enterprise"] = bool(item["share_with_enterprise"])
    item["diagnostic"] = json.loads(item.pop("diagnostic_json"))
    return item


def save_profile(user_id, req):
    if req.target_role not in ROLES:
        raise ValueError("请选择已有岗位方向")
    with db_session() as conn:
        conn.execute("INSERT INTO learning_profiles (user_id,target_role,weekly_hours,share_with_enterprise,updated_at) VALUES (?,?,?,?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET target_role=excluded.target_role,weekly_hours=excluded.weekly_hours,"
                     "share_with_enterprise=excluded.share_with_enterprise,updated_at=excluded.updated_at",
                     (user_id, req.target_role, req.weekly_hours, int(req.share_with_enterprise), utc_now_iso()))
    return profile_for(user_id)


def score_diagnostic(user_id, answers):
    if set(answers) != {q["id"] for q in DIAGNOSTIC}:
        raise ValueError("请完成全部六道测评题")
    items = []
    for q in DIAGNOSTIC:
        if answers[q["id"]] not in {opt["id"] for opt in q["options"]}:
            raise ValueError("测评选项无效")
        correct = answers[q["id"]] == q["answer"]
        items.append({"skill": q["skill"], "correct": correct, "score": 60 if correct else 20, "feedback": q["feedback"]})
    result = {"items": items, "completed_at": utc_now_iso(), "note": "六道基础题仅用于安排起点，不替代实训、考核或招聘评价。"}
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
        # A training reference/hint is useful for practice, not independent employment proof.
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
        implementation = float(r["weighted_score"])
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
    diagnostic = {i["skill"]: i for i in profile["diagnostic"].get("items", [])}
    requirements = ROLES[profile["target_role"]]["requirements"]
    rows = []
    for skill, label in SKILLS.items():
        obs = observed.get(skill)
        baseline = diagnostic.get(skill)
        effective = obs["score"] if obs else baseline["score"] if baseline else None
        rows.append({"id": skill, "title": label, "score": obs["score"] if obs else None,
                     "diagnostic_score": baseline["score"] if baseline else None, "target": requirements.get(skill),
                     "gap": max(0, requirements.get(skill, 0) - (effective or 0)) if skill in requirements else 0,
                     "state": "已复核" if obs and obs["verified"] else "有实训证据" if obs else "仅初测" if baseline else "待验证",
                     "evidence": obs, "feedback": baseline["feedback"] if baseline else "先完成基础测评或实训，建立能力证据。"})
    with db_session() as conn:
        tasks = [dict(r) for r in conn.execute("SELECT id,title,lab_id,mode,competency_tags_json FROM tasks "
                                              "ORDER BY CASE WHEN id LIKE 'task_default_%' THEN 0 ELSE 1 END,created_at,id")]
        jobs = [dict(r) for r in conn.execute("SELECT * FROM career_jobs ORDER BY source_kind,created_at DESC,id")]
        saved = conn.execute("SELECT id,created_at,evidence_hash FROM learning_plan_runs WHERE user_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1", (user_id,)).fetchone()
    priority = {r["id"]: r["gap"] + (15 if r["state"] in ("待验证", "仅初测") else 0) for r in rows if r["id"] in requirements}
    ranked = []
    seen_labs = set()
    for t in tasks:
        if t["mode"] != "training" or t["lab_id"] in seen_labs:
            continue
        tags = json.loads(t["competency_tags_json"] or "[]") or LAB_SKILLS.get(t["lab_id"], ["implementation", "testing"])
        focus = sorted((s for s in tags if s in priority), key=lambda s: priority[s], reverse=True)
        if not focus:
            continue
        seen_labs.add(t["lab_id"])
        ranked.append({"task_id": t["id"], "title": t["title"], "focus": [{"id": k, "title": SKILLS[k]} for k in focus[:2]],
                       "priority": max(priority[k] for k in focus) + 0.1*sum(priority[k] for k in focus)/len(focus),
                       "reason": "针对" + "、".join(SKILLS[k] for k in focus[:2]) + "补充实战证据；完成代码、验证及追问后再看变化。"})
    ranked.sort(key=lambda t: (-t["priority"], t["task_id"]))
    remaining = profile["weekly_hours"] * 60
    plan = []
    for t in ranked[:3]:
        if remaining <= 0:
            break
        minutes = min(60, remaining)
        remaining -= minutes
        plan.append({**t, "suggested_minutes": minutes, "completed": any(p["task_id"] == t["task_id"] and p["sandbox_passed"] for p in portfolio)})
    matches = []
    for job in jobs:
        reqs = json.loads(job["requirements_json"])
        missing, gaps, attained, verified = [], [], 0, 0
        for key, target in reqs.items():
            obs = observed.get(key)
            if not obs:
                missing.append(SKILLS[key])
                continue
            attained += min(1, obs["score"]/max(1, target))
            verified += bool(obs["verified"] and obs["score"] >= target)
            if obs["score"] < target:
                gaps.append({"skill": SKILLS[key], "score": obs["score"], "target": target})
        fit = round(100*attained/max(1,len(reqs)))
        coverage = round(100*(len(reqs)-len(missing))/max(1,len(reqs)))
        matches.append({"id": job["id"], "title": job["title"], "description": job["description"], "role_id": job["role_id"],
                        "source_kind": job["source_kind"], "requirements": [{"id": k, "title": SKILLS[k], "target": v} for k,v in reqs.items()],
                        "fit_score": fit, "evidence_coverage": coverage, "missing_evidence": missing, "gaps": gaps,
                        "verified_requirements": verified, "requirement_count": len(reqs),
                        "status": "建议进入面试复核" if verified == len(reqs) else "待实训验证" if not coverage else "建议补强后复核"})
    matches.sort(key=lambda j: (j["role_id"] == profile["target_role"], j["fit_score"]), reverse=True)
    gaps = sorted((r for r in rows if r["target"] is not None), key=lambda r: -r["gap"])
    roadmap = [
        {"phase": "建立起点", "action": "完成六题基础测评并选择目标岗位", "done": bool(diagnostic)},
        {"phase": "定向实训", "action": "按个人计划完成代码、边界验证和针对代码的追问", "done": any(p["sandbox_passed"] for p in portfolio)},
        {"phase": "独立能力核验", "action": "参加企业考核，提交分析交付物，完成追问并由主管复核", "done": any(p["quality"] == "主管复核考核" for p in portfolio)},
        {"phase": "岗位评估", "action": "查看岗位要求、补齐待验证能力，授权后将证据提供给企业复核", "done": bool(profile["share_with_enterprise"] and portfolio)},
    ]
    return {"profile": profile, "competencies": rows, "plan": plan, "roadmap": roadmap, "matches": matches,
            "portfolio": portfolio, "saved_plan": dict(saved) if saved else None,
            "evidence_hash": digest({"observed": observed, "profile": profile}),
            "next_focus": [r["title"] for r in gaps[:2]],
            "method_note": "符合度按岗位模板阈值与最近实训证据逐项计算；未验证项不贡献分数。初测不参与岗位符合度，分数不是录用概率。"}


def save_plan(user_id):
    result = build_dashboard(user_id)
    plan_id = new_id("plan")
    with db_session() as conn:
        conn.execute("INSERT INTO learning_plan_runs (id,user_id,snapshot_json,evidence_hash,created_at) VALUES (?,?,?,?,?)",
                     (plan_id, user_id, json.dumps(result, ensure_ascii=False), result["evidence_hash"], utc_now_iso()))
    return {"id": plan_id, "evidence_hash": result["evidence_hash"], "plan": result["plan"]}
