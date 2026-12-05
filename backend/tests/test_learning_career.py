from conftest import complete_materials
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


def test_optional_warmup_and_training_preferences_do_not_gate_practice(workspace):
    client, user, headers, other, boss = workspace
    initial = client.get("/api/learning/dashboard", headers=headers).json()
    assert all(c["score"] is None and c["state"] == "待验证" for c in initial["competencies"])
    assert initial["plan"] and not initial["profile"]["diagnostic"]
    assert all(key not in initial for key in ("matches", "roadmap", "jobs", "candidates"))
    assert "target_role" not in initial["profile"] and "share_with_enterprise" not in initial["profile"]
    assert client.get("/api/learning/dashboard").status_code == 401
    public = client.get("/api/learning/catalog", headers=headers).json()
    assert "roles" not in public
    assert all("answer" not in q and "feedback" not in q for q in public["diagnostic"])
    assert client.post("/api/learning/diagnostic", headers=headers, json={"answers": {}}).status_code == 422
    assert client.post("/api/learning/diagnostic", headers=headers, json={"answers": {"d1": "unknown"}}).status_code == 422
    # A single optional question can be saved, and does not generate a capability score.
    choices = {"d1": DIAGNOSTIC[0]["answer"]}
    saved_warmup = client.post("/api/learning/diagnostic", headers=headers, json={"answers": choices})
    assert saved_warmup.status_code == 200 and len(saved_warmup.json()["items"]) == 1
    assert "score" not in saved_warmup.json()["items"][0]
    assert client.put("/api/learning/profile", headers=headers, json={"focus_skills": ["security"], "weekly_hours": 1}).status_code == 200
    report = client.get("/api/learning/dashboard", headers=headers).json()
    assert all(c["score"] is None for c in report["competencies"])
    assert report["plan"][0]["task_id"] == "task_default_sqli"
    assert sum(item["suggested_minutes"] for item in report["plan"]) <= 60
    saved = client.post("/api/learning/plan", headers=headers).json()
    with db_session() as conn:
        row = conn.execute("SELECT * FROM learning_plan_runs WHERE id=?", (saved["id"],)).fetchone()
        assert row["user_id"] == user["id"]
        assert json.loads(row["snapshot_json"])["profile"]["focus_skills"] == ["security"]
    assert client.get("/api/learning/dashboard", headers=other).json()["profile"]["diagnostic"] == {}
    assert client.put("/api/learning/profile", headers=headers, json={"focus_skills": ["unknown"], "weekly_hours": 1}).status_code == 422


def test_retired_recruitment_endpoints_and_training_tags(workspace):
    client, user, headers, other, boss = workspace
    for identity in (headers, boss):
        assert client.get("/api/learning/enterprise", headers=identity).status_code == 404
        assert client.get("/api/learning/jobs", headers=identity).status_code == 404
        assert client.post("/api/learning/jobs", headers=identity, json={"title": "retired"}).status_code in (404, 405)
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/learning/jobs" not in paths and "/api/learning/enterprise" not in paths
    task = client.post("/api/enterprise/tasks", headers=boss, json={"lab_id": "lab_sqli_redaction", "competency_tags": ["security", "testing"]})
    assert task.status_code == 200, task.text
    with db_session() as conn:
        tags = conn.execute("SELECT competency_tags_json FROM tasks WHERE id=?", (task.json()["id"],)).fetchone()[0]
        assert json.loads(tags) == ["security", "testing"]
        assert not conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='career_jobs'").fetchone()
    assert client.post("/api/enterprise/tasks", headers=boss, json={"lab_id": "lab_sqli_redaction", "competency_tags": ["fake"]}).status_code == 422


def test_existing_profiles_migrate_without_exposing_or_erasing_retired_data():
    import sqlite3
    from app.database import _create_schema_and_seed
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE learning_profiles (user_id TEXT PRIMARY KEY,target_role TEXT DEFAULT 'backend',weekly_hours INTEGER DEFAULT 3,
          share_with_enterprise INTEGER DEFAULT 0,diagnostic_json TEXT DEFAULT '{}',updated_at TEXT NOT NULL);
        INSERT INTO learning_profiles VALUES ('legacy','security',2,1,'{}','2026-12-01');
        CREATE TABLE career_jobs (id TEXT PRIMARY KEY,title TEXT);
        INSERT INTO career_jobs VALUES ('old','historical record');
    """)
    _create_schema_and_seed(conn)
    assert json.loads(conn.execute("SELECT focus_skills_json FROM learning_profiles WHERE user_id='legacy'").fetchone()[0]) == []
    assert conn.execute("SELECT weekly_hours FROM learning_profiles WHERE user_id='legacy'").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM career_jobs").fetchone()[0] == 1
    conn.close()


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
    complete_materials(client, sid, headers)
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
    assert "matches" not in report
    fresh = client.post(url + "/submit", headers=headers, json={"code": GOLDEN_LABS["lab_concurrency_hotfix"]["reference_code"] + "\n# changed version\n"})
    assert fresh.status_code == 200 and not fresh.json()["qa_evaluation"]
    assert fresh.json()["supervisor_decision"] == "pending"
    assert client.get(url + "/evidence-package", headers=headers).json()["status"] == "draft"
    report = client.get("/api/learning/dashboard", headers=headers).json()
    assert next(c for c in report["competencies"] if c["id"] == "explanation")["score"] is None
