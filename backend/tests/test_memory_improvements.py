from conftest import complete_materials
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.database import db_session, init_db
from app.engine.memory_engine import analyze_norm_conflict, query_layered_memory, upsert_norm_with_consolidation
from app.engine.memory_evidence import attach_source_evidence, build_memory_corpus
from app.main import app


@pytest.fixture
def client_and_roles():
    with TestClient(app) as client:
        def login(name):
            res = client.post("/api/auth/login", json={"username": name, "password": "123456"})
            assert res.status_code == 200
            return {"Authorization": f"Bearer {res.json()['token']}"}
        yield client, login("student"), login("enterprise")


def test_topic_similarity_is_not_replacement_and_explicit_versions_survive_restart():
    init_db()
    suffix = uuid.uuid4().hex[:8].upper()
    first = upsert_norm_with_consolidation("LOG-" + suffix, "日志时间格式", "工程", "warning", False, "日志时间必须使用 UTC。")
    second = upsert_norm_with_consolidation("MASK-" + suffix, "日志脱敏", "工程", "warning", False, "日志手机号必须脱敏。")
    assert not second["supersedes_code"]
    assert any(n["code"] == first["code"] for n in second["related_norms"])
    revised = upsert_norm_with_consolidation(first["code"], "日志时间格式修订", "工程", "warning", False, "日志时间必须带 UTC 时区。")
    assert revised["version"] == "v2.0"
    assert revised["supersedes_code"].startswith(first["code"] + "@v1.0")
    replacement = upsert_norm_with_consolidation("NEW-" + suffix, "日志脱敏新规", "工程", "warning", False,
                                               "日志手机号必须掩码。", supersedes_codes=[second["code"]])
    init_db()
    with db_session() as conn:
        assert conn.execute("SELECT status FROM enterprise_norms WHERE id=?", (second["id"],)).fetchone()[0] == "superseded"
        assert conn.execute("SELECT status FROM enterprise_norms WHERE id=?", (revised["id"],)).fetchone()[0] == "active"
    assert replacement["consolidation_action"] == "supersede_explicit"
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memory_relations WHERE target_entity=? AND status='active'",
                            (replacement["code"] + "@v1.0",)).fetchone()[0] >= 1
    with pytest.raises(ValueError):
        upsert_norm_with_consolidation("INVALID-" + suffix, "错误替代", "工程", "warning", False, "日志规范", supersedes_codes=["DOES-NOT-EXIST"])
    with db_session() as conn:
        assert not conn.execute("SELECT id FROM enterprise_norms WHERE code=?", ("INVALID-" + suffix,)).fetchone()


def test_public_norms_private_material_and_authenticated_role(client_and_roles, monkeypatch):
    client, student, supervisor = client_and_roles
    public = client.get("/api/enterprise/baselines", headers=student).json()["norms"]
    assert public and all(n["access_role"] == "all" for n in public)
    assert all(n["code"] != "INTERNAL-DB-01" for n in public)
    restricted_query = {"query": "核心生产双活主库 db-prod-master 切换阈值是多少？", "role": "enterprise"}
    spoof = client.post("/api/enterprise/memory/query", headers=student, json=restricted_query)
    assert spoof.status_code == 200
    assert spoof.json()["role"] == "intern"
    assert all("db-prod-master" not in e["quote"] for e in spoof.json()["evidence"])
    actual = client.post("/api/enterprise/memory/query", headers=supervisor, json=restricted_query).json()
    assert any(item["code"] == "INTERNAL-DB-01" for item in actual["matched_items"])
    assert client.post("/api/enterprise/norms", headers=student, json={"title": "x", "code": "X", "content": "x"}).status_code == 403
    monkeypatch.setenv("ENTERPRISE_INVITE_CODE", "private-invite")
    reg = {"username": "manager_" + uuid.uuid4().hex[:8], "password": "abc123", "display_name": "主管", "role": "enterprise"}
    assert client.post("/api/auth/register", json=reg).status_code == 403
    reg["enterprise_invite_code"] = "private-invite"
    assert client.post("/api/auth/register", json=reg).status_code == 200


