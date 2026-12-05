"""Diagnosis must depend on code and evidence, never on file permissions."""
import copy

from fastapi.testclient import TestClient

from app.data.labs import GOLDEN_LABS, primary_file_path, workspace_files
from app.engine.sandbox import run_isolated_harness
from app.main import app


def fixed_project(lab):
    files = workspace_files(lab)
    for f in files:
        if f["path"] == primary_file_path(lab):
            f["content"] = lab["reference_code"]
    return files


def test_full_projects_pass_and_broken_entry_points_fail():
    for lab in GOLDEN_LABS.values():
        files = fixed_project(lab)
        result = run_isolated_harness(lab["id"], "# ignored", files)
        assert result["passed"], result
        broken = copy.deepcopy(files)
        # The former read-only entry is actually executed, not discarded.
        entry = broken[0]
        if lab["id"] == "lab_concurrency_hotfix":
            entry["content"] = 'def post_claim_coupon(body):\n    return {"code": 200}\n'
        elif lab["id"] == "lab_sqli_redaction":
            entry["content"] = 'def get_orders_handler(params):\n    return {"code": 200, "count": 0}\n'
        else:
            entry["content"] = 'def post_refund_eligibility(payload):\n    return {"code": 200, "approved": True}\n'
        result = run_isolated_harness(lab["id"], lab["reference_code"], broken)
        assert not result["passed"], result
        assert "PROJECT-INTEGRATION" in result["detected_rule_codes"]


def test_repair_can_span_former_context_modules_and_primary_is_not_replaced_by_request_code():
    lab = GOLDEN_LABS["lab_concurrency_hotfix"]
    files = workspace_files(lab)
    # Put the implementation in a previously read-only module and delegate to it.
    for f in files:
        if f["path"] == "app/config.py":
            f["content"] += "\n" + lab["reference_code"]
        if f["path"] == "app/service.py":
            f["content"] = "from app.config import claim_coupon\n"
    assert run_isolated_harness(lab["id"], "invalid", files)["passed"]
    # A solved single-file payload cannot conceal an unfixed submitted project.
    bad = run_isolated_harness(lab["id"], lab["reference_code"], workspace_files(lab))
    assert not bad["passed"]
    assert "CWE-362" in bad["detected_rule_codes"]


def test_student_api_has_no_answer_or_permission_clues_and_keeps_context_edits():
    with TestClient(app) as client:
        token = client.post("/api/auth/login", json={"username": "student", "password": "123456"}).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        labs = client.get("/api/intern/labs", headers=headers).json()["labs"]
        for lab in labs:
            assert "reference_code" not in lab and "starter_code" not in lab
            assert all(f["editable"] for f in lab["project_files"])
        tasks = client.get("/api/enterprise/tasks", headers=headers).json()["tasks"]
        task = next(t for t in tasks if t["lab_id"] == "lab_concurrency_hotfix" and t["mode"] == "training")
        session = client.post("/api/intern/sessions", headers=headers, json={"task_id": task["id"]}).json()
        assert "reference_code" not in session and "starter_code" not in session
        assert session["memory_context"]["recalled_decisions"] == []
        assert session["current_code"] == session["project_files"][0]["content"]
        url = f"/api/intern/sessions/{session['session_id']}"
        files = fixed_project(GOLDEN_LABS["lab_concurrency_hotfix"])
        files[0]["content"] = 'def post_claim_coupon(body):\n    return {"code": 200}\n'
        files[0]["editable"] = False  # Client flags cannot cause an edit to be silently discarded.
        submitted = client.post(url + "/submit", headers=headers, json={"code": "# arbitrary active file", "project_files": files})
        assert submitted.status_code == 200, submitted.text
        saved = submitted.json()
        assert saved["project_files"][0]["content"] == files[0]["content"]
        assert not saved["latest_submission"]["sandbox_passed"]
        # Legacy submissions must still run the modified project entry.
        legacy = client.post(url + "/submit", headers=headers, json={"code": GOLDEN_LABS["lab_concurrency_hotfix"]["reference_code"]}).json()
        assert not legacy["latest_submission"]["sandbox_passed"]
        extra = files + [{"path": "harness.py", "content": "", "editable": True}]
        assert client.post(url + "/submit", headers=headers, json={"code": "pass", "project_files": extra}).status_code == 400


def test_sql_source_is_validated_as_sql_in_project_execution():
    lab = GOLDEN_LABS["lab_sqli_redaction"]
    files = fixed_project(lab)
    next(f for f in files if f["path"].endswith(".sql"))["content"] = "CREATE TABL broken;"
    result = run_isolated_harness(lab["id"], lab["reference_code"], files)
    assert not result["passed"]
    assert "PROJECT-INTEGRATION" in result["detected_rule_codes"]


def test_teacher_project_context_can_be_repaired_and_checked():
    with TestClient(app) as client:
        def login(name):
            token = client.post("/api/auth/login", json={"username": name, "password": "123456"}).json()["token"]
            return {"Authorization": "Bearer " + token}
        teacher, student = login("enterprise"), login("student")
        # Preserve legacy flags in the authored material; students must still be free to edit both.
        lab = client.post("/api/enterprise/labs", headers=teacher, json={
            "title": "跨模块金额计算排障", "project_state": "completed",
            "brief": "修复折扣计算，确保金额不会变成负数，并保留 calc 接口。",
            "starter_code": "from app.rules import floor_amount\ndef calc(amount):\n    return floor_amount(amount)\n",
            "project_files": [
                {"path": "app/rules.py", "editable": False, "content": "def floor_amount(amount):\n    return amount - 50\n"},
                {"path": "candidate.py", "editable": True, "content": "from app.rules import floor_amount\ndef calc(amount):\n    return floor_amount(amount)\n"},
            ],
            "required_symbols": ["calc"],
            "test_harness_code": "from candidate import calc\nassert calc(20) == 0\nassert calc(100) == 50\n",
        })
        assert lab.status_code == 200, lab.text
        task = client.post("/api/enterprise/tasks", headers=teacher, json={"lab_id": lab.json()["lab"]["id"], "mode": "training"}).json()
        assert client.post("/api/intern/tasks/join", headers=student, json={"invite_code": task["invite_code"]}).status_code == 200
        session = client.post("/api/intern/sessions", headers=student, json={"task_id": task["id"]}).json()
        assert all(f["editable"] for f in session["project_files"])
        files = session["project_files"]
        files[0]["content"] = "def floor_amount(amount):\n    return max(0, amount - 50)\n"
        saved = client.post(f"/api/intern/sessions/{session['session_id']}/submit", headers=student,
                            json={"code": files[0]["content"], "project_files": files})
        assert saved.status_code == 200, saved.text
        assert saved.json()["latest_submission"]["sandbox_passed"], saved.json()["latest_submission"]
        assert saved.json()["project_files"][0]["content"] == files[0]["content"]
