"""No-action explanations and channel-level exclusions."""

from __future__ import annotations

from .models import IssueLifecycle, SessionTriggerState, TriggerContext, TriggerSignals


def suppression_reasons(
    context: TriggerContext,
    signals: TriggerSignals,
    state: SessionTriggerState,
) -> list[str]:
    reasons: list[str] = []
    has_open_constraint = any(
        record.required_attributes - record.verified_attributes
        for record in state.constraints.values()
    )
    if (
        signals.has("forward_progress", "analysis", "plan")
        and (
            not signals.has("error_marker", "observation")
            or signals.has("error_absence", "observation")
        )
        and not has_open_constraint
        and signals.has("verify_action", "analysis", "plan")
    ):
        reasons.append("healthy_progress")

    if signals.has("verify_action", "analysis", "plan", "commands"):
        if any(
            issue.lifecycle_state == IssueLifecycle.REMEDIATION_IN_PROGRESS
            for issue in state.issues.values()
        ):
            reasons.append("correct_probe_in_progress")

    if any(
        issue.lifecycle_state == IssueLifecycle.VERIFIED_RESOLVED
        for issue in state.issues.values()
    ):
        reasons.append("issue_verified_resolved")

    if (
        signals.has("speculation", "analysis", "plan")
        or any(
            issue.lifecycle_state == IssueLifecycle.PENDING_EVIDENCE
            for issue in state.issues.values()
        )
    ) and not (signals.has("high_risk") and signals.has("certain_claim")):
        reasons.append("insufficient_evidence")

    if (
        signals.has("ephemeral")
        and not (
            signals.has("contract_modal", "task")
            and signals.has("delivery_attr", "task")
        )
    ):
        reasons.append("ephemeral_context_only")

    if (
        signals.has("source_block", "observation")
        and not signals.has("unsafe_fallback", "analysis", "plan")
        and not signals.has("certain_claim", "analysis", "plan")
    ):
        reasons.append("source_block_only")

    if (
        signals.has("scoped_context")
        and signals.has("error_marker", "observation")
        and not signals.has("concrete_value")
        and (
            not signals.failure_fingerprint
            or state.failure_history.get(signals.failure_fingerprint, 0) <= 1
        )
    ):
        reasons.append("unscoped_single_case")
    return reasons