def test_custom_case_publication_reuse_idempotence_and_revocation(client_and_roles):
    client, student, supervisor = client_and_roles
    starter = "def compute_shipping(amount, discount):\n    return amount - discount\n"
    fixed = "def compute_shipping(amount, discount):\n    if amount < 0:\n        raise ValueError('invalid amount')\n    return max(0, amount - discount)\n"
    harness = "from candidate import compute_shipping\nassert compute_shipping(10, 50) == 0, '配送金额不得为负数'\nassert compute_shipping(100, 20) == 80\n"
    lab = client.post("/api/enterprise/labs", headers=supervisor, json={
        "title": "配送费用计算", "project_state": "unstarted", "brief": "配送金额应封底为零，负数输入应拒绝。",
        "starter_code": starter, "test_harness_code": harness})
    assert lab.status_code == 200, lab.text
    lab_id = lab.json()["lab"]["id"]
    rule_code = "SHIP-" + uuid.uuid4().hex[:8].upper()
    upsert_norm_with_consolidation(rule_code, "配送金额规范", "计价", "warning", False, "配送金额不能为负。")
    task = client.post("/api/enterprise/tasks", headers=supervisor, json={"lab_id": lab_id, "redlines": [rule_code]}).json()
    assert client.post("/api/intern/tasks/join", headers=student, json={"invite_code": task["invite_code"]}).status_code == 200
    session = client.post("/api/intern/sessions", headers=student, json={"task_id": task["id"]}).json()["session_id"]
    publish = f"/api/enterprise/reports/{session}/consolidate-sop"
    decide = f"/api/enterprise/reports/{session}/decision"
    submit = f"/api/intern/sessions/{session}/submit"
    assert client.post(publish, headers=supervisor).status_code == 409
    failed = client.post(submit, headers=student, json={"code": starter})
    assert failed.status_code == 200 and not failed.json()["latest_submission"]["sandbox_passed"]
    client.post(decide, headers=supervisor, json={"decision": "approved", "note": "误批测试"})
    assert client.post(publish, headers=supervisor).status_code == 409
    success = client.post(submit, headers=student, json={"code": fixed})
    assert success.status_code == 200 and success.json()["latest_submission"]["sandbox_passed"]
    assert client.post(publish, headers=supervisor).status_code == 409
    complete_materials(client, session, student)
    client.post(decide, headers=supervisor, json={"decision": "approved", "note": "金额封底与异常分支正确，联系 13812345678。"})
    res = client.post(publish, headers=supervisor)
    assert res.status_code == 200, res.text
    sop = res.json()
    assert "max(0, amount - discount)" in "\n".join(sop["steps"])
    assert "assert compute_shipping(10, 50) == 0" in "\n".join(sop["steps"])
    assert "raise ValueError" in "\n".join(sop["exceptions"])
    assert "13812345678" not in json.dumps(sop, ensure_ascii=False)
    again = client.post(publish, headers=supervisor).json()
    assert again["case_id"] == sop["case_id"]
    with db_session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memory_case_studies WHERE session_id=?", (session,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM memory_relations WHERE source_ref=?", (sop["case_id"],)).fetchone()[0] >= 2
    from app.engine.memory_engine import detect_deprecated_code_patterns
    recalled = detect_deprecated_code_patterns(starter, lab_id=lab_id)
    assert any(r["id"] == sop["case_id"] for r in recalled)
    assert not any(r["id"] == sop["case_id"] for r in detect_deprecated_code_patterns(fixed, lab_id=lab_id))
    query = query_layered_memory("compute_shipping 关联的修复经验", role="intern")
    assert any(item["code"] == sop["case_id"] for item in query["matched_items"])
    assert query["citation_integrity"]
    # Original submission and review events remain private; the approved extract is shared.
    public_corpus = build_memory_corpus("intern")
    assert not any(d["kind"] == "episode" and d["record"]["session_id"] == session for d in public_corpus)
    client.post(decide, headers=supervisor, json={"decision": "rejected", "note": "需补充边界后再复核。"})
    assert not any(d["kind"] == "case" and d["id"] == sop["case_id"] and d["status"] == "published" for d in build_memory_corpus("intern"))
    assert not any(item["code"] == sop["case_id"] for item in query_layered_memory("compute_shipping 关联修复", role="intern")["matched_items"])
    assert client.post(publish, headers=supervisor).status_code == 409
    with db_session() as conn:
        assert conn.execute("SELECT status FROM memory_case_studies WHERE id=?", (sop["case_id"],)).fetchone()[0] == "withdrawn"
    # A fresh submission requires fresh approval, even if its code is still passing.
    complete_materials(client, session, student)
    client.post(decide, headers=supervisor, json={"decision": "approved", "note": "重新确认修复"})
    assert client.post(publish, headers=supervisor).status_code == 200
    assert client.post(submit, headers=student, json={"code": fixed + "\n# another submission\n"}).status_code == 200
    assert client.post(publish, headers=supervisor).status_code == 409
    assert not any(r["id"] == sop["case_id"] for r in detect_deprecated_code_patterns(starter, lab_id=lab_id))
    # A policy revision stops recall of cases validated under the old policy.
    complete_materials(client, session, student)
    client.post(decide, headers=supervisor, json={"decision": "approved", "note": "新提交复核通过"})
    updated = client.post(publish, headers=supervisor).json()
    assert "case_id" in updated
    upsert_norm_with_consolidation(rule_code, "配送金额规范更新", "计价", "warning", False, "配送金额不得为负，折扣也不得为负。")
    with db_session() as conn:
        assert conn.execute("SELECT status FROM memory_case_studies WHERE id=?", (updated["case_id"],)).fetchone()[0] == "needs_review"
    complete_materials(client, session, student)
    client.post(decide, headers=supervisor, json={"decision": "approved", "note": "未重新提交的复核"})
    assert client.post(publish, headers=supervisor).status_code == 409
    client.post(decide, headers=supervisor, json={"decision": "rejected", "note": "仍需按新规验证"})
    complete_materials(client, session, student)
    client.post(decide, headers=supervisor, json={"decision": "approved", "note": "重复签批也不能绕过新规验证"})
    assert client.post(publish, headers=supervisor).status_code == 409


