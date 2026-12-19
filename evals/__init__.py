"""Executable deterministic agent evaluation benchmark suite for Room by Room.

Turns the nine development review cases in examples/agent-review.md into
isolated fixtures, multi-axis deterministic graders, and reproducible
reference, naive, and recorded-transcript runs.
"""

from evals.cases import CASE_IDS, RUBRIC_VERSION, SUITE_VERSION, EvalCase, get_case, get_cases
from evals.graders import (
    AXES,
    VALID_STATUSES,
    AgentAttempt,
    AxisScore,
    CaseGrade,
    Violation,
    grade_attempt,
    grade_suite,
)

__all__ = [
    "AXES",
    "AgentAttempt",
    "AxisScore",
    "CASE_IDS",
    "CaseGrade",
    "EvalCase",
    "RUBRIC_VERSION",
    "SUITE_VERSION",
    "VALID_STATUSES",
    "Violation",
    "get_case",
    "get_cases",
    "grade_attempt",
    "grade_suite",
]
