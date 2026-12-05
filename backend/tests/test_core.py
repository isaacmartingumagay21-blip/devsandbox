from conftest import complete_materials
"""Core automated verification tests for DevSandbox engines and APIs."""

import os
import json
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.data.labs import GOLDEN_LABS
from app.database import init_db
from app.engine.agents import architect_code_review, compute_unified_diff
from app.engine.auth import hash_password, verify_password
from app.engine.sandbox import run_isolated_harness
from app.engine.sanitizer import sanitize_text
from app.engine.scoring import (
    compute_score_delta,
    compute_weighted_score,
    evaluate_delivery_gate,
    generate_certificate_fingerprint,
)
from app.engine.zero_token_gate import run_zero_token_gate
from app.main import app


def test_zero_token_gate_blocks_syntax_forbidden_and_secrets():
    # 1. Syntax error
    res_syn = run_zero_token_gate("def broken(:\n    pass", ["broken"])
    assert not res_syn["passed"]
    assert res_syn["estimated_saved_tokens"] > 0
    assert any(i["rule_code"] == "SYNTAX-01" for i in res_syn["issues"])

    # 2. Forbidden os.system
    res_os = run_zero_token_gate("import os\ndef claim_coupon():\n    os.system('dir')\n", ["claim_coupon"])
    assert not res_os["passed"]
    assert any(i["rule_code"] == "SEC-AST-03" for i in res_os["issues"])

    # 3. Hardcoded sk- API key
    res_sec = run_zero_token_gate(
        "API_KEY = 'sk-1234567890abcdef'\ndef claim_coupon():\n    return True\n",
        ["claim_coupon"],
    )
    assert not res_sec["passed"]
    assert any(i["rule_code"] == "CWE-798" for i in res_sec["issues"])

    # 4. Missing required symbol
    res_sym = run_zero_token_gate("def other_fn():\n    return 1\n", ["claim_coupon"])
    assert not res_sym["passed"]
    assert any(i["rule_code"] == "CONTRACT-01" for i in res_sym["issues"])


def test_lab1_concurrency_reproducible_oversell_and_reference_pass():
    lab1 = GOLDEN_LABS["lab_concurrency_hotfix"]
    # Starter code must reproducibly oversell across 5 consecutive runs without database locked
    for _ in range(5):
        bad_res = run_isolated_harness("lab_concurrency_hotfix", lab1["starter_code"])
        assert bad_res["passed"] is False
        assert bad_res["final_stock"] < 0 or bad_res["total_claims"] > 10
        assert bad_res["db_errors"] == 0, f"Unexpected DB errors: {bad_res.get('errors')}"
        assert "CWE-362" in bad_res["detected_rule_codes"]

    # Reference fix must pass cleanly
    good_res = run_isolated_harness("lab_concurrency_hotfix", lab1["reference_code"])
    assert good_res["passed"] is True, good_res
    assert good_res["final_stock"] == 0
    assert good_res["total_claims"] == 10
    assert good_res["db_errors"] == 0


def test_lab2_sqli_and_redaction_harness():
    lab2 = GOLDEN_LABS["lab_sqli_redaction"]
    bad_res = run_isolated_harness("lab_sqli_redaction", lab2["starter_code"])
    assert bad_res["passed"] is False
    assert "CWE-89" in bad_res["detected_rule_codes"]
    assert "CWE-532" in bad_res["detected_rule_codes"]

    good_res = run_isolated_harness("lab_sqli_redaction", lab2["reference_code"])
    assert good_res["passed"] is True, good_res


def test_lab3_ratelimit_and_refund_policy_harness():
    lab3 = GOLDEN_LABS["lab_ratelimit_api"]
    bad_res = run_isolated_harness("lab_ratelimit_api", lab3["starter_code"])
    assert bad_res["passed"] is False
    assert "ENG-02" in bad_res["detected_rule_codes"]
    assert "ENG-03" in bad_res["detected_rule_codes"]

    good_res = run_isolated_harness("lab_ratelimit_api", lab3["reference_code"])
    assert good_res["passed"] is True, good_res