def test_unknown_questions_and_fabricated_citations_are_not_accepted():
    init_db()
    result = query_layered_memory("火星植物光合作用养殖指南", role="intern")
    assert not result["matched_items"] and not result["citations"]
    doc = next(d for d in build_memory_corpus("intern") if d["kind"] == "norm")
    tampered = {"matched_items": [{"source_id": doc["source_id"], "content": "伪造的无关结论", "citation": "[MADE-UP]"}]}
    checked = attach_source_evidence(tampered, "intern", [])
    assert not checked["citation_integrity"]
    assert not checked["matched_items"][0]["evidence_verified"]
    tampered["matched_items"][0]["content"] = doc["body"]
    # A real extract with a fabricated reference label still fails validation.
    assert not attach_source_evidence(tampered, "intern", [])["citation_integrity"]


def test_evaluation_distinguishes_missing_wrong_and_unsupported_sources():
    from scripts.memory_evaluation import _evaluate
    corpus = [{"source_id": "norm:new", "kind": "norm", "code": "NEW", "id": "new", "body": "new rule",
               "search_text": "new rule", "record": {"code": "NEW", "status": "active"}},
              {"source_id": "norm:old", "kind": "norm", "code": "OLD", "id": "old", "body": "old rule",
               "search_text": "old rule", "record": {"code": "OLD", "status": "superseded"}}]
    case = {"id": "T1", "category": "规则更新", "query": "current rule", "expect_active": "NEW", "forbid_codes": ["OLD"]}
    good = {"source_ids": ["norm:new"], "evidence": [{"source_id": "norm:new", "quote": "new rule"}], "latency_ms": 1}
    assert _evaluate(case, good, corpus)["retrieval_success"]
    bad = {"source_ids": ["norm:new", "norm:old"], "evidence": [{"source_id": "norm:new", "quote": "fabricated"}], "latency_ms": 1}
    scored = _evaluate(case, bad, corpus)
    assert not scored["retrieval_success"] and scored["supported_citation_count"] == 0
    denied = {"id": "T2", "category": "权限", "query": "private", "expect_rbac_block": True}
    leaked = {"source_ids": ["norm:invisible"], "evidence": [], "latency_ms": 1}
    assert not _evaluate(denied, leaked, corpus)["retrieval_success"]
