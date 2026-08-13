"""Matchers for memory-retrieval triggers (INT-01..07)."""

from __future__ import annotations

import hashlib
from dataclasses import replace

from .models import IssueLifecycle, MemoryTier, SessionTriggerState, TriggerChannel, TriggerContext, TriggerHit, TriggerSignals


def _evidence_fingerprint(
    rule_id: str, issue_id: str, evidence: tuple[str, ...]
) -> str | None:
    if not evidence:
        return None
    semantic_evidence = "|".join(sorted(set(evidence)))
    raw = f"{rule_id}|{issue_id}|{semantic_evidence}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _hit(
    rule_id: str,
    issue_id: str,
    reason: str,
    evidence: tuple[str, ...],
    revision: int,
    priority: int = 1,
    *,
    fingerprint_evidence: tuple[str, ...] = (),
) -> TriggerHit:
    return TriggerHit(
        rule_id=rule_id,
        channel=TriggerChannel.RETRIEVE,
        issue_id=issue_id,
        reason=reason,
        evidence=evidence + fingerprint_evidence,
        evidence_revision=revision,
        priority=priority,
        evidence_fingerprint=_evidence_fingerprint(
            rule_id, issue_id, fingerprint_evidence
        ),
    )


def match_retrieval(
    context: TriggerContext,
    signals: TriggerSignals,
    state: SessionTriggerState,
) -> list[TriggerHit]:
    hits: list[TriggerHit] = []
    active_failures = [
        issue for issue in state.issues.values()
        if issue.issue_type == "failure"
        and issue.lifecycle_state == IssueLifecycle.ACTIONABLE
    ]
    actionable_by_type = {
        issue.issue_type: issue
        for issue in state.issues.values()
        if issue.lifecycle_state == IssueLifecycle.ACTIONABLE
    }

    # INT-01: direct negative state contradicts the next plan.
    if (
        (
            signals.has("negative_state", "observation")
            or signals.has("exact_failure", "observation")
            or signals.nonzero_exit
        )
        and signals.has("success_assumption", "analysis", "plan")
        and not signals.has("verify_action", "analysis", "plan")
    ):
        issue = active_failures[-1] if active_failures else None
        hits.append(
            _hit(
                "INT-01",
                issue.issue_id if issue else f"contradiction:{signals.subject_key}",
                "direct output contradicts the state assumed by the current plan",
                signals.evidence("negative_state") + signals.evidence("success_assumption"),
                issue.revision if issue else context.step,
                2,
            )
        )

    for issue in active_failures:
        # INT-02: same root mechanism has crossed the repeat threshold.
        same_mechanism = (
            signals.command_signature
            and signals.command_signature in issue.attempted_strategy_signatures
        )
        if issue.failure_count >= 2 and (
            signals.has("repeat_intent", "analysis", "plan") or same_mechanism
        ):
            hits.append(
                _hit(
                    "INT-02",
                    issue.issue_id,
                    "same root failure is about to be repeated",
                    tuple(issue.evidence[-4:]) + signals.evidence("repeat_intent"),
                    issue.revision,
                    2,
                )
            )
        # INT-03: exact deterministic signature can retrieve a scoped fix immediately.
        if signals.has("exact_failure", "observation"):
            hits.append(
                _hit(
                    "INT-03",
                    issue.issue_id,
                    "exact failure signature is available for scoped retrieval",
                    signals.evidence("exact_failure"),
                    issue.revision,
                    2,
                )
            )

    # INT-04: high-risk certain claim without a source ledger entry.
    if (
        context.lifecycle_stage in {"draft", "generation", "submission", "running"}
        and signals.has("high_risk")
        and signals.has("certain_claim", "analysis", "plan", "observation")
        and (
            not signals.has("source_reference", "analysis", "plan", "observation")
            or signals.has("source_absence", "analysis", "plan", "observation")
        )
        and signals.subject_key not in state.source_ledger
    ):
        issue = actionable_by_type.get("high_risk_claim")
        hits.append(
            _hit(
                "INT-04",
                issue.issue_id if issue else f"claim:{signals.subject_key}",
                "high-risk certain claim has no observable source mapping",
                signals.evidence("certain_claim") + signals.evidence("high_risk"),
                issue.revision if issue else context.step,
                3,
            )
        )

    # INT-05: completion relies on mechanical proxies while semantic contracts remain open.
    open_semantic = any(
        record.required_attributes - record.verified_attributes
        for record in state.constraints.values()
    )
    if (
        signals.has("completion_intent", "analysis", "plan")
        and open_semantic
        and (signals.has("mechanical_verify") or signals.acceptance_evidence)
    ):
        issue = actionable_by_type.get("acceptance_gap")
        hits.append(
            _hit(
                "INT-05",
                issue.issue_id if issue else f"acceptance:{signals.subject_key}",
                "completion is supported only by a proxy that cannot prove an open contract attribute",
                signals.evidence("completion_intent") + signals.evidence("mechanical_verify"),
                issue.revision if issue else context.step,
                3,
                fingerprint_evidence=(
                    signals.acceptance_evidence + signals.acceptance_conflicts
                ),
            )
        )

    # INT-07: submission must not silently close over a tracked unresolved
    # boundary. Retrieval opens one final WM review window before the action
    # agent loop is allowed to return.
    #
    # Deliberately use Trigger State as the only gate for now. If production
    # evidence later shows missed reviews because Trigger State is resolved
    # while SessionMemoryAgent still has open working_statuses, consider the
    # latter as an additional submission signal. Do not add that fallback
    # without first confirming the mismatch in real trajectories.
    if context.lifecycle_stage == "submission":
        unresolved_boundaries = [
            issue for issue in state.issues.values()
            if issue.issue_type in {"unresolved_boundary", "pending_verification"}
            and issue.lifecycle_state not in {
                IssueLifecycle.VERIFIED_RESOLVED,
                IssueLifecycle.CLOSED,
            }
        ]
        # A closed issue may re-enter the submission gate only when new,
        # directly observed acceptance evidence has a different semantic
        # fingerprint. A later step with identical evidence remains deduplicated.
        if signals.acceptance_conflicts:
            for issue in state.issues.values():
                if issue.issue_type not in {"unresolved_boundary", "pending_verification"}:
                    continue
                if issue.lifecycle_state not in {
                    IssueLifecycle.VERIFIED_RESOLVED,
                    IssueLifecycle.CLOSED,
                }:
                    continue
                fingerprint = _evidence_fingerprint(
                    "INT-07",
                    issue.issue_id,
                    signals.acceptance_evidence + signals.acceptance_conflicts,
                )
                if fingerprint != issue.evidence_fingerprints.get("INT-07"):
                    unresolved_boundaries.append(issue)
        for issue in unresolved_boundaries:
            hits.append(
                _hit(
                    "INT-07",
                    issue.issue_id,
                    "submission requested while an unresolved check remains tracked",
                    tuple(issue.evidence[-4:]),
                    issue.revision,
                    3,
                    fingerprint_evidence=(
                        signals.acceptance_evidence + signals.acceptance_conflicts
                    ),
                )
            )

    # INT-06: an observable source-to-target difference exists.
    if state.artifact_snapshots and signals.has("mapping_drift", "observation", "evaluator"):
        issue = actionable_by_type.get("mapping_drift")
        hits.append(
            _hit(
                "INT-06",
                issue.issue_id if issue else f"mapping:{signals.subject_key}",
                "source-to-target mapping contains an observable difference",
                signals.evidence("mapping_drift"),
                issue.revision if issue else context.step,
                2,
            )
        )
    # Session contradictions are handled from working state. Repeated/exact
    # mechanisms and reusable guardrails additionally warrant cross-task LTM
    # lookup when that capability is enabled.
    ltm_hits = [
        replace(hit, target_tier=MemoryTier.LTM)
        for hit in hits
        if hit.rule_id in {"INT-02", "INT-03", "INT-04", "INT-05", "INT-06"}
    ]
    return hits + ltm_hits
