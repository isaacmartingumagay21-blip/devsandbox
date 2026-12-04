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
    # Safe idempotent migration for pre-existing DBs missing sessions.user_id
    sess_cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
    if "user_id" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
    if "stage_deliverables_json" not in sess_cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN stage_deliverables_json TEXT NOT NULL DEFAULT '{}'")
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

    for norm in DEFAULT_NORMS:
        conn.execute(
            """
            INSERT OR IGNORE INTO enterprise_norms
            (id, title, category, code, severity, content, is_redline, is_custom, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                f"norm_{norm['code'].lower()}",
                norm["title"],
                norm["category"],
                norm["code"],
                norm["severity"],
                norm["content"],
                1 if norm["is_redline"] else 0,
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
