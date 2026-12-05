"""Local, evidence-preserving publication of approved engineering cases. No model calls."""

import ast
import difflib
import json
from typing import Any, Dict, List

from app.database import db_session, utc_now_iso
from app.engine.sanitizer import sanitize_text
from app.engine.scoring import review_material_checks, evaluate_delivery_gate


def _clean(value: str) -> str:
    return sanitize_text(value or "")["sanitized_text"]


def _facts(code: str) -> Dict[str, List[str]]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {"symbols": [], "exceptions": []}
    symbols = [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    exceptions = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.If)
                  and any(isinstance(child, ast.Raise) for child in ast.walk(n))]
    return {"symbols": list(dict.fromkeys(symbols)), "exceptions": exceptions[:8]}


def _checks(harness: str) -> List[str]:
    try:
        tree = ast.parse(harness)
    except SyntaxError:
        return []
    return [_clean(ast.unparse(n)) for n in ast.walk(tree) if isinstance(n, ast.Assert)][:16]


def invalidate_session_knowledge(conn, session_id: str) -> None:
    """Retain history but stop recalling knowledge after new work or a revoked approval."""
    conn.execute("UPDATE procedural_sops SET status = 'superseded' WHERE id IN "
                 "(SELECT sop_id FROM memory_case_studies WHERE session_id = ?)", (session_id,))
    conn.execute("UPDATE memory_relations SET status = 'superseded' WHERE source_ref IN "
                 "(SELECT id FROM memory_case_studies WHERE session_id = ?)", (session_id,))
    conn.execute("UPDATE memory_case_studies SET status = 'withdrawn' WHERE session_id = ? AND status != 'needs_review'", (session_id,))


