"""Regression tests for custom lab archiving and pre-publish contract mismatch guard."""

from test_quality_workflow import roles
from app.data.knowledge_baselines import V1_CODE
from test_knowledge_publication_comparison import V2_CODE, V2_HARNESS


CALC_STARTER = (
    "def calc(value):\n"
    "    if type(value) is not int or value < 0:\n"
    "        raise ValueError('invalid')\n"
    "    return value\n"
)

CALC_HARNESS = (
    "from candidate import calc\n"
    "assert calc(100) == 100\n"
    "assert calc(0) == 0\n"
)


def test_archive_custom_lab_hides_from_lists_blocks_new_tasks_and_keeps_history(roles):
    client, student, teacher_b, teacher_a, _ = roles
    lab = client.post(
        "/api/enterprise/labs",
        headers=teacher_a,
        json={
            "title": "上线核验 calc 测试假题",
            "project_state": "unstarted",
            "brief": "排查 500 时创建的模拟课题，仅支持 calc(value) 返回非负整数。",
            "contract_notes": "calc(value) 返回非负整数。",
            "starter_code": CALC_STARTER,
            "test_harness_code": CALC_HARNESS,
        },
    ).json()["lab"]

    # Historical task & session created before archiving
    hist_task = client.post(
        "/api/enterprise/tasks",
        headers=teacher_a,
        json={"lab_id": lab["id"], "title": "核验任务"},
    ).json()
    assert client.post("/api/intern/tasks/join", headers=student, json={"invite_code": hist_task["invite_code"]}).status_code == 200
    hist_sess = client.post("/api/intern/sessions", headers=student, json={"task_id": hist_task["id"]}).json()

    # Another enterprise user cannot archive teacher_a's custom lab
    assert client.post(f"/api/enterprise/labs/{lab['id']}/archive", headers=teacher_b, json={"archived": True}).status_code == 403
    assert client.post("/api/enterprise/labs/missing_id/archive", headers=teacher_a, json={"archived": True}).status_code == 404

    # Owner archives it
    arch_res = client.post(f"/api/enterprise/labs/{lab['id']}/archive", headers=teacher_a, json={"archived": True})
    assert arch_res.status_code == 200
    assert arch_res.json() == {"id": lab["id"], "archived": True}

    # Hidden from /api/intern/labs for both teacher and student
    assert not any(item["id"] == lab["id"] for item in client.get("/api/intern/labs", headers=teacher_a).json()["labs"])
    assert not any(item["id"] == lab["id"] for item in client.get("/api/intern/labs", headers=student).json()["labs"])

    # Cannot create a new task using archived custom lab
    blocked = client.post("/api/enterprise/tasks", headers=teacher_a, json={"lab_id": lab["id"], "title": "误用归档课题"})
    assert blocked.status_code == 400
    assert "归档" in blocked.json()["detail"]

    # Historical task & session remain accessible without error
    tasks = client.get("/api/enterprise/tasks", headers=teacher_a).json()["tasks"]
    assert any(t["id"] == hist_task["id"] for t in tasks)
    assert client.get(f"/api/intern/sessions/{hist_sess['session_id']}", headers=student).status_code == 200


def test_prepublish_contract_guard_blocks_mismatch_and_allows_real_groupbuy_v2(roles):
    client, student, _, teacher, _ = roles
    calc_lab = client.post(
        "/api/enterprise/labs",
        headers=teacher,
        json={
            "title": "calc(value) 核验课题",
            "project_state": "unstarted",
            "brief": "仅输入单个整数参数 value，返回原整数。",
            "contract_notes": "calc(value) 只接收单参数整数。",
            "starter_code": CALC_STARTER,
            "test_harness_code": CALC_HARNESS,
        },
    ).json()["lab"]

    # Mismatch: title/custom_brief describe build_quote while lab binds calc(value)
    mismatch = client.post(
        "/api/enterprise/tasks",
        headers=teacher,
        json={
            "lab_id": calc_lab["id"],
            "title": "社区团购 V2",
            "custom_brief": "请实现接口 build_quote(subtotal_cents, coupon_cents)，返回含配送费五字段字典。",
        },
    )
    assert mismatch.status_code == 400
    detail = mismatch.json()["detail"]
    assert "build_quote" in detail and "calc" in detail

    # Now create the real Groupbuy V2 custom lab with V1 starter + V2 harness
    v2_lab = client.post(
        "/api/enterprise/labs",
        headers=teacher,
        json={
            "title": "社区团购 V2 订单结算服务",
            "project_state": "unstarted",
            "brief": "实现 build_quote(subtotal_cents, coupon_cents) -> dict，优惠封顶商品金额，满9900分免运否则收600分，返回五字段。",
            "contract_notes": "build_quote(subtotal_cents: int, coupon_cents: int) -> dict；coupon不可抵扣配送费。",
            "starter_code": V1_CODE,
            "project_files": [{"path": "candidate.py", "editable": True, "content": V1_CODE}],
            "test_harness_code": V2_HARNESS,
        },
    ).json()["lab"]

    # Check /api/intern/labs contract summary without leaking reference/starter code
    listed_labs = client.get("/api/intern/labs", headers=teacher).json()["labs"]
    listed_v2 = next(item for item in listed_labs if item["id"] == v2_lab["id"])
    assert listed_v2["entry_file"] == "candidate.py"
    assert "build_quote" in listed_v2["required_symbols"]
    assert any("build_quote(" in sig for sig in listed_v2["interface_signatures"])
    assert "starter_code" not in listed_v2 and "reference_code" not in listed_v2

    # Publishing "社区团购 V2" against the matching lab succeeds
    created = client.post(
        "/api/enterprise/tasks",
        headers=teacher,
        json={
            "lab_id": v2_lab["id"],
            "title": "社区团购 V2",
            "custom_brief": "实现 build_quote(subtotal_cents, coupon_cents) 五字段结算接口。",
        },
    )
    assert created.status_code == 200
    task = created.json()

    assert client.post("/api/intern/tasks/join", headers=student, json={"invite_code": task["invite_code"]}).status_code == 200
    sess = client.post("/api/intern/sessions", headers=student, json={"task_id": task["id"]}).json()
    sub = client.post(f"/api/intern/sessions/{sess['session_id']}/submit", headers=student, json={"code": V2_CODE})
    assert sub.status_code == 200
    assert sub.json()["latest_submission"]["sandbox_passed"] is True


def test_builtin_labs_accept_normal_business_briefs_without_false_positive(roles):
    client, _, _, teacher, _ = roles
    res = client.post(
        "/api/enterprise/tasks",
        headers=teacher,
        json={
            "lab_id": "lab_concurrency_hotfix",
            "title": "双十二大促核心券包防超卖排查",
            "custom_brief": "要求在 30 并发下零超卖、禁止日志打印明文手机号，保持 `claim_coupon` 与现有 `order_id`、`user_id`、`coupon_id` 参数约定。",
        },
    )
    assert res.status_code == 200
