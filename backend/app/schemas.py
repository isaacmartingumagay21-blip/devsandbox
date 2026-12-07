"""Pydantic schemas for FastAPI endpoints."""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=32)
    password: str = Field(..., min_length=4, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=32)
    role: str = Field(..., pattern="^(intern|enterprise)$")
    org_name: str = Field(default="", max_length=64)
    enterprise_invite_code: str = Field(default="", max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class NormPreviewRequest(BaseModel):
    title: str
    category: str = "企业定制规范"
    code: str
    severity: str = "warning"
    is_redline: bool = False
    content: str
    access_role: str = Field(default="all", pattern="^(all|enterprise_only)$")
    effective_date: Optional[str] = None
    supersedes_codes: List[str] = Field(default_factory=list, max_length=20)


class MemoryQueryRequest(BaseModel):
    query: str = Field(..., min_length=1)
    role: str = Field(default="intern", pattern="^(intern|enterprise)$")
    query_type: str = Field(default="auto")


class CreateTaskRequest(BaseModel):
    title: Optional[str] = None
    lab_id: str
    mode: str = Field(default="training", pattern="^(training|exam)$")
    visibility: str = Field(default="invite", pattern="^(public|invite)$")
    baseline_id: str = "anti_loss"
    custom_brief: str = ""
    weights: Optional[Dict[str, float]] = None
    redlines: Optional[List[str]] = None
    budget_cny: float = Field(default=1.0, ge=0.05, le=20.0)
    pass_score: float = Field(default=75.0, ge=40.0, le=99.0)
    competency_tags: Optional[List[str]] = None


class LearningProfileRequest(BaseModel):
    focus_skills: List[str] = Field(default_factory=list, max_length=6)
    weekly_hours: int = Field(default=3, ge=1, le=40)


class DiagnosticRequest(BaseModel):
    answers: Dict[str, str]


class SupervisorDecisionRequest(BaseModel):
    decision: str  # approved | rejected
    note: str = ""

class KnowledgePublishDecision(BaseModel):
    action: str = Field(default='auto',pattern='^(auto|coexist|supersede)$')
    target_case_ids: List[str] = Field(default_factory=list,max_length=12)
    reason: str = Field(default='',max_length=3000)
    comparison_fingerprint: str = ''


class StartSessionRequest(BaseModel):
    task_id: str
    intern_name: Optional[str] = None


class JoinTaskRequest(BaseModel):
    invite_code: str = Field(..., min_length=1, max_length=80)


class ChatRequest(BaseModel):
    message: str


class HintRequest(BaseModel):
    level: int = Field(default=1, ge=1, le=3)
    code: Optional[str] = None


class SubmitCodeRequest(BaseModel):
    code: str
    paste_events_count: int = 0
    project_files: Optional[List[Dict[str, object]]] = None


class TargetedQASubmitItem(BaseModel):
    id: str
    answer: str
    elapsed_sec: int = 0
    timed_out: bool = False


class TargetedQASubmitRequest(BaseModel):
    answers: List[TargetedQASubmitItem]
    paste_events_count: int = 0


class StageDeliverableRequest(BaseModel):
    stage_name: str = Field(..., min_length=1)
    content: str = Field(..., min_length=10)


class CreateCustomLabRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=80)
    project_state: str = Field(default="unstarted", pattern="^(completed|half_completed|unstarted)$")
    brief: str = Field(..., min_length=10)
    incident_logs: str = ""
    starter_code: str = Field(..., min_length=5)
    project_files: Optional[List[Dict[str, object]]] = None
    test_harness_code: str = Field(..., min_length=5)
    reference_code: str = ""
    contract_notes: str = Field(default="", max_length=5000)
    required_symbols: Optional[List[str]] = None


class ArchiveCustomLabRequest(BaseModel):
    archived: bool = True

