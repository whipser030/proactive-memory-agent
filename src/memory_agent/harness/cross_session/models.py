"""Data contracts for the append-only cross-session memory store."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LTMRecord:
    memory_id: str
    scope_id: str
    source_task_id: str
    source_session_id: str
    source_event_id: str
    source_step_id: int
    memory_type: str
    origin: str
    content: str
    scope: str
    metadata: dict = field(default_factory=dict)
    embedding_text: str = ""
    created_at: str = ""


@dataclass(frozen=True)
class LTMMatch:
    record: LTMRecord
    distance: float
    rerank_score: float | None = None
