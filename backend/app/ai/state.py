"""Shared LangGraph workflow state and workflow definitions for the central agent."""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

AGENT_NAME = "Academic Assessment Agent"
ORCHESTRATOR_NAME = "langgraph"

WORKFLOW_DEFINITIONS: dict[str, dict[str, Any]] = {
    "general_academic": {
        "label": "General Academic Q&A",
        "roles": {"INSTRUCTOR", "STUDENT"},
        "keywords": (),
    },
    "clo_analysis": {
        "label": "CLO Analysis",
        "roles": {"INSTRUCTOR"},
        "keywords": ("clo", "learning outcome", "bloom", "syllabus", "course outline"),
    },
    "exam_blueprint": {
        "label": "Exam Blueprint Planning",
        "roles": {"INSTRUCTOR"},
        "keywords": ("blueprint", "marks distribution", "exam plan", "weightage", "total marks"),
    },
    "exam_generation": {
        "label": "Exam Question Generation",
        "roles": {"INSTRUCTOR"},
        "keywords": ("generate question", "exam paper", "mcq", "short question", "long question"),
    },
    "paper_checking": {
        "label": "Examination Paper Checking",
        "roles": {"INSTRUCTOR"},
        "keywords": ("check paper", "audit paper", "duplicate question", "ambiguous", "paper review"),
    },
    "rubric_analysis": {
        "label": "Assignment & Rubric Analysis",
        "roles": {"INSTRUCTOR", "STUDENT"},
        "keywords": ("rubric", "assignment", "marking criteria", "rubrictrace"),
    },
    "answer_evaluation": {
        "label": "Answer Evaluation",
        "roles": {"INSTRUCTOR", "STUDENT"},
        "keywords": ("evaluate answer", "grade", "marking scheme", "feedback on my answer"),
    },
    "mistake_analysis": {
        "label": "Mistake Analysis & Revision",
        "roles": {"STUDENT", "INSTRUCTOR"},
        "keywords": ("mistake", "weak clo", "recurring error", "weakness"),
    },
    "study_planning": {
        "label": "Personalized Study Planning",
        "roles": {"STUDENT", "INSTRUCTOR"},
        "keywords": ("study plan", "revision schedule", "exam date", "prepare for"),
    },
}


def allowed_workflows_for_role(role: str) -> list[str]:
    upper = role.upper()
    return [wf for wf, meta in WORKFLOW_DEFINITIONS.items() if upper in meta["roles"]]


class AgentState(TypedDict):
    """State passed across all nodes of the single central LangGraph workflow."""

    messages: Annotated[list[BaseMessage], add_messages]
    user_id: int
    user_role: str
    user_name: str
    course_id: int | None
    requested_workflow: str | None
    workflow: str
    include_rag: bool
    tool_steps: int
    max_tool_steps: int
    gemini_calls: int
    preloaded_context: str
    tool_executions: list[dict[str, Any]]
    rag_sources: list[dict[str, Any]]
    validation_warnings: list[str]
    final_answer: str
