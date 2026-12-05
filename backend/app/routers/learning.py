"""Training feedback and optional warm-up; no career or recruitment endpoints."""
from typing import Dict

from fastapi import APIRouter, Depends, HTTPException

from app.engine.auth import require_intern
from app.engine.learning_career import build_dashboard, public_catalog, save_plan, save_profile, score_diagnostic
from app.schemas import DiagnosticRequest, LearningProfileRequest

router = APIRouter(prefix="/api/learning", tags=["training-feedback"])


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
