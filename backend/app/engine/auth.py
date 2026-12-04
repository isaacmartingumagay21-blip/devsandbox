"""Role-Based Authentication & PBKDF2-HMAC-SHA256 password security."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from fastapi import Depends, Header, HTTPException

from app.database import db_session, utc_now_iso

PBKDF2_ITERATIONS = 120_000
TOKEN_TTL_DAYS = 7


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt, expected = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            PBKDF2_ITERATIONS,
        ).hex()
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def issue_token(user_id: str, role: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(days=TOKEN_TTL_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO auth_tokens (token, user_id, role, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (token, user_id, role, expires_at, now.strftime("%Y-%m-%dT%H:%M:%SZ")),
        )
    return token


def revoke_token(token: str) -> None:
    if not token:
        return
    with db_session() as conn:
        conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))


def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def get_current_user(authorization: Optional[str] = Header(default=None)) -> Dict:
    token = extract_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="请先登录身份账号后再访问该功能。")

    with db_session() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.role, u.org_name, u.created_at, t.expires_at
            FROM auth_tokens t
            JOIN users u ON t.user_id = u.id
            WHERE t.token = ?
            """,
            (token,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="登录状态已失效，请重新登录。")

        if row["expires_at"] < utc_now_iso():
            conn.execute("DELETE FROM auth_tokens WHERE token = ?", (token,))
            raise HTTPException(status_code=401, detail="登录凭证已过期，请重新登录。")

    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
        "org_name": row["org_name"],
        "created_at": row["created_at"],
    }


def require_enterprise(user: Dict = Depends(get_current_user)) -> Dict:
    if user.get("role") != "enterprise":
        raise HTTPException(status_code=403, detail="权限不足：仅企业主管/HR账号可执行此管理操作。")
    return user


def require_intern(user: Dict = Depends(get_current_user)) -> Dict:
    if user.get("role") != "intern":
        raise HTTPException(status_code=403, detail="权限不足：仅学生/实习生账号可执行此操作。")
    return user
