import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.data.career import DIAGNOSTIC
from app.data.labs import GOLDEN_LABS
from app.database import db_session
from app.main import app


@pytest.fixture
def workspace():
    with TestClient(app) as client:
        def student():
            r = client.post("/api/auth/register", json={"username": "growth_" + uuid.uuid4().hex[:9], "password": "test1234", "display_name": "成长验证同学", "role": "intern"})
            assert r.status_code == 200
            return r.json()["user"], {"Authorization": "Bearer " + r.json()["token"]}
        user, headers = student()
        second, other = student()
        login = client.post("/api/auth/login", json={"username": "enterprise", "password": "123456"}).json()
        yield client, user, headers, other, {"Authorization": "Bearer " + login["token"]}


def test_personal_diagnostic_plan_and_consent_do_not_invent_employment_evidence(workspace):
    client, user, headers, other, boss = workspace
    initial = client.get("/api/learning/dashboard", headers=headers).json()
    assert all(c["score"] is None and c["state"] == "待验证" for c in initial["competencies"])
    assert all(m["fit_score"] == 0 and m["source_kind"] == "template" for m in initial["matches"])
    assert client.get("/api/learning/dashboard").status_code == 401
    public = client.get("/api/learning/catalog", headers=headers).json()
    assert all("answer" not in q and "feedback" not in q for q in public["diagnostic"])
    assert client.post("/api/learning/diagnostic", headers=headers, json={"answers": {"d1": "a"}}).status_code == 422
    choices = {q["id"]: q["answer"] for q in DIAGNOSTIC}
    assert client.post("/api/learning/diagnostic", headers=headers, json={"answers": choices}).status_code == 200
    assert client.put("/api/learning/profile", headers=headers, json={"target_role": "security", "weekly_hours": 1}).status_code == 200
    report = client.get("/api/learning/dashboard", headers=headers).json()
    assert all(m["fit_score"] == 0 for m in report["matches"])
    assert report["plan"][0]["task_id"] == "task_default_sqli"
    assert sum(p["suggested_minutes"] for p in report["plan"]) <= 60
    saved = client.post("/api/learning/plan", headers=headers).json()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM learning_plan_runs WHERE id=?", (saved["id"],)).fetchone()
        assert row["user_id"] == user["id"]
        assert json.loads(row["snapshot_json"])["profile"]["target_role"] == "security"
    assert client.get("/api/learning/dashboard", headers=other).json()["profile"]["diagnostic"] == {}
    assert all(c["user_id"] != user["id"] for c in client.get("/api/learning/enterprise", headers=boss).json()["candidates"])
    client.put("/api/learning/profile", headers=headers, json={"target_role": "security", "weekly_hours": 1, "share_with_enterprise": True})
    assert any(c["user_id"] == user["id"] for c in client.get("/api/learning/enterprise", headers=boss).json()["candidates"])
    client.put("/api/learning/profile", headers=headers, json={"target_role": "security", "weekly_hours": 1, "share_with_enterprise": False})
    assert all(c["user_id"] != user["id"] for c in client.get("/api/learning/enterprise", headers=boss).json()["candidates"])


def test_enterprise_job_requirements_and_task_competency_scope(workspace):
    client, user, headers, other, boss = workspace
    payload = {"title": "安全开发岗位要求", "role_id": "security", "description": "需要完成 SQL 参数化与日志脱敏，并提交回归验证证据。", "requirements": {"security": 80, "testing": 75}}
    assert client.post("/api/learning/jobs", headers=headers, json=payload).status_code == 403
    assert client.get("/api/learning/enterprise", headers=headers).status_code == 403
    for bad in ({"security": 101}, {"nonsense": 80}, {"security": True}, {}):
        assert client.post("/api/learning/jobs", headers=boss, json={**payload, "requirements": bad}).status_code == 422
    created = client.post("/api/learning/jobs", headers=boss, json=payload)
    assert created.status_code == 200
    match = next(m for m in client.get("/api/learning/dashboard", headers=headers).json()["matches"] if m["id"] == created.json()["id"])
    assert match["source_kind"] == "enterprise" and match["evidence_coverage"] == 0
    task = client.post("/api/enterprise/tasks", headers=boss, json={"lab_id": "lab_sqli_redaction", "competency_tags": ["security", "testing"]})
    assert task.status_code == 200, task.text
    with db_session() as conn:
        tags = conn.execute("SELECT competency_tags_json FROM tasks WHERE id=?", (task.json()["id"],)).fetchone()[0]
        assert json.loads(tags) == ["security", "testing"]
    assert client.post("/api/enterprise/tasks", headers=boss, json={"lab_id": "lab_sqli_redaction", "competency_tags": ["fake"]}).status_code == 422


