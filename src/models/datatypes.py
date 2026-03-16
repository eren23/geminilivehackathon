"""Shared data contracts for WebWeaver."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class SubtaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class Subtask:
    id: str
    action: str
    success_criteria: str
    depends_on: list[str]
    status: SubtaskStatus = SubtaskStatus.PENDING
    result: str | None = None
    error_history: list[str] = field(default_factory=list)
    retries: int = 0
    max_retries: int = 2


@dataclass
class Plan:
    goal: str
    subtasks: list[Subtask]
    dom_snapshot: str | None = None


@dataclass
class NavigationResult:
    success: bool
    result_text: str
    screenshot_bytes: bytes
    steps_taken: int
    final_url: str
    action_log: list[dict] = field(default_factory=list)


@dataclass
class VerificationResult:
    verified: bool
    confidence: float
    reason: str


@dataclass
class RecoveryStrategy:
    modified_action: str
    reasoning: str
    alternative_approach: bool
