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
    qa_answers_json TEXT NOT NULL DEFAULT '[]',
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
    # Safe idempotent migration for pre-existing DBs missing sessions or norm memory columns
    sess_cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
    if "user_id" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
    if "stage_deliverables_json" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN stage_deliverables_json TEXT NOT NULL DEFAULT '{}'")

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