def test_scoring_redline_veto_sha256_and_sanitizer():
    scores = {"阶段A": 90, "阶段B": 85, "阶段C": 80, "阶段D": 95}
    weights = {"阶段A": 20, "阶段B": 30, "阶段C": 30, "阶段D": 20}
    total = compute_weighted_score(scores, weights)
    assert total == 86.5

    # Red-line veto must block delivery even if total score >= 75
    blocked_gate = evaluate_delivery_gate(
        weighted_score=total,
        pass_score=75.0,
        redline_violations=[{"code": "CWE-89", "title": "SQL注入"}],
    )
    assert blocked_gate["delivery_ready"] is False

    ready_gate = evaluate_delivery_gate(weighted_score=total, pass_score=75.0, redline_violations=[], gate_passed=True, sandbox_passed=True)
    assert ready_gate["delivery_ready"] is True

    delta = compute_score_delta(62.0, 89.5, 3, 1)
    assert delta["score_delta"] == 27.5
    assert delta["resolved_defects"] == 2

    payload = {"session_id": "s1", "task_id": "t1", "intern_name": "张三", "weighted_score": 86.5, "delivery_ready": True, "timestamp": "2026-12-03T00:00:00Z"}
    cert1 = generate_certificate_fingerprint(payload)
    cert2 = generate_certificate_fingerprint(payload)
    assert cert1["sha256"] == cert2["sha256"]
    assert len(cert1["sha256"]) == 64

    san = sanitize_text("连接 mysql://root:1234@db.local/app 内网 192.168.1.10 密钥 sk-abc12345678 手机 13812345678")
    assert san["replacements_count"] == 4
    assert "sk-abc12345678" not in san["sanitized_text"]
    assert "13812345678" not in san["sanitized_text"]
    assert "192.168.1.10" not in san["sanitized_text"]


