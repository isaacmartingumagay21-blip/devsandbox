"""Personal learning, consent-based evidence sharing, and enterprise-defined role matching."""
import json
from typing import Dict

from fastapi import APIRouter, Depends, HTTPException

from app.data.career import ROLES, SKILLS
from app.database import db_session, new_id, utc_now_iso
from app.engine.auth import require_enterprise, require_intern
from app.engine.learning_career import build_dashboard, public_catalog, save_plan, save_profile, score_diagnostic
from app.engine.sanitizer import sanitize_text
from app.schemas import CareerJobRequest, DiagnosticRequest, LearningProfileRequest

router = APIRouter(prefix="/api/learning", tags=["learning-career"])


@router.get("/catalog")
def catalog(_user: Dict = Depends(require_intern)):
    return public_catalog()


@router.get("/dashboard")
def dashboard(user: Dict = Depends(require_intern)):
    return build_dashboard(user["id"])


@router.put("/profile")
def profile(req: LearningProfileRequest, user: Dict = Depends(require_intern)):
    try:
        return save_profile(user["id"], req)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/diagnostic")
def diagnostic(req: DiagnosticRequest, user: Dict = Depends(require_intern)):
    try:
        return score_diagnostic(user["id"], req.answers)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/plan")
def plan(user: Dict = Depends(require_intern)):
    return save_plan(user["id"])


@router.get("/enterprise")
def enterprise_dashboard(_user: Dict = Depends(require_enterprise)):
    with db_session() as conn:
        students = [dict(r) for r in conn.execute("SELECT u.id,u.display_name FROM users u JOIN learning_profiles p ON p.user_id=u.id WHERE p.share_with_enterprise=1 AND u.role='intern'")]
        jobs = [dict(r) for r in conn.execute("SELECT * FROM career_jobs ORDER BY created_at DESC,id")]
    candidates = []
    for student in students:
        report = build_dashboard(student["id"])
        candidates.append({"user_id": student["id"], "display_name": student["display_name"],
                           "target_role": ROLES[report["profile"]["target_role"]]["title"],
                           "competencies": report["competencies"], "matches": report["matches"], "portfolio": report["portfolio"]})
    for job in jobs:
        job["requirements"] = json.loads(job.pop("requirements_json"))
    return {"candidates": candidates, "jobs": jobs, **public_catalog()}


@router.post("/jobs")
def create_job(req: CareerJobRequest, user: Dict = Depends(require_enterprise)):
    if req.role_id not in ROLES or not req.requirements or any(k not in SKILLS or type(v) is not int or not 1 <= v <= 100 for k,v in req.requirements.items()):
        raise HTTPException(status_code=422, detail="岗位方向、能力项或阈值无效")
    job_id = new_id("job")
    with db_session() as conn:
        conn.execute("INSERT INTO career_jobs (id,title,role_id,description,requirements_json,source_kind,created_by,created_at) VALUES (?,?,?,?,?,'enterprise',?,?)",
                     (job_id, sanitize_text(req.title)["sanitized_text"], req.role_id,
                      sanitize_text(req.description)["sanitized_text"], json.dumps(req.requirements), user["id"], utc_now_iso()))
    return {"id": job_id, "source_kind": "enterprise"}
