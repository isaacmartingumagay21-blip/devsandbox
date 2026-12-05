"""Authentication endpoints: register, login, current user identity, and logout."""

import hmac
import os
from typing import Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException

from app.database import db_session, new_id, utc_now_iso
from app.engine.auth import (
    extract_bearer_token,
    get_current_user,
    hash_password,
    issue_token,
    revoke_token,
    verify_password,
)
from app.schemas import LoginRequest, RegisterRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register")
def register(req: RegisterRequest) -> Dict:
    username = req.username.strip()
    display_name = req.display_name.strip()
    org_name = req.org_name.strip()
    role = req.role.strip()
    if role == "enterprise":
        invite = os.getenv("ENTERPRISE_INVITE_CODE", "").strip()
        if not invite or not hmac.compare_digest(req.enterprise_invite_code.encode("utf-8"), invite.encode("utf-8")):
            raise HTTPException(status_code=403, detail="注册主管账号需要有效的企业邀请码；参赛体验可使用演示主管账号。")

    with db_session() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=400, detail=f"账号 `{username}` 已被注册，请直接登录或更换用户名。")

        user_id = new_id("usr")
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO users (id, username, display_name, password_hash, role, org_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, display_name, hash_password(req.password), role, org_name, now),
        )

    token = issue_token(user_id, role)
    return {
        "token": token,
        "user": {
            "id": user_id,
            "username": username,
            "display_name": display_name,
            "role": role,
            "org_name": org_name,
        },
    }


@router.post("/login")
def login(req: LoginRequest) -> Dict:
    username = req.username.strip()
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, username, display_name, password_hash, role, org_name FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if not row or not verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="用户名或密码错误，请核对后重试。")

    token = issue_token(row["id"], row["role"])
    return {
        "token": token,
        "user": {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
            "org_name": row["org_name"],
        },
    }


@router.get("/me")
def me(current_user: Dict = Depends(get_current_user)) -> Dict:
    return {"user": current_user}


@router.post("/logout")
def logout(authorization: Optional[str] = Header(default=None)) -> Dict:
    token = extract_bearer_token(authorization)
    if token:
        revoke_token(token)
    return {"ok": True}