def publish_verified_case(session_id: str) -> Dict[str, Any]:
    from app.data.labs import get_lab_by_id

    # Resolve custom labs before entering the write transaction (same database).
    with db_session() as conn:
        session = conn.execute("SELECT t.lab_id FROM sessions s JOIN tasks t ON s.task_id=t.id WHERE s.id=?", (session_id,)).fetchone()
    if not session:
        raise ValueError("未找到实训会话")
    lab = get_lab_by_id(session["lab_id"])
    if not lab:
        raise ValueError("未找到对应项目")

    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT s.*, t.title AS task_title, t.redlines_json, t.lab_id, t.pass_score "
                           "FROM sessions s JOIN tasks t ON t.id=s.task_id WHERE s.id=?", (session_id,)).fetchone()
        latest = conn.execute("SELECT * FROM submissions WHERE session_id=? ORDER BY round_no DESC LIMIT 1", (session_id,)).fetchone()
        if row["supervisor_decision"] != "approved":
            raise PermissionError("请先完成主管验收，再发布团队经验。")
        if not latest or not latest["gate_passed"] or not latest["sandbox_passed"]:
            raise PermissionError("最新提交必须同时通过静态检查和沙箱验证，才能沉淀经验。")
        readiness = review_material_checks(dict(row), lab)
        gate = evaluate_delivery_gate(latest["weighted_score"], row["pass_score"], json.loads(latest["redline_violations_json"]), gate_passed=bool(latest["gate_passed"]), sandbox_passed=bool(latest["sandbox_passed"]))
        if readiness["blockers"] or not gate["delivery_ready"]:
            raise PermissionError("交付材料、追问或成绩尚未达到当前验收要求，请补齐并重新复核。")
        if row["supervisor_submission_id"] != latest["id"]:
            raise PermissionError("主管签批未绑定最新提交，请重新复核。")

        failed = conn.execute("SELECT code, sandbox_output_json FROM submissions WHERE session_id=? "
                              "AND round_no < ? AND sandbox_passed=0 ORDER BY round_no DESC LIMIT 1",
                              (session_id, latest["round_no"])).fetchone()
        before = failed["code"] if failed else lab["starter_code"]
        after = latest["code"]
        files = json.loads(row["project_files_json"] or "[]")
        extracted = [_facts(f["content"]) for f in files if f["path"].endswith(".py")] if files else [_facts(after)]
        facts = {"symbols": list(dict.fromkeys(symbol for fact in extracted for symbol in fact["symbols"])),
                 "exceptions": list(dict.fromkeys(branch for fact in extracted for branch in fact["exceptions"]))[:8]}
        diff = "\n".join(difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm=""))
        if not diff:
            raise PermissionError("未发现相对旧实现的代码变更，不能生成修复经验。")
        failed_output = json.loads(failed["sandbox_output_json"] or "{}") if failed else {}
        validation = json.loads(latest["sandbox_output_json"] or "{}")
        if not validation.get("passed"):
            raise PermissionError("沙箱验证记录不完整，不能发布。")
        checks = _checks(lab.get("test_harness_code", ""))
        preconditions = [_clean(lab["brief"]), "适用接口：" + ", ".join(facts["symbols"])]
        exceptions = [_clean(x) for x in facts["exceptions"]] or ["未从实现提取到显式抛异常分支；复用前按项目契约补充检查。"]
        why = _clean(row["supervisor_note"] or "主管已复核本次修复。")
        if failed:
            why += "\n此前提交的失败证据：" + _clean(str(failed_output.get("stdout") or failed_output.get("stderr") or "沙箱未通过"))[:1600]
        else:
            why += "\n旧实现取自项目初始代码；本会话没有旧版失败实测，不推断其事故原因。"

        refs = []
        for code in json.loads(row["redlines_json"] or "[]"):
            norm = conn.execute("SELECT code, version FROM enterprise_norms WHERE code=? AND status='active' AND access_role='all'", (code,)).fetchone()
            if norm:
                refs.append(f"{norm['code']}@{norm['version']}")
        case_id, sop_id = f"case_{latest['id']}", f"sop_{latest['id']}"
        prior = conn.execute("SELECT * FROM memory_case_studies WHERE id=?", (case_id,)).fetchone()
        if prior:
            active_refs = {f"{n['code']}@{n['version']}" for n in conn.execute("SELECT code,version FROM enterprise_norms WHERE status='active' AND access_role='all'")}
            if prior["status"] == "needs_review" or any(ref not in active_refs for ref in json.loads(prior["norm_refs_json"])):
                raise PermissionError("此案例引用的规范已更新；请按新规重新提交验证并复核，再发布新版本经验。")
        # Each submission has an immutable publication; retries do not create duplicate knowledge.
        now = utc_now_iso()
        title = _clean(row["task_title"]) + " · 已验证修复经验"
        steps = [
            "1. 确认适用范围与接口：" + "；".join(preconditions),
            "2. 对照旧实现与本次修改，定位需替换的逻辑：\n" + _clean(diff)[:6000],
            "3. 参考已通过验证的实现，保留接口与项目契约：\n" + _clean(after)[:6000],
            "4. 在目标项目重新运行同等验收断言：\n" + ("\n".join(checks) or "使用项目配置的 test_harness_code；未提取到可独立展示的 assert。"),
            "5. 检查异常和回退边界：\n" + "\n".join(exceptions),
        ]
        validation_snapshot = {
            "passed": True, "submission_id": latest["id"], "round_no": latest["round_no"],
            "stdout": _clean(str(validation.get("stdout", "")))[:4000],
            "checks": checks, "review_note": _clean(row["supervisor_note"]),
            "limitation": "仅证明本项目验收脚本通过；其他项目需重新验证。",
        }
        if not prior:
            conn.execute("INSERT INTO memory_case_studies "
                         "(id,session_id,submission_id,topic,title,code_symbol,why_abandoned,deprecated_code,replacement_code,"
                         "preconditions_json,validation_json,exceptions_json,norm_refs_json,sop_id,created_at,updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (case_id, session_id, latest["id"], f"project:{row['lab_id']}", title,
                          ", ".join(facts["symbols"]), why, _clean(before)[:6000], _clean(after)[:6000],
                          json.dumps(preconditions, ensure_ascii=False), json.dumps(validation_snapshot, ensure_ascii=False),
                          json.dumps(exceptions, ensure_ascii=False), json.dumps(refs), sop_id, now, now))
            conn.execute("INSERT INTO procedural_sops (id,title,domain,steps_json,source_refs_json,access_role,created_at) "
                         "VALUES (?,?,?,?,?,'all',?)", (sop_id, title + " · 操作流程", "已审核项目案例",
                          json.dumps(steps, ensure_ascii=False), json.dumps([case_id] + refs), now))
        else:
            # Re-approval can reactivate this exact verified version, preserving its snapshot.
            conn.execute("UPDATE memory_case_studies SET status='published' WHERE id=?", (case_id,))
            conn.execute("UPDATE procedural_sops SET status='active' WHERE id=?", (sop_id,))
            stored_sop = conn.execute("SELECT steps_json FROM procedural_sops WHERE id=?", (sop_id,)).fetchone()
            steps = json.loads(stored_sop["steps_json"])
        edges = [(symbol, "code_symbol", "已验证修复案例", case_id, "case") for symbol in facts["symbols"]]
        edges += [(case_id, "case", "形成操作流程", sop_id, "sop")]
        edges += [(case_id, "case", "参考规范", ref, "norm") for ref in refs]
        for index, (source, stype, relation, target, ttype) in enumerate(edges):
            conn.execute("INSERT INTO memory_relations (id,source_entity,source_type,relation,target_entity,target_type,source_ref,access_role,created_at) "
                         "VALUES (?,?,?,?,?,?,?,'all',?) ON CONFLICT(id) DO UPDATE SET status='active'",
                         (f"learn_{latest['id']}_{index}", source, stype, relation, target, ttype, case_id, now))
        conn.execute("UPDATE memory_episodes SET consolidated_to=? WHERE session_id=? AND event_type='verified_fix'", (case_id, session_id))

    return {"id": sop_id, "case_id": case_id, "title": title + " · 操作流程", "domain": "已审核项目案例",
            "steps": steps, "source_refs": [case_id] + refs, "preconditions": preconditions,
            "validation": validation_snapshot, "exceptions": exceptions, "created_at": prior["created_at"] if prior else now}
