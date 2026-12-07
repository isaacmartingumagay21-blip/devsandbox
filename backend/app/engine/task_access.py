"""Public practice and explicitly joined teacher tasks share one access policy."""
from fastapi import HTTPException
from app.database import db_session


def task_filter(user, alias="t"):
    if user["role"] == "enterprise":
        return f"{alias}.created_by=?", [user["id"]]
    return (f"({alias}.visibility='public' OR EXISTS (SELECT 1 FROM task_memberships m "
            f"WHERE m.task_id={alias}.id AND m.user_id=?))", [user["id"]])


def require_task_access(task_id, user):
    clause, params = task_filter(user)
    with db_session() as conn:
        row = conn.execute(f"SELECT t.* FROM tasks t WHERE t.id=? AND {clause}", [task_id, *params]).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="尚未加入该任务，或没有管理权限；请先使用教师提供的口令加入。")
    return dict(row)


def require_report_access(session_id, user):
    with db_session() as conn:
        row = conn.execute("SELECT task_id FROM sessions WHERE id=?", (session_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="未找到实训记录")
    require_task_access(row["task_id"], user)


def visible_lab_ids(user):
    clause, params = task_filter(user)
    with db_session() as conn:
        ids = {r[0] for r in conn.execute(f"SELECT t.lab_id FROM tasks t WHERE {clause}", params)}
        if user["role"] == "enterprise":
            ids.update(r[0] for r in conn.execute(
                "SELECT id FROM custom_labs WHERE created_by=? AND COALESCE(archived, 0)=0",
                (user["id"],),
            ))
    return ids
