"""Central Academic Assessment Agent package (Phase 4: LangGraph + Google Gemini API)."""

from app.ai.graph import build_assessment_agent_graph, classify_workflow
from app.ai.service import get_agent_status, run_assessment_agent
from app.ai.state import AGENT_NAME, ORCHESTRATOR_NAME, WORKFLOW_DEFINITIONS, AgentState
from app.ai.tools import (
    AVAILABLE_TOOL_NAMES,
    build_agent_tools,
    compute_clo_coverage,
    compute_marks_distribution,
    compute_question_counts,
    compute_student_performance,
)

__all__ = [
    "AGENT_NAME",
    "ORCHESTRATOR_NAME",
    "WORKFLOW_DEFINITIONS",
    "AVAILABLE_TOOL_NAMES",
    "AgentState",
    "build_assessment_agent_graph",
    "classify_workflow",
    "get_agent_status",
    "run_assessment_agent",
    "build_agent_tools",
    "compute_marks_distribution",
    "compute_clo_coverage",
    "compute_question_counts",
    "compute_student_performance",
]
