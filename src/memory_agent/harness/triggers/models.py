"""Data contracts for deterministic trigger evaluation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class IssueLifecycle(StrEnum):
    OBSERVED = "observed"
    PENDING_EVIDENCE = "pending_evidence"
    ACTIONABLE = "actionable"
    REMEDIATION_IN_PROGRESS = "remediation_in_progress"
    VERIFIED_RESOLVED = "verified_resolved"
    CLOSED = "closed"


class TriggerChannel(StrEnum):
    CONSTRUCT = "construct"
    RETRIEVE = "retrieve"


class MemoryTier(StrEnum):
    """Physical memory store targeted by a trigger hit."""

    WORKING = "working_memory"
    LTM = "ltm"


@dataclass(frozen=True)
class IssueCandidate:
    """Cheap lexical suspicion which is not yet allowed to mutate issue state."""

    candidate_id: str
    candidate_type: str
    subject_key: str
    matched_terms: tuple[str, ...]
    evidence_spans: tuple[str, ...]
    source_scopes: tuple[str, ...]
    step: int
    evidence_fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class IssueAssessment:
    """Semantic verdict for one disputed issue candidate."""

    candidate_id: str
    confirmed: bool
    confirmed_type: str | None
    reason: str
    supporting_evidence: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TriggerContext:
    session_id: str
    task_id: str
    step: int
    task_description: str
    observation: str = ""
    analysis: str = ""
    plan: str = ""
    commands: tuple[str, ...] = ()
    lifecycle_stage: str = "running"
    artifacts: tuple[dict[str, Any], ...] = ()
    reward: float | None = None
    evaluation_passed: bool | None = None
    evaluator_feedback: str = ""


@dataclass(frozen=True)
class TriggerSignals:
    matches: dict[str, tuple[str, ...]]
    scoped_matches: dict[str, dict[str, tuple[str, ...]]]
    failure_fingerprint: str | None
    command_signature: str | None
    plan_signature: str | None
    subject_key: str
    # Stable, directly observed acceptance facts. These exclude step IDs and
    # free-form plans so semantically unchanged evidence remains deduplicable.
    acceptance_evidence: tuple[str, ...] = ()
    acceptance_conflicts: tuple[str, ...] = ()
    nonzero_exit: bool = False

    def has(self, name: str, *scopes: str) -> bool:
        if scopes:
            return any(self.scoped_matches.get(scope, {}).get(name) for scope in scopes)
        return bool(self.matches.get(name))

    def evidence(self, name: str) -> tuple[str, ...]:
        return self.matches.get(name, ())


@dataclass
class ConstraintRecord:
    constraint_id: str
    subject_key: str
    text: str
    required_attributes: set[str] = field(default_factory=set)
    verified_attributes: set[str] = field(default_factory=set)
    opened_step: int = 1
    revision: int = 1


@dataclass
class VerificationRecord:
    subject_key: str
    attributes: set[str]
    step: int
    successful: bool
    evidence: tuple[str, ...] = ()


@dataclass
class PendingIssue:
    issue_id: str
    issue_type: str
    subject_key: str
    lifecycle_state: IssueLifecycle
    opened_step: int
    last_updated_step: int
    evidence: list[str] = field(default_factory=list)
    failure_fingerprint: str | None = None
    root_cause_key: str | None = None
    failure_count: int = 0
    last_failure_counted_step: int | None = None
    attempted_strategy_signatures: list[str] = field(default_factory=list)
    evidence_step_ids: list[int] = field(default_factory=list)
    required_validation: set[str] = field(default_factory=set)
    revision: int = 1
    # Last semantic evidence emitted per retrieval rule. Keeping this on the
    # issue allows a closed issue to reopen when authoritative evidence changes.
    evidence_fingerprints: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class StateTransition:
    issue_id: str
    issue_type: str
    before: IssueLifecycle | None
    after: IssueLifecycle
    revision: int


@dataclass(frozen=True)
class TriggerHit:
    rule_id: str
    channel: TriggerChannel
    issue_id: str
    reason: str
    evidence: tuple[str, ...]
    evidence_revision: int
    priority: int = 1
    target_tier: MemoryTier = MemoryTier.WORKING
    source_session_id: str = ""
    source_task_id: str = ""
    source_step_id: int = 0
    source_event_id: str = ""
    evidence_step_ids: tuple[int, ...] = ()
    subject_key: str = ""
    recommended_action: str | None = None
    construction_strength: str | None = None
    evidence_fingerprint: str | None = None

    @property
    def emission_key(self) -> str:
        evidence_version = self.evidence_fingerprint or str(self.evidence_revision)
        return (
            f"{self.channel}:{self.target_tier}:{self.rule_id}:{self.issue_id}:"
            f"{evidence_version}"
        )


@dataclass(frozen=True)
class TriggerDecision:
    construct_hits: tuple[TriggerHit, ...] = ()
    retrieve_hits: tuple[TriggerHit, ...] = ()
    disabled_hits: tuple[TriggerHit, ...] = ()
    suppression_reasons: tuple[str, ...] = ()
    # Stable correlation key shared by gate, memory-operation and Action logs.
    decision_id: str = ""

    @property
    def no_action(self) -> bool:
        return not self.construct_hits and not self.retrieve_hits


@dataclass
class SessionTriggerState:
    session_id: str
    task_id: str
    current_step: int = 0
    lifecycle_stage: str = "running"
    constraints: dict[str, ConstraintRecord] = field(default_factory=dict)
    issues: dict[str, PendingIssue] = field(default_factory=dict)
    failure_history: dict[str, int] = field(default_factory=dict)
    verification_ledger: list[VerificationRecord] = field(default_factory=list)
    artifact_snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    source_ledger: dict[str, dict[str, Any]] = field(default_factory=dict)
    emission_ledger: set[str] = field(default_factory=set)
    post_evaluation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["emission_ledger"] = sorted(self.emission_ledger)
        for record in data["constraints"].values():
            record["required_attributes"] = sorted(record["required_attributes"])
            record["verified_attributes"] = sorted(record["verified_attributes"])
        for issue in data["issues"].values():
            issue["required_validation"] = sorted(issue["required_validation"])
        for record in data["verification_ledger"]:
            record["attributes"] = sorted(record["attributes"])
        return data