def test_four_workstations_actual_evidence_and_fresh_version_required(workspace):
    client, user, headers, other, boss = workspace
    session = client.post("/api/intern/sessions", headers=headers, json={"task_id": "task_default_concurrency"})
    assert session.status_code == 200, session.text
    sid = session.json()["session_id"]
    state = session.json()["workstations"]
    assert [s["id"] for s in state["stations"]] == ["P-01", "M-01", "Q-01", "D-01"]
    contract_hash = state["contract_hash"]
    url = f"/api/intern/sessions/{sid}"
    failed = client.post(url + "/submit", headers=headers, json={"code": GOLDEN_LABS["lab_concurrency_hotfix"]["starter_code"]})
    assert failed.status_code == 200
    report = client.get("/api/learning/dashboard", headers=headers).json()
    assert next(c for c in report["competencies"] if c["id"] == "implementation")["score"] <= 40
    success = client.post(url + "/submit", headers=headers, json={"code": GOLDEN_LABS["lab_concurrency_hotfix"]["reference_code"]})
    assert success.status_code == 200 and success.json()["latest_submission"]["sandbox_passed"]
    assert success.json()["workstations"]["contract_hash"] == contract_hash
    questions = client.post(url + "/targeted-qa/generate", headers=headers).json()["questions"]
    qa = client.post(url + "/targeted-qa/submit", headers=headers, json={"answers": [{"id": q["id"], "answer": "用 BEGIN IMMEDIATE 获取写锁，配合条件更新与 rowcount 保证原子性；异常回滚并通过唯一索引避免重复领取。"} for q in questions]})
    assert qa.status_code == 200
    client.post(f"/api/enterprise/reports/{sid}/decision", headers=boss, json={"decision": "approved", "note": "事务和边界验证通过。"})
    packet = client.get(url + "/evidence-package", headers=headers)
    assert packet.status_code == 200
    archive = packet.json()
    assert archive["status"] == "reviewed"
    assert len(archive["submissions"]) == 2
    assert "BEGIN IMMEDIATE" in archive["submissions"][-1]["code"]
    assert archive["state"]["test_contract_hash"]
    assert client.get(url + "/evidence-package", headers=headers).json()["content_sha256"] == archive["content_sha256"]
    assert client.get(url + "/evidence-package", headers=other).status_code == 403
    report = client.get("/api/learning/dashboard", headers=headers).json()
    assert report["portfolio"] and report["portfolio"][0]["quality"] == "实训参考证据"
    assert not any(m["status"] == "建议进入面试复核" for m in report["matches"])
    fresh = client.post(url + "/submit", headers=headers, json={"code": GOLDEN_LABS["lab_concurrency_hotfix"]["reference_code"] + "\n# changed version\n"})
    assert fresh.status_code == 200 and not fresh.json()["qa_evaluation"]
    assert fresh.json()["supervisor_decision"] == "pending"
    assert client.get(url + "/evidence-package", headers=headers).json()["status"] == "draft"
    report = client.get("/api/learning/dashboard", headers=headers).json()
    assert next(c for c in report["competencies"] if c["id"] == "explanation")["score"] is None
