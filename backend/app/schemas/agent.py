from typing import Any

from pydantic import BaseModel, Field

from app.schemas.rag import RagSourceReference


class AgentStatusResponse(BaseModel):
    agent_name: str
    orchestrator: str
    phase: int
    gemini_enabled: bool = True
    gemini_configured: bool
    model_id: str
    fallback_models: list[str] = Field(default_factory=list)
    supported_workflows: list[str]
    available_tools: list[str]


class AgentRunRequest(BaseModel):
    message: str = Field(min_length=2, max_length=4000)
    workflow: str | None = None
    course_id: int | None = None
    include_rag: bool = True


class ToolExecutionSummary(BaseModel):
    tool_name: str
    arguments: dict[str, Any]
    summary: str


class AgentRunResponse(BaseModel):
    agent_name: str
    orchestrator: str
    model_id: str
    fallback_used: bool = False
    attempted_models: list[str] = Field(default_factory=list)
    workflow: str
    course_id: int | None = None
    answer: str
    sources: list[RagSourceReference]
    tool_executions: list[ToolExecutionSummary]
    validation_warnings: list[str]


class MarksItemInput(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    marks: float = Field(gt=0)
    clo_code: str | None = None
    question_type: str | None = None
    difficulty: str | None = None


class MarksValidationRequest(BaseModel):
    total_marks: float = Field(gt=0)
    items: list[MarksItemInput] = Field(min_length=1)
    required_clos: list[str] | None = None


class MarksValidationResponse(BaseModel):
    expected_total_marks: float
    actual_total_marks: float
    is_total_valid: bool
    difference: float
    by_clo: dict[str, dict[str, float]]
    by_question_type: dict[str, dict[str, float]]
    by_difficulty: dict[str, dict[str, float]]
    clo_coverage: dict[str, Any] | None = None


class PracticeAttemptInput(BaseModel):
    clo_code: str = Field(min_length=1, max_length=32)
    score: float = Field(ge=0)
    max_score: float = Field(gt=0)


class StudentPerformanceRequest(BaseModel):
    attempts: list[PracticeAttemptInput] = Field(min_length=1)
    weak_threshold_percent: float = Field(default=60.0, ge=0.0, le=100.0)


class StudentPerformanceResponse(BaseModel):
    total_attempts: int
    total_score: float
    total_max_score: float
    overall_percentage: float
    weak_threshold_percent: float
    clo_performance: dict[str, dict[str, float]]
    weak_clos: list[str]
