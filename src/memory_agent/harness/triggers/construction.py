"""Matchers for memory-construction triggers (MEM-001..006)."""

from __future__ import annotations

import hashlib
from dataclasses import replace

from .models import (
    IssueLifecycle,
    MemoryTier,
    SessionTriggerState,
    StateTransition,
    TriggerChannel,
    TriggerContext,
    TriggerHit,
    TriggerSignals,
)


def _hit(
    rule_id: str,
    issue_id: str,
    reason: str,
    evidence: tuple[str, ...],
    revision: int,
    priority: int = 1,
) -> TriggerHit:
    return TriggerHit(
        rule_id=rule_id,
        channel=TriggerChannel.CONSTRUCT,
        issue_id=issue_id,
        reason=reason,
        evidence=evidence,
        evidence_revision=revision,
        priority=priority,
    )


def _evidence_revision(*evidence: str) -> int:
    digest = hashlib.sha1("|".join(evidence).encode()).hexdigest()[:8]
    return int(digest, 16)


def match_construction(
    context: TriggerContext,
    signals: TriggerSignals,
    state: SessionTriggerState,
    transitions: tuple[StateTransition, ...],
) -> list[TriggerHit]:
    hits: list[TriggerHit] = []

    # MEM-001: authoritative, concrete task contract.
    if (
        context.step == 1
        and signals.has("contract_modal", "task")
        and signals.has("delivery_attr", "task")
        and (
            signals.has("concrete_value", "task")
            or any(token in context.task_description.lower() for token in ("must not", "do not", "不得"))
        )
    ):
        for record in state.constraints.values():
            hits.append(
                _hit(
                    "MEM-001",
                    record.constraint_id,
                    "authoritative cross-step task contract observed",
                    signals.evidence("contract_modal") + signals.evidence("delivery_attr"),
                    record.revision,
                    2,
                )
            )

    # MEM-002: direct confirmed fact with an observable future dependency.
    if (
        signals.has("fact_confirmation", "observation")
        and signals.has("future_reuse", "analysis", "plan", "task")
        and not (
            signals.has("mechanical_verify", "observation")
            and not signals.has("semantic_attr", "observation", "task")
        )
    ):
        evidence = signals.evidence("fact_confirmation") + signals.evidence("future_reuse")
        hits.append(
            _hit(
                "MEM-002",
                f"fact:{signals.subject_key}",
                "verified fact has an explicit downstream dependency",
                evidence,
                _evidence_revision(*evidence),
            )
        )

    # MEM-003: failure -> strategy change -> matched validation success.
    resolved_ids = {
        transition.issue_id: transition
        for transition in transitions
        if transition.issue_type == "failure"
        and transition.after == IssueLifecycle.VERIFIED_RESOLVED
    }
    for issue_id, transition in resolved_ids.items():
        issue = state.issues[issue_id]
        if issue.failure_count and len(issue.attempted_strategy_signatures) >= 2:
            hits.append(
                _hit(
                    "MEM-003",
                    issue_id,
                    "a failed strategy was replaced and the recovery was directly verified",
                    tuple(issue.evidence[-4:]) + signals.evidence("success_marker"),
                    transition.revision,
                    2,
                )
            )

    # MEM-007 close: a tracked check is closed only by a later explicit
    # verification action with observable success, never by injection itself.
    resolved_pending = {
        transition.issue_id: transition
        for transition in transitions
        if transition.issue_type == "pending_verification"
        and transition.after == IssueLifecycle.VERIFIED_RESOLVED
    }
    for issue_id, transition in resolved_pending.items():
        issue = state.issues[issue_id]
        hits.append(
            _hit(
                "MEM-007",
                issue_id,
                "the tracked check was explicitly verified and should be marked resolved",
                tuple(issue.evidence[-6:]),
                transition.revision,
                2,
            )
        )

    # MEM-004: reward/evaluator exposes a validation-proxy mismatch.
    mechanical_history = any(
        "mechanical" in record.attributes for record in state.verification_ledger
    )
    constraint_subjects = {
        record.subject_key for record in state.constraints.values()
    }
    semantic_success = any(
        record.successful
        and record.attributes - {"mechanical", "unspecified"}
        and (not constraint_subjects or record.subject_key in constraint_subjects)
        for record in state.verification_ledger
    )
    evaluation_failed = context.evaluation_passed is False or (
        context.reward is not None and context.reward <= 0
    )
    if (
        context.lifecycle_stage == "post_evaluation"
        and (evaluation_failed or signals.has("evaluation_defect", "evaluator"))
        and signals.has("semantic_attr", "evaluator", "task")
        and mechanical_history
        and not semantic_success
    ):
        hits.append(
            _hit(
                "MEM-004",
                f"evaluation:{context.task_id}",
                "post-task defect shows that mechanical validation did not prove the required attribute",
                signals.evidence("evaluation_defect") + signals.evidence("semantic_attr"),
                context.step,
                3,
            )
        )

    for issue in state.issues.values():
        if issue.lifecycle_state != IssueLifecycle.ACTIONABLE:
            continue
        if issue.issue_type == "pending_verification":
            hits.append(
                _hit(
                    "MEM-007",
                    issue.issue_id,
                    "the agent explicitly identified a concrete check that remains unverified",
                    tuple(issue.evidence[-6:]),
                    issue.revision,
                    3,
                )
            )
        elif issue.issue_type == "source_blocked" and signals.has(
            "unsafe_fallback", "analysis", "plan"
        ):
            hits.append(
                _hit(
                    "MEM-005",
                    issue.issue_id,
                    "source blocking led to an unsafe unverified fallback",
                    tuple(issue.evidence[-4:]) + signals.evidence("unsafe_fallback"),
                    issue.revision,
                    3,
                )
            )
        elif issue.issue_type == "unresolved_boundary":
            if signals.has("delivery_attr", "task", "observation") or signals.has("high_risk"):
                hits.append(
                    _hit(
                        "MEM-006",
                        issue.issue_id,
                        "authoritative ambiguity persists and affects a later decision",
                        tuple(issue.evidence[-4:]),
                        issue.revision,
                        2,
                    )
                )
    # Closed-loop recovery and guardrail evidence has both immediate session
    # value and enough causal evidence to create an independently abstracted
    # LTM candidate. The two hits are linked later by one source event.
    ltm_candidates = [
        replace(hit, target_tier=MemoryTier.LTM)
        for hit in hits
        if hit.rule_id in {"MEM-003", "MEM-005"}
    ]
    # Reward correction is a global, post-evaluation construction chain. It
    # must not be downgraded to a session note.
    hits = [
        replace(hit, target_tier=MemoryTier.LTM)
        if hit.rule_id == "MEM-004" else hit
        for hit in hits
    ]
    return hits + ltm_candidates
