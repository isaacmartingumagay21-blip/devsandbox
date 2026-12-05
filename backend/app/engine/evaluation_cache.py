"""Database-backed, user-scoped reuse of identical evaluation evidence."""
import functools
import hashlib
import inspect
import json
import re
from app.database import db_session, utc_now_iso
from app.config import has_live_api_key, DEEPSEEK_BASE_URL, PEOPLE_TOKEN_BASE_URL
from app.engine.assessment_policy import POLICY_VERSION


def _stable(value):
    if isinstance(value, dict):
        return {k: _stable(v) for k, v in value.items() if k not in ("timestamp", "updated_at", "created_at", "elapsed_ms", "isolation_label")}
    if isinstance(value, list):
        return [_stable(v) for v in value if not isinstance(v, dict) or v.get("role") not in ("sandbox", "gate")]
    return value


def cached_evaluation(kind):
    def decorate(fn):
        signature = inspect.signature(fn)
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            evidence = dict(signature.bind(*args, **kwargs).arguments)
            session_id = evidence.pop("session_id")
            evidence.pop("budget_cny", None)
            # Execution duration is not a grading criterion. Preserve actual pass/fail.
            if "sandbox_result" in evidence:
                sandbox = evidence["sandbox_result"]
                evidence["sandbox_result"] = _stable(dict(sandbox))
                evidence["sandbox_result"]["stdout"] = re.sub(r"\d+(?:\.\d+)?\s*ms", "<duration>", str(sandbox.get("stdout", "")))
            with db_session() as conn:
                row = conn.execute("SELECT user_id,task_id FROM sessions WHERE id=?", (session_id,)).fetchone()
                if not row:
                    return fn(*args, **kwargs)
                contract = conn.execute("SELECT snapshot_json FROM training_contracts WHERE session_id=?", (session_id,)).fetchone()
                norms = [dict(r) for r in conn.execute("SELECT code,version,content,status FROM enterprise_norms WHERE access_role='all' ORDER BY id")]
                conn.execute("CREATE TABLE IF NOT EXISTS evaluation_cache (id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload_json TEXT NOT NULL, created_at TEXT NOT NULL)")
                key_payload = [POLICY_VERSION, kind, row["user_id"], row["task_id"], bool(has_live_api_key()),
                               json.loads(contract[0]) if contract else None, norms, _stable(evidence),
                               ["deepseek-chat", "deepseek-reasoner", DEEPSEEK_BASE_URL, PEOPLE_TOKEN_BASE_URL, 0.2, 0.1]]
                key = hashlib.sha256(json.dumps(key_payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                cached = conn.execute("SELECT payload_json FROM evaluation_cache WHERE id=?", (key,)).fetchone()
            if cached:
                return {**json.loads(cached[0]), "evaluation_evidence_hash": key, "evaluation_reused": True}
            result = fn(*args, **kwargs)
            result = {**result, "evaluation_evidence_hash": key, "evaluation_reused": False}
            # A transient model outage must not pin a fallback to future live evaluations.
            if not (has_live_api_key() and result.get("offline_fallback")):
                with db_session() as conn:
                    conn.execute("INSERT OR IGNORE INTO evaluation_cache VALUES (?,?,?,?)", (key, kind, json.dumps(result, ensure_ascii=False), utc_now_iso()))
                    result = json.loads(conn.execute("SELECT payload_json FROM evaluation_cache WHERE id=?", (key,)).fetchone()[0])
            return result
        return wrapped
    return decorate
