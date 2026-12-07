"""SQLite persistence layer and initial seeding for norms and default tasks."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from app.config import DB_PATH
from app.data.baselines import DEFAULT_NORMS, INDUSTRY_BASELINES
from app.data.labs import GOLDEN_LABS

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    org_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_tokens (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS enterprise_norms (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    severity TEXT NOT NULL,
    content TEXT NOT NULL,
    is_redline INTEGER NOT NULL DEFAULT 0,
    is_custom INTEGER NOT NULL DEFAULT 0,
    version TEXT NOT NULL DEFAULT 'v1.0',
    status TEXT NOT NULL DEFAULT 'active',
    effective_date TEXT NOT NULL DEFAULT '2026-01-01',
    supersedes_code TEXT NOT NULL DEFAULT '',
    access_role TEXT NOT NULL DEFAULT 'all',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_relations (
    id TEXT PRIMARY KEY,
    source_entity TEXT NOT NULL,
    source_type TEXT NOT NULL,
    relation TEXT NOT NULL,
    target_entity TEXT NOT NULL,
    target_type TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    access_role TEXT NOT NULL DEFAULT 'all',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS procedural_sops (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    domain TEXT NOT NULL,
    steps_json TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    access_role TEXT NOT NULL DEFAULT 'all',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_episodes (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    topic TEXT NOT NULL,
    actor TEXT NOT NULL,
    session_id TEXT NOT NULL DEFAULT '',
    lab_id TEXT NOT NULL DEFAULT '',
    rule_code TEXT NOT NULL DEFAULT '',
    incident_ref TEXT NOT NULL DEFAULT '',
    why_abandoned TEXT NOT NULL DEFAULT '',
    bad_code_snippet TEXT NOT NULL DEFAULT '',
    good_code_snippet TEXT NOT NULL DEFAULT '',
    consolidated_to TEXT NOT NULL DEFAULT '',
    access_role TEXT NOT NULL DEFAULT 'all',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision_evolutions (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    code_symbol TEXT NOT NULL,
    deprecated_pattern_desc TEXT NOT NULL,
    deprecated_code TEXT NOT NULL,
    replacement_code TEXT NOT NULL,
    why_abandoned TEXT NOT NULL,
    incident_ref TEXT NOT NULL,
    norm_citation TEXT NOT NULL,
    superseded_norm TEXT NOT NULL DEFAULT '',
    linked_sop_id TEXT NOT NULL DEFAULT '',
    source_episode_count INTEGER NOT NULL DEFAULT 1,
    helped_intern_count INTEGER NOT NULL DEFAULT 0,
    access_role TEXT NOT NULL DEFAULT 'all',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS intern_memory_states (
    user_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    topic_label TEXT NOT NULL,
    error_streak INTEGER NOT NULL DEFAULT 0,
    pass_count INTEGER NOT NULL DEFAULT 0,
    weakness_weight REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'normal',
    last_reason TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, topic)
);

CREATE TABLE IF NOT EXISTS memory_case_studies (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    submission_id TEXT NOT NULL UNIQUE,
    topic TEXT NOT NULL,
    title TEXT NOT NULL,
    code_symbol TEXT NOT NULL,
    why_abandoned TEXT NOT NULL,
    deprecated_code TEXT NOT NULL,
    replacement_code TEXT NOT NULL,
    preconditions_json TEXT NOT NULL,
    validation_json TEXT NOT NULL,
    exceptions_json TEXT NOT NULL,
    norm_refs_json TEXT NOT NULL,
    sop_id TEXT NOT NULL,
    access_role TEXT NOT NULL DEFAULT 'all',
    status TEXT NOT NULL DEFAULT 'published',
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_case_evidence (
    submission_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    original_case_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    validation_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_case_evidence_case ON memory_case_evidence(case_id,status);
CREATE INDEX IF NOT EXISTS idx_case_evidence_session ON memory_case_evidence(session_id,status);
CREATE TABLE IF NOT EXISTS memory_case_comparisons (
    case_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    decision_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_case_aliases (
    alias_id TEXT PRIMARY KEY,
    canonical_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_case_publication_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    submission_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    decision_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(case_id,submission_id,fingerprint,decision_json)
);
CREATE INDEX IF NOT EXISTS idx_episodes_session ON memory_episodes(session_id, created_at);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    lab_id TEXT NOT NULL,
    project_state TEXT NOT NULL,
    mode TEXT NOT NULL,
    baseline_id TEXT NOT NULL,
    custom_brief TEXT NOT NULL DEFAULT '',
    weights_json TEXT NOT NULL,
    redlines_json TEXT NOT NULL,
    budget_cny REAL NOT NULL,
    pass_score REAL NOT NULL,
    invite_code TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_memberships (
    user_id TEXT NOT NULL, task_id TEXT NOT NULL, joined_at TEXT NOT NULL,
    PRIMARY KEY(user_id, task_id)
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    intern_name TEXT NOT NULL,
    mode TEXT NOT NULL,
    current_step_idx INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'in_progress',
    messages_json TEXT NOT NULL DEFAULT '[]',
    current_code TEXT NOT NULL,
    hint_level_used INTEGER NOT NULL DEFAULT 0,
    paste_events_count INTEGER NOT NULL DEFAULT 0,
    qa_questions_json TEXT NOT NULL DEFAULT '[]',
    qa_answers_json TEXT NOT NULL DEFAULT '{}',
    stage_deliverables_json TEXT NOT NULL DEFAULT '{}',
    total_tokens INTEGER NOT NULL DEFAULT 0,
    cache_hit_tokens INTEGER NOT NULL DEFAULT 0,
    saved_gate_tokens INTEGER NOT NULL DEFAULT 0,
    total_cost_cny REAL NOT NULL DEFAULT 0.0,
    latest_score REAL,
    latest_report_json TEXT NOT NULL DEFAULT '{}',
    supervisor_decision TEXT NOT NULL DEFAULT 'pending',
    supervisor_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS submissions (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    round_no INTEGER NOT NULL,
    code TEXT NOT NULL,
    diff_text TEXT NOT NULL,
    gate_passed INTEGER NOT NULL,
    gate_issues_json TEXT NOT NULL,
    sandbox_passed INTEGER NOT NULL,
    sandbox_output_json TEXT NOT NULL,
    agent_review_json TEXT NOT NULL,
    weighted_score REAL NOT NULL,
    redline_violations_json TEXT NOT NULL,
    delivery_ready INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS token_ledger (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    cache_hit_tokens INTEGER NOT NULL DEFAULT 0,
    cache_miss_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    cost_cny REAL NOT NULL DEFAULT 0.0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    saved_by_gate_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS custom_labs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    project_state TEXT NOT NULL,
    brief TEXT NOT NULL,
    incident_logs TEXT NOT NULL DEFAULT '',
    starter_code TEXT NOT NULL,
    test_harness_code TEXT NOT NULL,
    reference_code TEXT NOT NULL DEFAULT '',
    required_symbols_json TEXT NOT NULL DEFAULT '[]',
    project_files_json TEXT NOT NULL DEFAULT '[]',
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_submissions_session ON submissions(session_id, round_no);

CREATE TABLE IF NOT EXISTS learning_profiles (
    user_id TEXT PRIMARY KEY,
    focus_skills_json TEXT NOT NULL DEFAULT '[]',
    weekly_hours INTEGER NOT NULL DEFAULT 3,
    diagnostic_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learning_plan_runs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    evidence_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS training_contracts (
    session_id TEXT PRIMARY KEY,
    snapshot_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS training_events (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_training_events_session ON training_events(session_id,created_at);
"""

