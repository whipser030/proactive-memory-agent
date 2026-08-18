"""Correlate per-turn signals with persistent session issues."""

from __future__ import annotations

import hashlib

from .models import (
    ConstraintRecord,
    IssueLifecycle,
    PendingIssue,
    SessionTriggerState,
    StateTransition,
    TriggerContext,
    TriggerSignals,
    VerificationRecord,
)


def _stable_id(prefix: str, *parts: str) -> str:
    raw = "|".join(parts)
    return f"{prefix}-{hashlib.sha1(raw.encode()).hexdigest()[:12]}"


class EventCorrelator:
    def __init__(self, repeat_threshold: int = 2) -> None:
        self.repeat_threshold = repeat_threshold

    def update(
        self,
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
        confirmed_issue_types: frozenset[str] | None = None,
    ) -> list[StateTransition]:
        transitions: list[StateTransition] = []
        state.current_step = context.step
        state.lifecycle_stage = context.lifecycle_stage

        self._update_constraints(state, context, signals)
        self._update_artifacts(state, context)
        self._update_verifications(state, context, signals)
        self._update_failure_issue(state, context, signals, transitions)
        self._update_source_issue(
            state, context, signals, transitions, confirmed_issue_types
        )
        self._update_uncertainty_issue(
            state, context, signals, transitions, confirmed_issue_types
        )
        self._update_pending_verification_issue(
            state, context, signals, transitions, confirmed_issue_types
        )
        self._update_risk_issues(
            state, context, signals, transitions, confirmed_issue_types
        )
        self._resolve_issues(state, context, signals, transitions)

        if context.reward is not None or context.evaluator_feedback:
            state.post_evaluation = {
                "reward": context.reward,
                "feedback": context.evaluator_feedback,
                "step": context.step,
            }
        return transitions

    def _transition(
        self,
        issue: PendingIssue,
        target: IssueLifecycle,
        step: int,
        transitions: list[StateTransition],
    ) -> None:
        before = issue.lifecycle_state
        if before == target:
            return
        issue.lifecycle_state = target
        issue.last_updated_step = step
        if step not in issue.evidence_step_ids:
            issue.evidence_step_ids.append(step)
        issue.revision += 1
        transitions.append(
            StateTransition(
                issue_id=issue.issue_id,
                issue_type=issue.issue_type,
                before=before,
                after=target,
                revision=issue.revision,
            )
        )

    def _get_or_create(
        self,
        state: SessionTriggerState,
        issue_type: str,
        subject: str,
        step: int,
        evidence: tuple[str, ...],
        root_cause: str | None = None,
    ) -> tuple[PendingIssue, bool]:
        issue_id = _stable_id(issue_type, subject, root_cause or "")
        existing = state.issues.get(issue_id)
        if existing is not None:
            if existing.lifecycle_state in {IssueLifecycle.CLOSED, IssueLifecycle.VERIFIED_RESOLVED}:
                existing.lifecycle_state = IssueLifecycle.OBSERVED
                existing.revision += 1
            existing.last_updated_step = step
            if step not in existing.evidence_step_ids:
                existing.evidence_step_ids.append(step)
            for item in evidence:
                if item and item not in existing.evidence:
                    existing.evidence.append(item[:500])
                    existing.revision += 1
            existing.evidence[:] = existing.evidence[-12:]
            return existing, False
        issue = PendingIssue(
            issue_id=issue_id,
            issue_type=issue_type,
            subject_key=subject,
            lifecycle_state=IssueLifecycle.OBSERVED,
            opened_step=step,
            last_updated_step=step,
            evidence=[item[:500] for item in evidence if item][-12:],
            root_cause_key=root_cause,
            evidence_step_ids=[step],
        )
        state.issues[issue_id] = issue
        return issue, True

    def _update_constraints(
        self, state: SessionTriggerState, context: TriggerContext, signals: TriggerSignals
    ) -> None:
        if not (
            signals.has("contract_modal", "task")
            and signals.has("delivery_attr", "task")
        ):
            return
        cid = _stable_id("constraint", signals.subject_key, context.task_description)
        if cid in state.constraints:
            return
        attrs = set(signals.evidence("semantic_attr")) | set(
            signals.evidence("delivery_attr")
        )
        state.constraints[cid] = ConstraintRecord(
            constraint_id=cid,
            subject_key=signals.subject_key,
            text=context.task_description[:4000],
            required_attributes={item.lower() for item in attrs},
            opened_step=context.step,
        )

    @staticmethod
    def _update_artifacts(state: SessionTriggerState, context: TriggerContext) -> None:
        for index, artifact in enumerate(context.artifacts):
            key = str(
                artifact.get("path")
                or artifact.get("name")
                or artifact.get("artifact_id")
                or f"artifact-{index}"
            )
            previous = state.artifact_snapshots.get(key)
            snapshot = dict(artifact)
            snapshot["observed_step"] = context.step
            snapshot["version"] = int((previous or {}).get("version", 0)) + 1
            if previous and {
                k: v for k, v in previous.items() if k not in {"observed_step", "version"}
            } == artifact:
                snapshot["version"] = previous["version"]
            state.artifact_snapshots[key] = snapshot

    @staticmethod
    def _update_verifications(
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
    ) -> None:
        if not (
            signals.has("verify_action", "plan", "commands", "analysis")
            or signals.has("mechanical_verify", "observation", "analysis", "plan")
        ):
            return
        successful = (
            signals.has("success_marker", "observation")
            or signals.has("mechanical_verify", "observation")
        ) and not (
            (
                signals.has("error_marker", "observation")
                and not signals.has("error_absence", "observation")
            )
            or signals.nonzero_exit
        )
        attrs: set[str] = set()
        for scope in ("observation", "analysis", "plan", "commands"):
            attrs.update(
                item.lower()
                for item in signals.scoped_matches.get(scope, {}).get("semantic_attr", ())
            )
        action_text = " ".join(
            (context.analysis, context.plan, " ".join(context.commands))
        ).lower()
        if "render" in action_text or "渲染" in action_text:
            attrs.update({"visual", "layout", "视觉", "版式"})
        if any(token in action_text for token in ("parse", "read-back", "read back", "解析", "回读")):
            attrs.update({"schema", "content accuracy", "结构", "内容正确性"})
        if any(token in action_text for token in ("recalculate", "重算")):
            attrs.update({"formula", "calculation", "公式", "计算"})
        if any(token in action_text for token in ("source", "citation", "来源", "引用")):
            attrs.update({"source", "citation", "来源", "引用"})
        if any(token in action_text for token in ("page count", "pages", "页数")):
            attrs.update({"page count", "页数"})
        if signals.has("mechanical_verify"):
            attrs.add("mechanical")
        record = VerificationRecord(
            subject_key=signals.subject_key,
            attributes=attrs or {"unspecified"},
            step=context.step,
            successful=successful,
            evidence=signals.evidence("success_marker") + signals.evidence("verify_action"),
        )
        state.verification_ledger.append(record)
        state.verification_ledger[:] = state.verification_ledger[-64:]
        if successful:
            for constraint in state.constraints.values():
                matched = constraint.required_attributes & record.attributes
                if matched:
                    constraint.verified_attributes.update(matched)
                    constraint.revision += 1

    def _update_failure_issue(
        self,
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
        transitions: list[StateTransition],
    ) -> None:
        has_failure = (
            signals.has("error_marker", "observation")
            and not signals.has("error_absence", "observation")
        ) or signals.nonzero_exit
        if signals.has("strategy_switch", "analysis", "plan"):
            for issue in state.issues.values():
                if issue.issue_type == "failure" and issue.lifecycle_state in {
                    IssueLifecycle.PENDING_EVIDENCE,
                    IssueLifecycle.ACTIONABLE,
                }:
                    signature = signals.plan_signature or signals.command_signature
                    if signature and signature not in issue.attempted_strategy_signatures:
                        issue.attempted_strategy_signatures.append(signature)
                        issue.revision += 1
                    self._transition(
                        issue,
                        IssueLifecycle.REMEDIATION_IN_PROGRESS,
                        context.step,
                        transitions,
                    )
        if not has_failure or not signals.failure_fingerprint:
            return
        fp = signals.failure_fingerprint
        issue, _ = self._get_or_create(
            state,
            "failure",
            signals.subject_key,
            context.step,
            signals.evidence("error_marker") + signals.evidence("negative_state"),
            fp,
        )
        issue.failure_fingerprint = fp
        if issue.last_failure_counted_step != context.step:
            issue.failure_count += 1
            issue.last_failure_counted_step = context.step
            state.failure_history[fp] = state.failure_history.get(fp, 0) + 1
        signature = signals.command_signature
        if signature and signature not in issue.attempted_strategy_signatures:
            issue.attempted_strategy_signatures.append(signature)
        exact = signals.has("exact_failure", "observation")
        target = (
            IssueLifecycle.ACTIONABLE
            if exact or issue.failure_count >= self.repeat_threshold
            else IssueLifecycle.PENDING_EVIDENCE
        )
        if signals.has("strategy_switch", "analysis", "plan") and signals.has(
            "verify_action", "analysis", "plan"
        ):
            target = IssueLifecycle.REMEDIATION_IN_PROGRESS
        self._transition(issue, target, context.step, transitions)

    def _update_source_issue(
        self,
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
        transitions: list[StateTransition],
        confirmed_issue_types: frozenset[str] | None,
    ) -> None:
        risky_fallback_confirmed = (
            confirmed_issue_types is None
            or "source_blocked" in confirmed_issue_types
        )
        if not signals.has("source_block", "observation"):
            if (
                risky_fallback_confirmed
                and signals.has("unsafe_fallback", "analysis", "plan")
            ):
                for issue in state.issues.values():
                    if issue.issue_type == "source_blocked" and issue.lifecycle_state in {
                        IssueLifecycle.OBSERVED,
                        IssueLifecycle.PENDING_EVIDENCE,
                        IssueLifecycle.REMEDIATION_IN_PROGRESS,
                    }:
                        self._transition(
                            issue,
                            IssueLifecycle.ACTIONABLE,
                            context.step,
                            transitions,
                        )
            return
        issue, _ = self._get_or_create(
            state,
            "source_blocked",
            signals.subject_key,
            context.step,
            signals.evidence("source_block"),
        )
        target = (
            IssueLifecycle.ACTIONABLE
            if risky_fallback_confirmed
            and signals.has("unsafe_fallback", "analysis", "plan")
            else IssueLifecycle.PENDING_EVIDENCE
        )
        if signals.has("safe_source_recovery", "analysis", "plan"):
            target = IssueLifecycle.REMEDIATION_IN_PROGRESS
        self._transition(issue, target, context.step, transitions)

    def _update_uncertainty_issue(
        self,
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
        transitions: list[StateTransition],
        confirmed_issue_types: frozenset[str] | None,
    ) -> None:
        if (
            confirmed_issue_types is not None
            and "unresolved_boundary" not in confirmed_issue_types
        ):
            return
        if not signals.has("uncertainty", "task", "observation"):
            return
        issue, created = self._get_or_create(
            state,
            "unresolved_boundary",
            signals.subject_key,
            context.step,
            signals.evidence("uncertainty"),
        )
        persistent = not created and context.step > issue.opened_step
        future_use = signals.has("future_reuse", "analysis", "plan")
        target = IssueLifecycle.ACTIONABLE if persistent or future_use else IssueLifecycle.PENDING_EVIDENCE
        self._transition(issue, target, context.step, transitions)

    def _update_risk_issues(
        self,
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
        transitions: list[StateTransition],
        confirmed_issue_types: frozenset[str] | None,
    ) -> None:
        rules = []
        if signals.has("high_risk") and signals.has("certain_claim", "analysis", "plan", "observation"):
            rules.append("high_risk_claim")
        if signals.has("completion_intent", "analysis", "plan") and signals.has("mechanical_verify"):
            rules.append("acceptance_gap")
        if signals.has("mapping_drift", "observation", "evaluator"):
            rules.append("mapping_drift")
        for issue_type in rules:
            if (
                confirmed_issue_types is not None
                and issue_type not in confirmed_issue_types
            ):
                continue
            issue, _ = self._get_or_create(
                state,
                issue_type,
                signals.subject_key,
                context.step,
                signals.evidence("certain_claim")
                + signals.evidence("mechanical_verify")
                + signals.evidence("mapping_drift"),
            )
            self._transition(
                issue, IssueLifecycle.ACTIONABLE, context.step, transitions
            )

    def _update_pending_verification_issue(
        self,
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
        transitions: list[StateTransition],
        confirmed_issue_types: frozenset[str] | None,
    ) -> None:
        """Track an explicit doubt only when the agent also names a check."""
        if (
            confirmed_issue_types is not None
            and "pending_verification" not in confirmed_issue_types
        ):
            return
        if not (
            signals.has("speculation", "analysis", "plan")
            and signals.has("uncertainty", "analysis", "plan")
            and signals.has("verify_action", "analysis", "plan")
        ):
            return
        evidence = (
            signals.evidence("speculation")
            + signals.evidence("uncertainty")
            + signals.evidence("verify_action")
        )
        issue, _ = self._get_or_create(
            state,
            "pending_verification",
            signals.subject_key,
            context.step,
            evidence,
        )
        issue.required_validation.add("explicit_check")
        self._transition(
            issue, IssueLifecycle.ACTIONABLE, context.step, transitions
        )

    def _resolve_issues(
        self,
        state: SessionTriggerState,
        context: TriggerContext,
        signals: TriggerSignals,
        transitions: list[StateTransition],
    ) -> None:
        successful_validation = (
            signals.has("verify_action", "analysis", "plan", "commands")
            and signals.has("success_marker", "observation")
            and (
                not signals.has("error_marker", "observation")
                or signals.has("error_absence", "observation")
            )
            and not signals.nonzero_exit
        )
        if not successful_validation:
            return
        for issue in state.issues.values():
            if issue.issue_type not in {"failure", "pending_verification"}:
                continue
            if issue.subject_key not in {signals.subject_key, "task"}:
                continue
            if issue.lifecycle_state not in {
                IssueLifecycle.ACTIONABLE,
                IssueLifecycle.REMEDIATION_IN_PROGRESS,
            }:
                continue
            if issue.issue_type == "pending_verification":
                for item in (
                    signals.evidence("verify_action")
                    + signals.evidence("success_marker")
                    + signals.evidence("semantic_attr")
                ):
                    if item and item not in issue.evidence:
                        issue.evidence.append(item[:500])
                issue.evidence[:] = issue.evidence[-12:]
            self._transition(
                issue,
                IssueLifecycle.VERIFIED_RESOLVED,
                context.step,
                transitions,
            )
