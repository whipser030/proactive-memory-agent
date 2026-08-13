"""Data contracts for the trigger-driven session memory path."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProfileRequirement:
    """One independently verifiable task requirement."""

    requirement_id: str
    source_quote: str
    requirement: str
    verification: str
    state: str = "unverified"
    evidence: str = ""
    source_event_id: str = ""
    source_step_id: int = 1

    def to_dict(self) -> dict[str, str | int]:
        return {
            "requirement_id": self.requirement_id,
            "source_quote": self.source_quote,
            "requirement": self.requirement,
            "verification": self.verification,
            "state": self.state,
            "evidence": self.evidence,
            "source_event_id": self.source_event_id,
            "source_step_id": self.source_step_id,
        }


@dataclass(frozen=True)
class WorkingStatus:
    """One task-local issue that remains open or has been resolved."""

    issue_id: str
    subject: str
    state: str
    evidence: str
    required_check: str

    def to_dict(self) -> dict[str, str]:
        return {
            "issue_id": self.issue_id,
            "subject": self.subject,
            "state": self.state,
            "evidence": self.evidence,
            "required_check": self.required_check,
        }


@dataclass
class SessionMemoryOperation:
    action: str
    memory_id: str | None = None
    content: str | None = None
    success: bool = True
    error: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class SessionMemoryResult:
    operations: list[SessionMemoryOperation]
    should_inject: bool
    context_for_action: str | None = None
    raw_response_phase1: str | None = None
    raw_response_phase2: str | None = None
    reasoning_phase1: str | None = None
    reasoning_phase2: str | None = None
    user_prompt_phase1: str | None = None
    user_prompt_phase2: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    visible_completion_tokens: int = 0
    cache_tokens: int = 0
    cost_usd: float = 0.0
    latency_sec: float = 0.0
    model_calls: list[dict] | None = None
    errors: list[str] | None = None
    candidate_memory_ids: list[str] = field(default_factory=list)
    candidate_memory_types: list[str] = field(default_factory=list)
    candidate_memory_tiers: list[str] = field(default_factory=list)
    selected_memory_ids: list[str] = field(default_factory=list)
    selected_memory_types: list[str] = field(default_factory=list)
    selected_memory_tiers: list[str] = field(default_factory=list)
    selected_memory_contents: list[str] = field(default_factory=list)
    selected_injections: list[str] = field(default_factory=list)
    injection_status: str = "not_run"
    retrieval_family: str | None = None
    # One audit record per independently evaluated Phase 2 family. A merged
    # controller result retains every prompt/response instead of silently
    # replacing earlier families with the last call.
    phase2_family_results: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class TriggerObservation:
    rule_id: str
    channel: str
    recommended_action: str | None
    reason: str
    evidence: tuple[str, ...]
    issue_id: str
    subject_key: str
    source_event_id: str
    source_step_id: int
    evidence_step_ids: tuple[int, ...]
    target_tier: str = "working_memory"
    construction_strength: str | None = None
    related_memory_ids: tuple[str, ...] = ()
    maintenance_reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "channel": self.channel,
            "recommended_action": self.recommended_action,
            "reason": self.reason,
            "evidence": list(self.evidence),
            "issue_id": self.issue_id,
            "subject_key": self.subject_key,
            "source_event_id": self.source_event_id,
            "source_step_id": self.source_step_id,
            "evidence_step_ids": list(self.evidence_step_ids),
            "target_tier": self.target_tier,
            "construction_strength": self.construction_strength,
            "related_memory_ids": list(self.related_memory_ids),
            "maintenance_reasons": list(self.maintenance_reasons),
        }
