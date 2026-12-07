"""A bounded, learner-owned history snapshot used to select core interview topics."""
import json
from app.database import db_session
from app.engine.question_planner import QUESTION_POLICY_VERSION, topic_for


def question_context(bundle):
    row = bundle["row"]
    failures, previous_questions, weak = [], [], set()
    evaluations, feedback = [], []
    for submission in bundle["subs"][1:4]:
        if not submission["sandbox_passed"]:
            sandbox = json.loads(submission["sandbox_output_json"] or "{}")
            failures.append({"stdout": sandbox.get("stdout", "")[:700], "rules": sandbox.get("detected_rule_codes", [])})
            for code in sandbox.get("detected_rule_codes", []):
                topic = {"CWE-89": "isolation", "CWE-532": "privacy", "CWE-362": "inventory"}.get(code)
                if topic:
                    weak.add(topic)
        evaluations.append(json.loads(submission["agent_review_json"] or "{}").get("qa_evaluation", {}))
    with db_session() as conn:
        contract = conn.execute("SELECT snapshot_json FROM training_contracts WHERE session_id=?", (row["id"],)).fetchone()
        past = conn.execute("SELECT qa_questions_json,qa_answers_json FROM sessions WHERE user_id=? AND task_id=? AND id<>? ORDER BY updated_at DESC LIMIT 3", (row["user_id"], row["task_id"], row["id"])).fetchall()
    for past_row in past:
        previous_questions.extend(q.get("question", "")[:500] for q in json.loads(past_row["qa_questions_json"] or "[]"))
        evaluations.append(json.loads(past_row["qa_answers_json"] or "{}"))
    for evaluation in evaluations:
        # Older/unanswered sessions store [] (or null), not a scored object.
        if not isinstance(evaluation, dict):
            continue
        raw_pairs = evaluation.get("qa_pairs")
        pairs = {q["id"]: q for q in (raw_pairs if isinstance(raw_pairs, list) else [])
                 if isinstance(q, dict) and q.get("id")}
        previous_questions.extend(q.get("question", "")[:500] for q in pairs.values() if q.get("question"))
        raw_scores = evaluation.get("item_scores")
        for item in (raw_scores if isinstance(raw_scores, list) else []):
            if not isinstance(item, dict):
                continue
            try:
                score = float(item.get("score", 100))
            except (ValueError, TypeError):
                continue
            if score < 70:
                question = pairs.get(item.get("id"), {})
                focus_id = question.get("focus_id") or topic_for(question.get("question", "") + str(item.get("comment", "")))
                weak.add(focus_id)
                feedback.append({"focus_id": focus_id, "question": question.get("question", "")[:500], "score": score, "comment": str(item.get("comment", ""))[:400]})
                if question.get("question"):
                    previous_questions.append(question["question"][:500])
    return {"version": QUESTION_POLICY_VERSION, "contract": json.loads(contract[0]) if contract else None,
            "previous_failures": failures[:2], "previous_questions": list(dict.fromkeys(previous_questions))[-6:],
            "weak_topics": sorted(weak), "weak_feedback": feedback[:3], "hint_level": int(row["hint_level_used"])}
