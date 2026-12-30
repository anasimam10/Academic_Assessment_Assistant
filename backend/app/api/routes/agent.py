from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai.service import get_agent_status, run_assessment_agent
from app.ai.tools import compute_marks_distribution, compute_student_performance
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.agent import (
    AgentRunRequest,
    AgentRunResponse,
    AgentStatusResponse,
    MarksValidationRequest,
    MarksValidationResponse,
    StudentPerformanceRequest,
    StudentPerformanceResponse,
)

router = APIRouter(prefix="/agent", tags=["Academic Assessment Agent"])


@router.get("/status", response_model=AgentStatusResponse)
def agent_status(current_user: User = Depends(get_current_user)) -> AgentStatusResponse:
    """Return central agent metadata and configuration status (never exposes API keys)."""
    return get_agent_status(current_user.role.name)


@router.post("/run", response_model=AgentRunResponse)
def run_agent(
    payload: AgentRunRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    """Execute the single central LangGraph Academic Assessment Agent."""
    return run_assessment_agent(
        db=db,
        user=current_user,
        message=payload.message,
        workflow=payload.workflow,
        course_id=payload.course_id,
        include_rag=payload.include_rag,
    )


@router.post("/tools/validate-marks", response_model=MarksValidationResponse)
def validate_marks_tool(
    payload: MarksValidationRequest,
    current_user: User = Depends(get_current_user),
) -> MarksValidationResponse:
    """Deterministic marks & CLO coverage calculator (zero Gemini quota consumed)."""
    items = [item.model_dump() for item in payload.items]
    result = compute_marks_distribution(
        total_marks=payload.total_marks,
        items=items,
        required_clos=payload.required_clos,
    )
    return MarksValidationResponse(**result)


@router.post("/tools/student-performance", response_model=StudentPerformanceResponse)
def student_performance_tool(
    payload: StudentPerformanceRequest,
    current_user: User = Depends(get_current_user),
) -> StudentPerformanceResponse:
    """Deterministic CLO-wise performance & weakness calculator (zero Gemini quota consumed)."""
    attempts = [a.model_dump() for a in payload.attempts]
    try:
        result = compute_student_performance(
            attempts=attempts,
            weak_threshold_percent=payload.weak_threshold_percent,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return StudentPerformanceResponse(**result)