def test_auth_rbac_and_password_hashing(monkeypatch):
    monkeypatch.setenv("ENTERPRISE_INVITE_CODE", "test-invite")
    h = hash_password("pass1234")
    assert verify_password("pass1234", h) is True
    assert verify_password("wrong", h) is False

    init_db()
    with TestClient(app) as client:
        # Unauthenticated requests to protected endpoints must return 401
        assert client.get("/api/enterprise/tasks").status_code == 401
        assert client.get("/api/intern/labs").status_code == 401
        assert client.get("/api/auth/me").status_code == 401

        # Register a new student & a new enterprise user
        reg_stu = client.post(
            "/api/auth/register",
            json={
                "username": "stu_new",
                "password": "stu_pwd_99",
                "display_name": "赵同学",
                "role": "intern",
                "org_name": "计算机学院",
            },
        )
        assert reg_stu.status_code == 200
        stu_token = reg_stu.json()["token"]
        assert reg_stu.json()["user"]["role"] == "intern"

        reg_ent = client.post(
            "/api/auth/register",
            json={
                "username": "ent_new",
                "password": "ent_pwd_99",
                "display_name": "陈主管",
                "role": "enterprise",
                "org_name": "云起科技",
                "enterprise_invite_code": "test-invite",
            },
        )
        assert reg_ent.status_code == 200
        ent_token = reg_ent.json()["token"]

        # Verify /me returns exact identity
        me_stu = client.get("/api/auth/me", headers={"Authorization": f"Bearer {stu_token}"})
        assert me_stu.status_code == 200
        assert me_stu.json()["user"]["role"] == "intern"
        assert me_stu.json()["user"]["display_name"] == "赵同学"

        # Intern CANNOT access enterprise-only endpoints (HTTP 403)
        assert (
            client.post(
                "/api/enterprise/tasks",
                headers={"Authorization": f"Bearer {stu_token}"},
                json={"lab_id": "lab_concurrency_hotfix", "mode": "exam"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/enterprise/reports",
                headers={"Authorization": f"Bearer {stu_token}"},
            ).status_code
            == 403
        )

        # Enterprise CAN access enterprise-only endpoints
        assert (
            client.get(
                "/api/enterprise/reports",
                headers={"Authorization": f"Bearer {ent_token}"},
            ).status_code
            == 200
        )

        # Seeded demo login works
        demo_login = client.post(
            "/api/auth/login",
            json={"username": "student", "password": "123456"},
        )
        assert demo_login.status_code == 200
        assert demo_login.json()["user"]["role"] == "intern"

        # Logout revokes token
        assert (
            client.post("/api/auth/logout", headers={"Authorization": f"Bearer {stu_token}"}).status_code
            == 200
        )
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {stu_token}"}).status_code == 401


def test_fastapi_end_to_end_flow():
    init_db()
    with TestClient(app) as client:
        status_r = client.get("/api/demo/status")
        assert status_r.status_code == 200
        assert "isolation_label" in status_r.json()

        # Login as enterprise and as intern
        ent_login = client.post("/api/auth/login", json={"username": "enterprise", "password": "123456"})
        assert ent_login.status_code == 200
        ent_headers = {"Authorization": f"Bearer {ent_login.json()['token']}"}

        stu_login = client.post("/api/auth/login", json={"username": "student", "password": "123456"})
        assert stu_login.status_code == 200
        stu_headers = {"Authorization": f"Bearer {stu_login.json()['token']}"}

        base_r = client.get("/api/enterprise/baselines", headers=ent_headers)
        assert base_r.status_code == 200
        assert len(base_r.json()["baselines"]) == 3

        # Create an exam task for Lab 1 as enterprise
        task_r = client.post(
            "/api/enterprise/tasks",
            headers=ent_headers,
            json={
                "lab_id": "lab_concurrency_hotfix",
                "mode": "exam",
                "baseline_id": "anti_loss",
                "budget_cny": 1.0,
                "pass_score": 75.0,
            },
        )
        assert task_r.status_code == 200
        task_id = task_r.json()["id"]
        assert client.post("/api/intern/tasks/join", headers=stu_headers, json={"invite_code": task_r.json()["invite_code"]}).status_code == 200
        invite_code = task_r.json()["invite_code"]

        # Invite code lookup works (200) and invalid code returns 404
        by_code_r = client.get(f"/api/intern/tasks/by-code/{invite_code}", headers=stu_headers)
        assert by_code_r.status_code == 200
        assert by_code_r.json()["task"]["id"] == task_id
        assert client.get("/api/intern/tasks/by-code/NO-SUCH-CODE", headers=stu_headers).status_code == 404

        # Start intern session as intern (bound strictly to logged-in display_name "李同学")
        sess_r = client.post(
            "/api/intern/sessions",
            headers=stu_headers,
            json={"task_id": task_id, "intern_name": "伪造名字"},
        )
        assert sess_r.status_code == 200
        assert sess_r.json()["intern_name"] == "李同学"
        sess_id = sess_r.json()["session_id"]

        # Hints must be locked (403) in exam mode
        hint_r = client.post(
            f"/api/intern/sessions/{sess_id}/hint",
            headers=stu_headers,
            json={"level": 1},
        )
        assert hint_r.status_code == 403

        # Submit fixed code
        fixed_code = GOLDEN_LABS["lab_concurrency_hotfix"]["reference_code"]
        sub_r = client.post(
            f"/api/intern/sessions/{sess_id}/submit",
            headers=stu_headers,
            json={"code": fixed_code, "paste_events_count": 1},
        )
        assert sub_r.status_code == 200
        sub_data = sub_r.json()
        assert sub_data["latest_submission"]["sandbox_passed"] is True

        # Generate & submit targeted Q&A
        qa_gen_r = client.post(
            f"/api/intern/sessions/{sess_id}/targeted-qa/generate",
            headers=stu_headers,
        )
        assert qa_gen_r.status_code == 200
        questions = qa_gen_r.json()["questions"]
        assert len(questions) >= 2

        qa_sub_r = client.post(
            f"/api/intern/sessions/{sess_id}/targeted-qa/submit",
            headers=stu_headers,
            json={
                "answers": [
                    {"id": q["id"], "answer": "BEGIN IMMEDIATE 获取写锁，配合唯一索引与 rowcount 原子事务回滚防止超卖", "elapsed_sec": 25, "timed_out": False}
                    for q in questions
                ],
                "paste_events_count": 0,
            },
        )
        assert qa_sub_r.status_code == 200
        # Q&A alone cannot complete a session whose analysis report is still missing.
        assert qa_sub_r.json()["status"] == "in_progress"
        assert qa_sub_r.json()["latest_score"] is None
        assert not qa_sub_r.json()["latest_report"]["scoring_complete"]

        # Supervisor inspection & approval as enterprise
        rep_r = client.get(f"/api/enterprise/reports/{sess_id}", headers=ent_headers)
        assert rep_r.status_code == 200
        assert rep_r.json()["paste_events_count"] == 1

        completed = complete_materials(client, sess_id, stu_headers)
        assert completed["status"] == "completed"
        assert completed["latest_report"]["scoring_complete"]
        dec_r = client.post(
            f"/api/enterprise/reports/{sess_id}/decision",
            headers=ent_headers,
            json={"decision": "approved", "note": "并发修复与追问原理掌握扎实，准予交付。"},
        )
        assert dec_r.status_code == 200
        assert dec_r.json()["supervisor_decision"] == "approved"

        # Student sees their own session history + supervisor approval & note
        my_sess_r = client.get("/api/intern/sessions", headers=stu_headers)
        assert my_sess_r.status_code == 200
        my_list = my_sess_r.json()["sessions"]
        assert any(
            s["session_id"] == sess_id
            and s["supervisor_decision"] == "approved"
            and "准予交付" in s["supervisor_note"]
            for s in my_list
        )

        # Another student cannot access the first student's session (HTTP 403)
        other_reg = client.post(
            "/api/auth/register",
            json={
                "username": "stu_other",
                "password": "pwd_other_123",
                "display_name": "钱同学",
                "role": "intern",
            },
        )
        assert other_reg.status_code == 200
        other_headers = {"Authorization": f"Bearer {other_reg.json()['token']}"}
        assert client.get(f"/api/intern/sessions/{sess_id}", headers=other_headers).status_code == 403


def test_multi_agent_parallel_tool_calling_and_arbiter():
    init_db()
    # 1. Buggy Lab 2 code (SQLi + PII leak)
    lab2 = GOLDEN_LABS["lab_sqli_redaction"]
    sb2 = run_isolated_harness("lab_sqli_redaction", lab2["starter_code"])
    rev2 = architect_code_review(
        session_id="sess_ma_buggy",
        lab=lab2,
        current_code=lab2["starter_code"],
        diff_text=compute_unified_diff(lab2["starter_code"], lab2["starter_code"]),
        sandbox_result=sb2,
        chat_history=[],
        redlines=["CWE-89", "CWE-532"],
        budget_cny=1.0,
    )
    trace2 = rev2.get("agent_trace", [])
    assert len(trace2) == 4
    agent_names2 = {a["agent_name"] for a in trace2}
    assert "安全合规专员 Agent" in agent_names2
    assert "并发与性能专员 Agent" in agent_names2
    assert "业务契约与流程专员 Agent" in agent_names2
    assert "总审仲裁 Agent (Arbiter)" in agent_names2
    for ag in trace2:
        assert len(ag["tools_called"]) >= 1, f"{ag['agent_name']} did not call any tool"
    assert rev2.get("arbitration_summary")

    # 2. Clean Lab 1 reference fix
    lab1 = GOLDEN_LABS["lab_concurrency_hotfix"]
    sb1 = run_isolated_harness("lab_concurrency_hotfix", lab1["reference_code"])
    rev1 = architect_code_review(
        session_id="sess_ma_clean",
        lab=lab1,
        current_code=lab1["reference_code"],
        diff_text=compute_unified_diff(lab1["starter_code"], lab1["reference_code"]),
        sandbox_result=sb1,
        chat_history=[{"role": "intern", "content": "并发上限和原子锁怎么保证？"}],
        redlines=["CWE-362"],
        budget_cny=1.0,
    )
    trace1 = rev1.get("agent_trace", [])
    assert len(trace1) == 4
    for ag in trace1:
        assert len(ag["tools_called"]) >= 1
    assert any("CWE-362" in str(c) or "ENG-01" in str(c) for c in rev1.get("hit_norm_codes", [])) or len(rev1["stage_scores"]) == 4


def test_clean_personal_gaps_filters_agent_meta_critiques():
    from app.engine.specialist_agents import _clean_personal_gaps

    leaked = [
        "并发与性能专员：将常规工程规范 ENG-02 误提升为并发红线",
        "总审仲裁驳回安全专员的误报",
        "并发事务锁意识不足，未识别先查后扣竞态窗口",
    ]
    cleaned = _clean_personal_gaps(leaked, ["备选学生短板"])
    assert cleaned == ["并发事务锁意识不足，未识别先查后扣竞态窗口"]

    # When all primary items are agent meta-critiques, fall back cleanly to student gaps
    cleaned_fallback = _clean_personal_gaps(
        ["安全合规专员 Agent 过度挑剔"],
        ["专员 Agent 内部备注", "修改代码前尚未向产品经理澄清限流边界"],
    )
    assert cleaned_fallback == ["修改代码前尚未向产品经理澄清限流边界"]


def test_stage_deliverable_scoring_and_persistence():
    from app.engine.agents import evaluate_stage_deliverable

    init_db()
    lab3 = GOLDEN_LABS["lab_ratelimit_api"]
    spec_text = (
        "1. 业务目标：实现带限流与规则校验的退款资格核验服务。\n"
        "2. 限流契约：单个 client_id 在 1.0 秒滑动窗口最多 5 次请求，超限返回 code=429。\n"
        "3. 退款边界：仅 0 <= order_days <= 7 且 is_opened=False 允许退款（code=200, approved=True）。\n"
        "4. 异常策略：order_days < 0 或非数值返回 code=400。"
    )
    direct = evaluate_stage_deliverable(
        session_id="sess_unit_deliv",
        lab=lab3,
        stage_name="模糊需求澄清",
        content=spec_text,
        chat_history=[],
        budget_cny=1.0,
    )
    assert isinstance(direct["score"], float)
    assert 0.0 <= direct["score"] <= 100.0
    assert direct["summary"]

    with TestClient(app) as client:
        stu_login = client.post("/api/auth/login", json={"username": "student", "password": "123456"})
        assert stu_login.status_code == 200
        stu_headers = {"Authorization": f"Bearer {stu_login.json()['token']}"}

        sess_r = client.post(
            "/api/intern/sessions",
            headers=stu_headers,
            json={"task_id": "task_default_ratelimit"},
        )
        assert sess_r.status_code == 200
        sess_id = sess_r.json()["session_id"]

        deliv_r = client.post(
            f"/api/intern/sessions/{sess_id}/stage-deliverable",
            headers=stu_headers,
            json={"stage_name": "模糊需求澄清", "content": spec_text},
        )
        assert deliv_r.status_code == 200
        deliv_map = deliv_r.json()["stage_deliverables"]
        assert "模糊需求澄清" in deliv_map
        assert isinstance(deliv_map["模糊需求澄清"]["score"], (int, float))
        assert deliv_map["模糊需求澄清"]["score"] > 0

        get_r = client.get(f"/api/intern/sessions/{sess_id}", headers=stu_headers)
        assert get_r.status_code == 200
        assert get_r.json()["stage_deliverables"]["模糊需求澄清"]["content"] == spec_text


def test_layered_memory_consolidation_rbac_multihop_and_sop():
    from app.database import db_session
    from app.engine.memory_engine import (
        consolidate_session_to_sop,
        query_layered_memory,
        upsert_norm_with_consolidation,
    )

    init_db()

    # 1. RBAC blocks enterprise_only norm for intern, allows for enterprise
    intern_res = query_layered_memory("核心生产双活主库 db-prod-master 切换阈值是多少？", role="intern")
    assert intern_res["blocked_restricted_count"] >= 1
    assert all(it["code"] != "INTERNAL-DB-01" for it in intern_res["matched_items"])

    ent_res = query_layered_memory("核心生产双活主库 db-prod-master 切换阈值是多少？", role="enterprise")
    assert any(it["code"] == "INTERNAL-DB-01" for it in ent_res["matched_items"])

    # 2. Cross-modal multi-hop graph resolves code symbol -> domain -> incident -> norm
    hop_res = query_layered_memory("修改 app/service.py::claim_coupon 会关联什么事故和规范？", role="intern")
    assert hop_res["route"] == "semantic_graph"
    assert any("INC-2025-1112" in p for p in hop_res["graph_paths"])
    assert any("CWE-362" in it["code"] for it in hop_res["matched_items"])

    # 3. Write-time conflict consolidation archives superseded norm rather than blindly overwriting
    res_up = upsert_norm_with_consolidation(
        code="CWE-532-REV",
        title="2026 订单日志手机号强制四位掩码规范",
        category="安全合规",
        severity="redline",
        is_redline=True,
        content="所有订单查询日志禁止明文记录 11 位手机号，统一脱敏为 138****5678 格式。",
        access_role="all",
        supersedes_codes=["CWE-532"],
    )
    assert res_up["consolidation_action"] in ("supersede_explicit", "revise")
    assert res_up["supersedes_code"] != ""

    with db_session() as conn:
        sup_row = conn.execute(
            "SELECT status FROM enterprise_norms WHERE code = ?",
            (res_up["supersedes_code"],),
        ).fetchone()
        assert sup_row is not None and sup_row["status"] == "superseded"

    # 4. Approved session -> procedural SOP consolidation
    with TestClient(app) as client:
        ent_login = client.post("/api/auth/login", json={"username": "enterprise", "password": "123456"})
        ent_headers = {"Authorization": f"Bearer {ent_login.json()['token']}"}
        stu_login = client.post("/api/auth/login", json={"username": "student", "password": "123456"})
        stu_headers = {"Authorization": f"Bearer {stu_login.json()['token']}"}
        s_r = client.post("/api/intern/sessions", headers=stu_headers, json={"task_id": "task_default_concurrency"})
        sid = s_r.json()["session_id"]
        qa_r = client.post(f"/api/intern/sessions/{sid}/targeted-qa/generate", headers=stu_headers)
        assert qa_r.status_code == 400
        assert client.post(f"/api/enterprise/reports/{sid}/consolidate-sop", headers=ent_headers).status_code == 409
        submit = client.post(f"/api/intern/sessions/{sid}/submit", headers=stu_headers,
                             json={"code": GOLDEN_LABS["lab_concurrency_hotfix"]["reference_code"]})
        assert submit.status_code == 200
        assert submit.json()["latest_submission"]["sandbox_passed"]
        complete_materials(client, sid, stu_headers)
        client.post(f"/api/enterprise/reports/{sid}/decision", headers=ent_headers,
                    json={"decision": "approved", "note": "使用事务和条件更新，压测验证通过。"})
        sop_r = client.post(f"/api/enterprise/reports/{sid}/consolidate-sop", headers=ent_headers)
        assert sop_r.status_code == 200, sop_r.text
        assert len(sop_r.json()["steps"]) == 5
        assert "BEGIN IMMEDIATE" in "\n".join(sop_r.json()["steps"])
        assert sop_r.json()["validation"]["passed"]

    # 5. Zero-API AST deprecated pattern detection, intern weakness lifecycle & 0.35x exponential decay
    from app.engine.memory_engine import (
        detect_deprecated_code_patterns,
        get_intern_memory_state,
        record_submission_memory_lifecycle,
        record_supervisor_review_episode,
    )

    lab1 = GOLDEN_LABS["lab_concurrency_hotfix"]
    buggy_hits = detect_deprecated_code_patterns(lab1["starter_code"], lab_id="lab_concurrency_hotfix", record_hit=False)
    assert any(h["topic"] == "concurrency_stock" and h["incident_ref"] == "INC-2025-1112" for h in buggy_hits)
    assert "BEGIN IMMEDIATE" in buggy_hits[0]["replacement_code"]

    clean_hits = detect_deprecated_code_patterns(lab1["reference_code"], lab_id="lab_concurrency_hotfix", record_hit=False)
    assert clean_hits == []

    record_submission_memory_lifecycle(
        user_id="user_student_demo",
        intern_name="李同学",
        session_id="sess_mem_life",
        lab_id="lab_concurrency_hotfix",
        prev_code=lab1["starter_code"],
        new_code=lab1["starter_code"],
        sandbox_passed=False,
        detected_rules=["CWE-362"],
    )
    st_fail = get_intern_memory_state("user_student_demo")
    assert any(s["topic"] == "concurrency_stock" and s["status"] == "reinforcing" and s["weakness_weight"] > 0.3 for s in st_fail)

    record_submission_memory_lifecycle(
        user_id="user_student_demo",
        intern_name="李同学",
        session_id="sess_mem_life",
        lab_id="lab_concurrency_hotfix",
        prev_code=lab1["starter_code"],
        new_code=lab1["reference_code"],
        sandbox_passed=True,
        detected_rules=[],
    )
    st_pass = get_intern_memory_state("user_student_demo")
    assert any(s["topic"] == "concurrency_stock" and s["status"] == "digested" and s["weakness_weight"] < 0.25 for s in st_pass)

    ep_sup = record_supervisor_review_episode(sid, "approved", "并发原子锁实测通过，经验入库。", "王主管")
    assert ep_sup.get("episode_id")


def test_custom_lab_creation_and_isolated_assert_execution():
    init_db()
    with TestClient(app) as client:
        ent_login = client.post("/api/auth/login", json={"username": "enterprise", "password": "123456"})
        assert ent_login.status_code == 200
        ent_headers = {"Authorization": f"Bearer {ent_login.json()['token']}"}

        stu_login = client.post("/api/auth/login", json={"username": "student", "password": "123456"})
        assert stu_login.status_code == 200
        stu_headers = {"Authorization": f"Bearer {stu_login.json()['token']}"}

        # 1. Dangerous test harness importing subprocess must be blocked (400)
        bad_lab_r = client.post(
            "/api/enterprise/labs",
            headers=ent_headers,
            json={
                "title": "危险自定义脚本拦截测试",
                "project_state": "unstarted",
                "brief": "验证平台 0 词元安全门禁会阻断包含 subprocess 的自定义测试脚本。",
                "starter_code": "def f(x):\n    return x\n",
                "test_harness_code": "import subprocess\nfrom candidate import f\nassert f(1) == 1\n",
            },
        )
        assert bad_lab_r.status_code == 400

        # 2. Valid custom project lab creation
        starter_py = (
            "def calc_order_total(amount: float, discount: float) -> float:\n"
            "    return amount - discount\n"
        )
        harness_py = (
            "from candidate import calc_order_total\n"
            "assert calc_order_total(100.0, 20.0) == 80.0\n"
            "assert calc_order_total(10.0, 50.0) == 0.0, '不允许负金额资损'\n"
        )
        ok_lab_r = client.post(
            "/api/enterprise/labs",
            headers=ent_headers,
            json={
                "title": "自定义阶梯优惠计价接口",
                "project_state": "unstarted",
                "brief": "实现 calc_order_total(amount, discount)，严禁满减后出现负数实付金额。",
                "starter_code": starter_py,
                "test_harness_code": harness_py,
            },
        )
        assert ok_lab_r.status_code == 200
        custom_lab = ok_lab_r.json()["lab"]
        assert custom_lab["is_custom"] is True
        assert "calc_order_total" in custom_lab["required_symbols"]

        # 3. Create task & verify intern submission hits custom isolated asserts
        task_r = client.post(
            "/api/enterprise/tasks",
            headers=ent_headers,
            json={"lab_id": custom_lab["id"], "mode": "training", "baseline_id": "agile_delivery"},
        )
        assert task_r.status_code == 200
        task_id = task_r.json()["id"]
        assert client.post("/api/intern/tasks/join", headers=stu_headers, json={"invite_code": task_r.json()["invite_code"]}).status_code == 200

        sess_r = client.post("/api/intern/sessions", headers=stu_headers, json={"task_id": task_id})
        assert sess_r.status_code == 200
        sess_id = sess_r.json()["session_id"]

        sub_fail = client.post(
            f"/api/intern/sessions/{sess_id}/submit",
            headers=stu_headers,
            json={"code": starter_py},
        )
        assert sub_fail.status_code == 200
        assert sub_fail.json()["latest_submission"]["sandbox_passed"] is False
        assert "不允许负金额资损" in sub_fail.json()["latest_submission"]["sandbox_output"]["stdout"]

        fixed_py = (
            "def calc_order_total(amount: float, discount: float) -> float:\n"
            "    return max(0.0, amount - discount)\n"
        )
        sub_pass = client.post(
            f"/api/intern/sessions/{sess_id}/submit",
            headers=stu_headers,
            json={"code": fixed_py},
        )
        assert sub_pass.status_code == 200
        assert sub_pass.json()["latest_submission"]["sandbox_passed"] is True
