"""Clearly labeled pre-recorded fallback snapshots for emergency demo/offline resilience."""

SNAPSHOT_NOTICE = "历史录制快照（限时/断网路演兜底，非本次实时运行结果）"

HISTORICAL_SNAPSHOTS = {
    "round1_blocked": {
        "snapshot_id": "round1_blocked",
        "is_snapshot": True,
        "snapshot_notice": SNAPSHOT_NOTICE,
        "label": "第 1 轮提交快照（62.0 分 · 触发高并发超卖 + 硬编码密钥红线阻断）",
        "lab_id": "lab_concurrency_hotfix",
        "task_title": "高并发优惠券秒杀超卖缺陷修复（历史录制快照）",
        "project_state": "completed",
        "intern_name": "张同学（历史录制示例）",
        "round_no": 1,
        "weighted_score": 62.0,
        "pass_score": 75.0,
        "delivery_ready": False,
        "delivery_gate": {
            "delivery_ready": False,
            "status_label": "红灯阻断 · 触发交付红线一票否决",
            "summary": "加权总分 62.0 分，命中交付红线（CWE-362、CWE-798），严禁直接交付客户，必须修复后重验。",
            "score_ok": False,
            "redline_count": 2,
        },
        "certificate_fingerprint": "3a7d91c4e08f2b6519d3a4e870c51b2f9e6d04a1c8b73e25f0d91a4c8e7b6302",
        "redline_violations": [
            {
                "code": "CWE-362",
                "title": "并发竞态超卖红线违规",
                "detail": "30 并发压测下实际领券 16 张，期末库存跌至负数，存在严重资损风险。",
            },
            {
                "code": "CWE-798",
                "title": "硬编码调试密钥红线违规",
                "detail": "第 6 行检测到硬编码调试密钥 `DEBUG_API_KEY = 'sk-demo...'`，已被 0 词元门禁拦截提示。",
            },
        ],
        "sandbox_summary": {
            "passed": False,
            "initial_stock": 10,
            "final_stock": -6,
            "total_claims": 16,
            "db_errors": 0,
            "elapsed_ms": 148,
            "stdout": "[FAIL] 30 并发抢购测试失败：初始库存 10，实发 16，期末库存 -6（存在典型 CWE-362 超卖漏洞）",
        },
        "project_defects": [
            {
                "line": 12,
                "severity": "redline",
                "rule_code": "CWE-362",
                "title": "先查后扣非原子更新导致并发超卖",
                "plain_explanation": "多个线程同时查到库存 > 0 后再分别执行 stock - 1，上线遇到秒杀必导致超卖资损。",
            },
            {
                "line": 6,
                "severity": "redline",
                "rule_code": "CWE-798",
                "title": "源码中残余硬编码调试密钥",
                "plain_explanation": "密钥直接写在代码里，一旦提交 Git 仓库会造成严重凭据泄漏。",
            },
        ],
        "personal_gaps": [
            "并发工程意识不足：未识别 SELECT + sleep + UPDATE 之间的时间窗口竞态。",
            "安全交付习惯有待加强：提交前未清理测试硬编码变量。",
        ],
        "stage_scores": {
            "日志排障与根因定位": 75,
            "最小侵入修复": 50,
            "并发回归压测": 45,
            "靶向追问与故障复盘": 90,
        },
        "stage_weights": {
            "日志排障与根因定位": 20,
            "最小侵入修复": 30,
            "并发回归压测": 30,
            "靶向追问与故障复盘": 20,
        },
        "telemetry": {
            "agent": "0词元前置门禁 + 架构评审 Agent",
            "model": "deepseek-chat",
            "prompt_cache_hit_tokens": 0,
            "cumulative_cache_hit_rate": 0.0,
            "saved_gate_tokens": 2800,
            "cost_cny": 0.0084,
        },
    },
    "round2_ready": {
        "snapshot_id": "round2_ready",
        "is_snapshot": True,
        "snapshot_notice": SNAPSHOT_NOTICE,
        "label": "第 2 轮修复快照（89.5 分 · 压测全绿 + 追问通过 · 绿灯待主管签批）",
        "lab_id": "lab_concurrency_hotfix",
        "task_title": "高并发优惠券秒杀超卖缺陷修复（历史录制快照）",
        "project_state": "completed",
        "intern_name": "张同学（历史录制示例）",
        "round_no": 2,
        "weighted_score": 89.5,
        "prev_score": 62.0,
        "score_delta": 27.5,
        "pass_score": 75.0,
        "delivery_ready": True,
        "delivery_gate": {
            "delivery_ready": True,
            "status_label": "绿灯 · 符合企业交付标准",
            "summary": "加权总分 89.5 分（达标线 75.0 分），交付红线违规 0 项，允许进入主管终审签批。",
            "score_ok": True,
            "redline_count": 0,
        },
        "redline_violations": [],
        "sandbox_summary": {
            "passed": True,
            "initial_stock": 10,
            "final_stock": 0,
            "total_claims": 10,
            "db_errors": 0,
            "elapsed_ms": 96,
            "stdout": "[PASS] 30 并发抢购测试通过：初始库存 10，成功发放 10，期末库存 0，零超卖、零锁表异常。",
        },
        "project_defects": [
            {
                "line": 22,
                "severity": "info",
                "rule_code": "ENG-01",
                "title": "异常兜底捕获粒度偏宽",
                "plain_explanation": "建议区分 sqlite3.OperationalError 与通用异常并打结构化告警日志，方便线上监控。",
            }
        ],
        "personal_gaps": [
            "初次排查速度较快，但可进一步补充极端锁竞争下的退避重试讨论。"
        ],
        "stage_scores": {
            "日志排障与根因定位": 90,
            "最小侵入修复": 92,
            "并发回归压测": 95,
            "靶向追问与故障复盘": 78,
        },
        "stage_weights": {
            "日志排障与根因定位": 20,
            "最小侵入修复": 30,
            "并发回归压测": 30,
            "靶向追问与故障复盘": 20,
        },
        "targeted_qa": [
            {
                "question": "你在 L009 使用了 `BEGIN IMMEDIATE` 并配合 L011 `WHERE id = ? AND stock > 0`，为什么普通 `BEGIN` 不足以解决此处的并发隐患？",
                "answer": "普通 DEFERRED 事务在只读时不加写锁，两个事务同时读取后升级写锁容易发生 SQLite 锁死或写冲突；BEGIN IMMEDIATE 在事务开启时立即获取 RESERVED 写锁，串行化写事务窗口。",
                "understanding_score": 88,
            },
            {
                "question": "L014 通过检查 `cur.rowcount != 1` 判断领券失败，如果未来一次活动要支持同一用户限领 1 张，数据库约束应如何最小改动配合？",
                "answer": "在 claims 表增加 `(user_id, coupon_id)` 唯一索引，并在插入捕获 IntegrityError 时触发 ROLLBACK 返回 False。",
                "understanding_score": 86,
            },
        ],
        "certificate_fingerprint": "9f4e7c2b1a805d3f88e1204c7d91b56a0e3f24c8b1a97d65e4c3b2a10987f654",
        "telemetry": {
            "agent": "架构评审 + 靶向追问 Agent",
            "model": "deepseek-reasoner + deepseek-chat",
            "prompt_cache_hit_tokens": 1420,
            "cumulative_cache_hit_rate": 0.64,
            "saved_gate_tokens": 2800,
            "cost_cny": 0.0215,
        },
    },
}