DEFAULT_TASK_CONFIGS = [
    ("task_default_concurrency", "lab_concurrency_hotfix", "anti_loss", "training", "HOTFIX-101"),
    ("task_default_sqli", "lab_sqli_redaction", "security_compliance", "training", "SEC-202"),
    ("task_default_ratelimit", "lab_ratelimit_api", "agile_delivery", "training", "API-303"),
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _create_schema_and_seed(conn: sqlite3.Connection) -> None:
    """Idempotent: create tables, seed demo users, default norms and 3 default tasks if empty."""
    conn.executescript(SCHEMA_SQL)
    # Preserve existing source provenance; never reactivate revoked evidence.
    conn.execute("INSERT OR IGNORE INTO memory_case_evidence "
                 "(submission_id,case_id,original_case_id,session_id,validation_json,status,created_at) "
                 "SELECT submission_id,id,id,session_id,validation_json,"
                 "CASE WHEN status='published' THEN 'active' ELSE 'revoked' END,created_at FROM memory_case_studies")
    # Safe idempotent migration for pre-existing DBs missing sessions or norm memory columns
    sess_cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
    if "user_id" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
    if "stage_deliverables_json" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN stage_deliverables_json TEXT NOT NULL DEFAULT '{}'")
    if "supervisor_submission_id" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN supervisor_submission_id TEXT NOT NULL DEFAULT ''")
    # Existing profiles may still have retired recruitment fields; do not expose or use them.
    profile_cols = {r[1] for r in conn.execute("PRAGMA table_info(learning_profiles)")}
    if "focus_skills_json" not in profile_cols:
        conn.execute("ALTER TABLE learning_profiles ADD COLUMN focus_skills_json TEXT NOT NULL DEFAULT '[]'")
    task_cols = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
    if "created_by" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN created_by TEXT NOT NULL DEFAULT ''")
    if "visibility" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN visibility TEXT NOT NULL DEFAULT 'invite'")
    if "competency_tags_json" not in task_cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN competency_tags_json TEXT NOT NULL DEFAULT '[]'")
    for table in ("procedural_sops", "memory_relations"):
        if "status" not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
    ledger_cols = {r[1] for r in conn.execute("PRAGMA table_info(token_ledger)")}
    if "execution_type" not in ledger_cols:
        conn.execute("ALTER TABLE token_ledger ADD COLUMN execution_type TEXT NOT NULL DEFAULT 'model_api'")
        conn.execute("UPDATE token_ledger SET execution_type='local_check' WHERE model='local-ast-gate'")
    if "execution_status" not in ledger_cols:
        conn.execute("ALTER TABLE token_ledger ADD COLUMN execution_status TEXT NOT NULL DEFAULT 'completed'")
    if "usage_known" not in ledger_cols:
        conn.execute("ALTER TABLE token_ledger ADD COLUMN usage_known INTEGER NOT NULL DEFAULT 1")
    # Raw training records stay private; only explicitly approved case extracts are shared.
    conn.execute("UPDATE memory_episodes SET access_role='enterprise_only' "
                 "WHERE event_type IN ('submission_defect','verified_fix','supervisor_review')")

    lab_cols = {r[1] for r in conn.execute("PRAGMA table_info(custom_labs)").fetchall()}
    if "created_by" not in lab_cols:
        conn.execute("ALTER TABLE custom_labs ADD COLUMN created_by TEXT NOT NULL DEFAULT ''")
    if "contract_notes" not in lab_cols:
        conn.execute("ALTER TABLE custom_labs ADD COLUMN contract_notes TEXT NOT NULL DEFAULT ''")
    if "project_files_json" not in lab_cols:
        conn.execute("ALTER TABLE custom_labs ADD COLUMN project_files_json TEXT NOT NULL DEFAULT '[]'")
    if "archived" not in lab_cols:
        conn.execute("ALTER TABLE custom_labs ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")

    if "project_files_json" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN project_files_json TEXT NOT NULL DEFAULT '[]'")

    norm_cols = {r[1] for r in conn.execute("PRAGMA table_info(enterprise_norms)").fetchall()}
    for col_name, col_ddl in (
        ("version", "TEXT NOT NULL DEFAULT 'v1.0'"),
        ("status", "TEXT NOT NULL DEFAULT 'active'"),
        ("effective_date", "TEXT NOT NULL DEFAULT '2026-01-01'"),
        ("supersedes_code", "TEXT NOT NULL DEFAULT ''"),
        ("access_role", "TEXT NOT NULL DEFAULT 'all'"),
    ):
        if col_name not in norm_cols:
            conn.execute(f"ALTER TABLE enterprise_norms ADD COLUMN {col_name} {col_ddl}")
    now = utc_now_iso()

    # Seed ready-to-use demo student & enterprise accounts if not present
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        from app.engine.auth import hash_password

        demo_users = [
            ("user_student_demo", "student", "李同学", hash_password("123456"), "intern", "计算机科学与技术学院"),
            ("user_enterprise_demo", "enterprise", "王主管", hash_password("123456"), "enterprise", "星火研发技术部"),
        ]
        for uid, uname, dname, phash, role, org in demo_users:
            conn.execute(
                """
                INSERT OR IGNORE INTO users (id, username, display_name, password_hash, role, org_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (uid, uname, dname, phash, role, org, now),
            )

    norm_evolution_meta = {
        "CWE-532": ("v2.0", "2026-03-01", "CWE-532@v1.0"),
        "CWE-362": ("v2.0", "2025-11-12", "CWE-362@v1.0"),
    }
    for norm in DEFAULT_NORMS:
        ver, eff, sup = norm_evolution_meta.get(norm["code"], ("v1.0", "2026-01-15", ""))
        conn.execute(
            """
            INSERT OR IGNORE INTO enterprise_norms
            (id, title, category, code, severity, content, is_redline, is_custom,
             version, status, effective_date, supersedes_code, access_role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, 'active', ?, ?, 'all', ?)
            """,
            (
                f"norm_{norm['code'].lower()}",
                norm["title"],
                norm["category"],
                norm["code"],
                norm["severity"],
                norm["content"],
                1 if norm["is_redline"] else 0,
                ver,
                eff,
                sup,
                now,
            ),
        )
        if norm["code"] in norm_evolution_meta:
            conn.execute(
                """
                UPDATE enterprise_norms
                SET version = ?, effective_date = ?, supersedes_code = ?
                WHERE code = ? AND status = 'active' AND is_custom = 0
                """,
                (ver, eff, sup, norm["code"]),
            )

    # Seed historical superseded episodic versions & 1 enterprise_only norm for conflict/RBAC demos
    historical_and_restricted = [
        (
            "norm_cwe-532_v1",
            "调试阶段日志输出完整字段规范（已废止）",
            "安全合规",
            "CWE-532@v1.0",
            "warning",
            "2024 年早期排障阶段曾允许研发环境与调试日志打印用户完整 11 位手机号以便快速定位工单（已于 2026-03 被数据合规 2.0 通知废止）。",
            0,
            0,
            "v1.0",
            "superseded",
            "2024-03-01",
            "",
            "all",
        ),
        (
            "norm_cwe-362_v1",
            "低并发活动库存先查后扣方案（已废止）",
            "并发与防资损",
            "CWE-362@v1.0",
            "warning",
            "2024 年小流量灰度阶段允许应用层先 SELECT 查询库存余额再执行 UPDATE 扣减（已于 2025-11 双十一超卖复盘后废止）。",
            0,
            0,
            "v1.0",
            "superseded",
            "2024-06-01",
            "",
            "all",
        ),
        (
            "norm_internal_db_01",
            "核心生产双活主库切换与熔断阈值（仅主管可见）",
            "企业高密基础设施",
            "INTERNAL-DB-01",
            "warning",
            "仅限正式运维与研发主管掌握：生产主库 db-prod-master.internal (10.88.12.5) 切换阈值与高密风控密钥策略，严禁向实习生与外部助理暴露。",
            0,
            1,
            "v1.0",
            "active",
            "2026-02-10",
            "",
            "enterprise_only",
        ),
    ]
    for row_vals in historical_and_restricted:
        conn.execute(
            """
            INSERT OR IGNORE INTO enterprise_norms
            (id, title, category, code, severity, content, is_redline, is_custom,
             version, status, effective_date, supersedes_code, access_role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (*row_vals, now),
        )

    # Seed cross-modal semantic memory edges bridging Code <-> Incident <-> Domain <-> Norm
    seed_relations = [
        ("rel_1", "app/service.py::claim_coupon", "code_symbol", "属于业务域", "营销高并发秒杀域", "domain", "HOTFIX-101", "all"),
        ("rel_2", "营销高并发秒杀域", "domain", "关联历史事故", "2025双十一优惠券超卖P0事故", "incident", "INC-2025-1112", "all"),
        ("rel_3", "2025双十一优惠券超卖P0事故", "incident", "强制执行红线", "CWE-362@v2.0", "norm", "CWE-362@v2.0", "all"),
        ("rel_4", "app/repository.py::query_user_orders", "code_symbol", "处理敏感字段", "订单个人手机号审计链路", "domain", "SEC-202", "all"),
        ("rel_5", "订单个人手机号审计链路", "domain", "关联合规通知", "2026数据合规2.0升级通知", "incident", "NOTICE-2026-03", "all"),
        ("rel_6", "2026数据合规2.0升级通知", "incident", "强制执行红线", "CWE-532@v2.0", "norm", "CWE-532@v2.0", "all"),
        ("rel_7", "2026数据合规2.0升级通知", "incident", "强制执行红线", "CWE-89@v1.0", "norm", "CWE-89@v1.0", "all"),
        ("rel_8", "app/policy_service.py::RefundPolicyService", "code_symbol", "属于业务域", "售后退款风控域", "domain", "API-303", "all"),
        ("rel_9", "售后退款风控域", "domain", "强制执行规范", "ENG-02@v1.0", "norm", "ENG-02@v1.0", "all"),
        ("rel_10", "售后退款风控域", "domain", "强制执行规范", "ENG-03@v1.0", "norm", "ENG-03@v1.0", "all"),
        ("rel_11", "app/service.py::claim_coupon", "code_symbol", "高密容灾依赖", "INTERNAL-DB-01@v1.0", "norm", "INTERNAL-DB-01@v1.0", "enterprise_only"),
    ]
    for rid, se, st, rel, te, tt, sref, arole in seed_relations:
        conn.execute(
            """
            INSERT OR IGNORE INTO memory_relations
            (id, source_entity, source_type, relation, target_entity, target_type, source_ref, access_role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rid, se, st, rel, te, tt, sref, arole, now),
        )

    # Seed baseline procedural SOPs
    seed_sops = [
        (
            "sop_concurrency_coupon",
            "高并发库存/优惠券扣减排障 4 步 SOP",
            "并发与防资损",
            [
                "Step 1 [日志定位] 核对 claims 实发数与库存余额，识别 SELECT 与 UPDATE 分离导致的 CWE-362 竞态窗口。",
                "Step 2 [事务加锁] 打开连接时设置 isolation_level=None 与合理 timeout，显式执行 BEGIN IMMEDIATE 获取写锁。",
                "Step 3 [原子更新] 合并校验与扣减为 UPDATE coupons SET stock = stock - 1 WHERE id = ? AND stock > 0，依据 rowcount == 1 提交或回滚。",
                "Step 4 [并发压测] 运行 30 并发抢购 10 张券隔离压测，确认实发 10、期末库存 0 且零锁表异常。",
            ],
            ["CWE-362@v2.0", "ENG-01@v1.0", "INC-2025-1112"],
            "all",
        ),
        (
            "sop_order_security",
            "遗留查询模块安全与日志合规加固 4 步 SOP",
            "安全合规",
            [
                "Step 1 [架构对齐] 检查 app/api.py 与 app/audit.py 契约，梳理入参 username、可选 status_filter 与审计日志调用链。",
                "Step 2 [参数化防注入] 移除所有 SQL f-string 拼接，全部改用 `?` 参数化占位符传递动态条件（CWE-89@v1.0）。",
                "Step 3 [统一脱敏] 在写日志前和返回字典前均掩码 11 位手机号中间四位（138****5678），满足 CWE-532@v2.0。",
                "Step 4 [攻击回归] 使用 `' OR '1'='1` 注入载荷与合法过滤条件运行隔离测试验证全绿通过。",
            ],
            ["CWE-89@v1.0", "CWE-532@v2.0", "NOTICE-2026-03"],
            "all",
        ),
        (
            "sop_ratelimit_refund",
            "滑动窗口限流与防幻觉退款契约实现 4 步 SOP",
            "接口契约与限流",
            [
                "Step 1 [时间窗清理] 使用 collections.deque 记录每个 client_id 请求时间戳，请求到达时弹出 <= now_ts - window_sec 的过期记录。",
                "Step 2 [窗口判满] 检查当前桶长度是否 >= max_requests，超限立即返回 code=429（ENG-02@v1.0）。",
                "Step 3 [入口先限流后校验] 在 handle_refund_query 中优先调用 check_rate_limit，再严厉拦截 order_days < 0 等非法输入（400）。",
                "Step 4 [防幻觉放行规则] 仅允许 0 <= order_days <= 7 且未拆封（not is_opened）申请通过，其余一律拒绝（ENG-03@v1.0）。",
            ],
            ["ENG-02@v1.0", "ENG-03@v1.0", "SLA-2026-01"],
            "all",
        ),
    ]
    for sid, stitle, sdom, ssteps, srefs, sarole in seed_sops:
        conn.execute(
            """
            INSERT OR IGNORE INTO procedural_sops
            (id, title, domain, steps_json, source_refs_json, access_role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                stitle,
                sdom,
                json.dumps(ssteps, ensure_ascii=False),
                json.dumps(srefs, ensure_ascii=False),
                sarole,
                now,
            ),
        )

    # Seed founding Episodic Events -> consolidated Decision Evolutions
    seed_episodes = [
        (
            "ep_inc_2025_1112",
            "incident",
            "concurrency_stock",
            "SRE 复盘组",
            "",
            "lab_concurrency_hotfix",
            "CWE-362@v2.0",
            "INC-2025-1112",
            "2025 双十一 30 并发抢券压测及线上活动中，先 SELECT stock 再应用层判断后 UPDATE 存在非原子窗口，导致 10 张限量券实发超卖 47 张、库存跌为负数。",
            'cur.execute("SELECT stock FROM coupons WHERE id = ?", (coupon_id,))\nif row[0] <= 0: return False\ncur.execute("UPDATE coupons SET stock = stock - 1 WHERE id = ?", (coupon_id,))',
            'cur.execute("BEGIN IMMEDIATE")\ncur.execute("UPDATE coupons SET stock = stock - 1 WHERE id = ? AND stock > 0", (coupon_id,))\nif cur.rowcount != 1:\n    conn.execute("ROLLBACK")\n    return False',
            "dec_concurrency_stock",
            "all",
        ),
        (
            "ep_audit_2025_09",
            "incident",
            "sql_injection",
            "红蓝渗透审计",
            "",
            "lab_sqli_redaction",
            "CWE-89@v1.0",
            "AUDIT-2025-09",
            "内部订单查询接口曾使用 f-string 拼接 SQL WHERE 条件，在 2025-09 红蓝对抗审计中被 `' OR '1'='1` 注入载荷直接拖出全表客户订单，全面禁止非参数化拼接。",
            'sql = f"SELECT id, phone, amount FROM orders WHERE username = \'{username}\'"\ncur.execute(sql)',
            'sql = "SELECT id, phone, amount FROM orders WHERE username = ?"\nparams = [username]\nif status_filter:\n    sql += " AND status = ?"\n    params.append(status_filter)\ncur.execute(sql, tuple(params))',
            "dec_sql_injection",
            "all",
        ),
        (
            "ep_notice_2026_03",
            "norm_evolution",
            "phone_logging",
            "数据安全委员会",
            "",
            "lab_sqli_redaction",
            "CWE-532@v2.0",
            "NOTICE-2026-03",
            "2024 早期排障约定允许调试日志打印完整 11 位手机号；2026-03 合规审计认定归档日志存在明文撞库泄露风险，正式废止明文日志并强制前 3 后 4 掩码。",
            'logger_fn(f"query user={username} phone={raw_phone}")',
            'masked_phone = f"{raw_phone[:3]}****{raw_phone[-4:]}" if len(raw_phone) >= 7 else "***"\nlogger_fn(f"query user={username} phone={masked_phone}")',
            "dec_phone_logging",
            "all",
        ),
        (
            "ep_sla_2026_01",
            "incident",
            "rate_limit_refund",
            "研发质量架构组",
            "",
            "lab_ratelimit_api",
            "ENG-02@v1.0",
            "SLA-2026-01",
            "早期固定整秒计数器在秒级边界出现 2x 突发流量穿透，且退款契约未校验负数天数；2026-01 事故复盘后改用 deque 精确滑动窗口与前置参数拦截。",
            "# 固定窗口计数或直接 return True 放行\nif order_days <= 7:\n    return {'code': 200}",
            "cutoff = now_ts - self.window_sec\nwhile bucket and bucket[0] <= cutoff:\n    bucket.popleft()\nif order_days < 0 or not isinstance(order_days, int):\n    return {'code': 400}",
            "dec_rate_limit_refund",
            "all",
        ),
    ]
    for (
        eid, etype, etopic, eactor, esid, elab, erule, einc, ewhy, ebad, egood, econsol, erole
    ) in seed_episodes:
        conn.execute(
            """
            INSERT OR IGNORE INTO memory_episodes
            (id, event_type, topic, actor, session_id, lab_id, rule_code, incident_ref,
             why_abandoned, bad_code_snippet, good_code_snippet, consolidated_to, access_role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (eid, etype, etopic, eactor, esid, elab, erule, einc, ewhy, ebad, egood, econsol, erole, now),
        )

    seed_decisions = [
        (
            "dec_concurrency_stock",
            "concurrency_stock",
            "弃用“先查库存再扣减”，改用 BEGIN IMMEDIATE + 条件原子更新",
            "app/service.py::claim_coupon",
            "应用层先执行 SELECT stock，判断 > 0 后再 UPDATE coupons 扣减库存",
            'cur.execute("SELECT stock FROM coupons WHERE id = ?", (coupon_id,))\nif not row or row[0] <= 0: return False\ncur.execute("UPDATE coupons SET stock = stock - 1 WHERE id = ?", (coupon_id,))',
            'conn = sqlite3.connect(db_path, timeout=15.0, isolation_level=None)\ncur.execute("BEGIN IMMEDIATE")\ncur.execute("UPDATE coupons SET stock = stock - 1 WHERE id = ? AND stock > 0", (coupon_id,))\nif cur.rowcount != 1:\n    conn.execute("ROLLBACK")\n    return False',
            "2025 双十一高并发场景下，先 SELECT 再 UPDATE 的两阶段写法存在读-改-写时间窗，30 并发下造成优惠券超卖资损，团队已全面舍弃该旧方案。",
            "INC-2025-1112",
            "CWE-362@v2.0",
            "CWE-362@v1.0",
            "sop_concurrency_coupon",
            1,
            3,
            "all",
        ),
        (
            "dec_sql_injection",
            "sql_injection",
            "弃用 f-string/拼接构造 SQL，强制改用 `?` 参数化占位符",
            "app/repository.py::query_user_orders",
            "使用 Python f-string、+ 或 % 拼接用户入参到 SQL 查询语句",
            'sql = f"SELECT id, phone, amount FROM orders WHERE username = \'{username}\'"\ncur.execute(sql)',
            'sql = "SELECT id, phone, amount FROM orders WHERE username = ?"\nparams = [username]\nif status_filter:\n    sql += " AND status = ?"\n    params.append(status_filter)\ncur.execute(sql, tuple(params))',
            "2025-09 渗透测试使用 `' OR '1'='1` 直接拖出全表敏感订单；同时未绑定 status_filter 导致静默返回脏数据，已列为一票否决红线。",
            "AUDIT-2025-09",
            "CWE-89@v1.0",
            "",
            "sop_order_security",
            1,
            2,
            "all",
        ),
        (
            "dec_phone_logging",
            "phone_logging",
            "废止调试日志打印明文手机号，统一改用前 3 后 4 位掩码",
            "app/repository.py::query_user_orders",
            "在 logger_fn / 审计日志或查询返回结果中直接输出 11 位完整手机号",
            'logger_fn(f"user={username} phone={raw_phone}")',
            'masked = f"{raw_phone[:3]}****{raw_phone[-4:]}" if len(raw_phone) >= 7 else "***"\nlogger_fn(f"user={username} phone={masked}")',
            "2024 早期为方便排障允许输出明文手机号；2026 合规 2.0 审计认定日志平台存在明文撞库泄露隐患，已废止 CWE-532@v1.0。",
            "NOTICE-2026-03",
            "CWE-532@v2.0",
            "CWE-532@v1.0",
            "sop_order_security",
            1,
            2,
            "all",
        ),
        (
            "dec_rate_limit_refund",
            "rate_limit_refund",
            "舍弃固定整秒计数与宽松退款判断，改用 deque 滑动窗口与显式边界校验",
            "app/policy_service.py::RefundPolicyService",
            "固定时间窗计数/占位 return True，以及缺失 order_days < 0 和拆封校验",
            "def check_rate_limit(self, client_id, now_ts):\n    return True  # 未清理过期窗口\nif order_days <= 7: return {'code': 200}",
            "cutoff = now_ts - self.window_sec\nwhile bucket and bucket[0] <= cutoff:\n    bucket.popleft()\nif len(bucket) >= self.max_requests:\n    return False\nif order_days < 0: return {'code': 400}",
            "固定时间窗在边界瞬间承受双倍流量冲击导致雪崩，且负天数绕过校验造成虚假退款单；SLA-2026-01 复盘后强制 deque 滑动窗口与边界前置校验。",
            "SLA-2026-01",
            "ENG-02@v1.0",
            "",
            "sop_ratelimit_refund",
            1,
            1,
            "all",
        ),
    ]
    for (
        did, dtopic, dtitle, dsym, ddesc, ddep, drep, dwhy, dinc, dnorm, dsup, dsop, dcnt, dhelp, drole
    ) in seed_decisions:
        conn.execute(
            """
            INSERT OR IGNORE INTO decision_evolutions
            (id, topic, title, code_symbol, deprecated_pattern_desc, deprecated_code, replacement_code,
             why_abandoned, incident_ref, norm_citation, superseded_norm, linked_sop_id,
             source_episode_count, helped_intern_count, access_role, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (did, dtopic, dtitle, dsym, ddesc, ddep, drep, dwhy, dinc, dnorm, dsup, dsop, dcnt, dhelp, drole, now),
        )

    if conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0:
        for task_id, lab_id, baseline_id, mode, invite in DEFAULT_TASK_CONFIGS:
            lab = GOLDEN_LABS[lab_id]
            baseline = INDUSTRY_BASELINES[baseline_id]
            stages = lab["pipeline_stages"]
            raw_weights = baseline["weights_by_state"][lab["project_state"]]
            weights_dict = dict(zip(stages, raw_weights))
            conn.execute(
                """
                INSERT INTO tasks
                (id, title, lab_id, project_state, mode, baseline_id, custom_brief,
                 weights_json, redlines_json, budget_cny, pass_score, invite_code, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    f"{lab['title']}（{'训练模式' if mode == 'training' else '正式考核'}）",
                    lab_id,
                    lab["project_state"],
                    mode,
                    baseline_id,
                    "",
                    json.dumps(weights_dict, ensure_ascii=False),
                    json.dumps(baseline["redlines"], ensure_ascii=False),
                    baseline["budget_cny"],
                    baseline["pass_score"],
                    invite,
                    now,
                ),
            )
    else:
        for task_id, lab_id, _baseline_id, mode, _invite in DEFAULT_TASK_CONFIGS:
            lab = GOLDEN_LABS[lab_id]
            expected_title = f"{lab['title']}（{'训练模式' if mode == 'training' else '正式考核'}）"
            conn.execute("UPDATE tasks SET title = ?, mode = ? WHERE id = ?", (expected_title, mode, task_id))

    # Existing records remain with the original demo supervisor; sessions keep access.
    conn.execute("UPDATE tasks SET created_by='user_enterprise_demo' WHERE created_by=''")
    conn.execute("UPDATE custom_labs SET created_by='user_enterprise_demo' WHERE created_by=''")
    for task_id, *_ in DEFAULT_TASK_CONFIGS:
        conn.execute("UPDATE tasks SET visibility='public' WHERE id=?", (task_id,))
    conn.execute("INSERT OR IGNORE INTO task_memberships(user_id,task_id,joined_at) "
                 "SELECT user_id,task_id,MIN(created_at) FROM sessions WHERE user_id<>'' GROUP BY user_id,task_id")

    from app.data.knowledge_cases import seed_knowledge_cases
    seed_knowledge_cases(conn, now)


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    fresh = not DB_PATH.exists()
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    if fresh:
        # Self-heal: if the DB file was deleted while the server is running, recreate it on demand
        _create_schema_and_seed(conn)
        conn.commit()
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db_session() as conn:
        _create_schema_and_seed(conn)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"

