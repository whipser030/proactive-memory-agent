"""Deterministic orchestration of signals, state and trigger rules."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from dataclasses import replace
from typing import Any

from .construction import match_construction
from .issue_candidates import build_issue_candidates
from .issue_classifier import IssueClassifier
from .models import (
    IssueLifecycle,
    MemoryTier,
    StateTransition,
    TriggerContext,
    TriggerDecision,
    TriggerHit,
)
from .patterns import PatternRegistry
from .retrieval import match_retrieval
from .signals import SignalExtractor
from .state import TriggerStateManager
from .suppression import suppression_reasons


class TriggerEngine:
    def __init__(
        self,
        session_id: str,
        task_id: str,
        *,
        repeat_failure_threshold: int = 2,
        ephemeral_issue_ttl_steps: int = 2,
        max_open_issues: int = 128,
        pattern_overrides: dict[str, str] | None = None,
        pattern_additions: dict[str, list[str]] | None = None,
        log_decisions: bool = True,
        session_memory_enabled: bool = True,
        ltm_enabled: bool = True,
        issue_classifier: IssueClassifier | None = None,
    ) -> None:
        registry = PatternRegistry(pattern_overrides, pattern_additions)
        self.extractor = SignalExtractor(registry)
        self.state_manager = TriggerStateManager(
            session_id,
            task_id,
            repeat_threshold=repeat_failure_threshold,
            ephemeral_ttl_steps=ephemeral_issue_ttl_steps,
            max_open_issues=max_open_issues,
        )
        self.log_decisions = log_decisions
        self.session_memory_enabled = session_memory_enabled
        self.ltm_enabled = ltm_enabled
        self.issue_classifier = issue_classifier
        self.last_classifier_metrics: dict[str, Any] = {}
        self.classifier_metrics: dict[str, Any] = {
            "calls": 0,
            "confirmed": 0,
            "rejected": 0,
            "errors": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "cache_tokens": 0,
            "cost_usd": 0.0,
            "latency_sec": 0.0,
        }
        self._assessment_cache: dict[str, Any] = {}
        self.decision_log: list[dict[str, Any]] = []
        self._evaluation_sequence = 0

    @property
    def state(self):
        return self.state_manager.state

    def evaluate(self, context: TriggerContext) -> TriggerDecision:
        """Legacy deterministic evaluation retained for unit compatibility."""
        signals = self.extractor.extract(context)
        transitions = list(self.state_manager.update(context, signals))
        return self._finish_evaluation(context, signals, transitions)

    async def evaluate_async(self, context: TriggerContext) -> TriggerDecision:
        """Production path: semantically confirm disputed issues before mutation."""
        signals = self.extractor.extract(context)
        candidates = build_issue_candidates(context, signals)
        assessments = ()
        classifier_error = None
        self.last_classifier_metrics = {}
        if candidates:
            fresh_by_id = {}
            uncached = tuple(
                item for item in candidates
                if item.evidence_fingerprint not in self._assessment_cache
            )
            if uncached and self.issue_classifier is None:
                classifier_error = "issue classifier is not configured"
            elif uncached:
                result = await self.issue_classifier.classify(uncached)
                fresh_by_id = {
                    item.candidate_id: item for item in result.assessments
                }
                classifier_error = result.error
                self.last_classifier_metrics = dict(result.metrics)
                self.classifier_metrics["calls"] += result.metrics.get(
                    "model_call_count", 0
                )
                self.classifier_metrics["confirmed"] += sum(
                    item.confirmed for item in result.assessments
                )
                self.classifier_metrics["rejected"] += sum(
                    not item.confirmed for item in result.assessments
                )
                self.classifier_metrics["errors"] += bool(result.error)
                for name in (
                    "prompt_tokens",
                    "completion_tokens",
                    "reasoning_tokens",
                    "cache_tokens",
                    "cost_usd",
                    "latency_sec",
                ):
                    self.classifier_metrics[name] += result.metrics.get(name, 0)
                if not result.error:
                    for candidate in uncached:
                        self._assessment_cache[candidate.evidence_fingerprint] = (
                            fresh_by_id[candidate.candidate_id]
                        )
            assessments = tuple(
                self._assessment_cache.get(
                    item.evidence_fingerprint,
                    fresh_by_id.get(item.candidate_id),
                )
                for item in candidates
                if (
                    item.evidence_fingerprint in self._assessment_cache
                    or item.candidate_id in fresh_by_id
                )
            )
        confirmed_types = frozenset(
            item.confirmed_type
            for item in assessments
            if item.confirmed and item.confirmed_type
        )
        transitions = list(self.state_manager.update(
            context,
            signals,
            confirmed_issue_types=confirmed_types,
        ))
        return self._finish_evaluation(
            context,
            signals,
            transitions,
            issue_candidates=candidates,
            issue_assessments=assessments,
            issue_classifier_error=classifier_error,
        )

    def _finish_evaluation(
        self,
        context: TriggerContext,
        signals,
        transitions: list[StateTransition],
        *,
        issue_candidates=(),
        issue_assessments=(),
        issue_classifier_error: str | None = None,
    ) -> TriggerDecision:
        self._evaluation_sequence += 1
        decision_id = (
            f"{context.session_id}:{context.task_id}:"
            f"{context.step}:{self._evaluation_sequence}"
        )
        construct = match_construction(context, signals, self.state, transitions)
        retrieve = match_retrieval(context, signals, self.state)
        candidate_construct = list(construct)
        candidate_retrieve = list(retrieve)
        reasons = suppression_reasons(context, signals, self.state)

        construct, retrieve, suppressed = self._apply_suppression(
            construct, retrieve, reasons
        )
        construct = self._attach_source_identity(
            construct, context, signals.subject_key
        )
        retrieve = self._attach_source_identity(
            retrieve, context, signals.subject_key
        )
        construct, disabled_construct = self._apply_capability_switches(construct)
        retrieve, disabled_retrieve = self._apply_capability_switches(retrieve)
        transitions.extend(self._record_evidence_fingerprints(retrieve, context.step))
        disabled = disabled_construct + disabled_retrieve
        for tier in dict.fromkeys(hit.target_tier for hit in disabled):
            reasons.append(f"disabled:{tier.value}")
        construct, deduplicated_construct = self._new_hits(construct)
        retrieve, deduplicated_retrieve = self._new_hits(retrieve)
        deduplicated = deduplicated_construct + deduplicated_retrieve
        decision = TriggerDecision(
            decision_id=decision_id,
            construct_hits=tuple(sorted(construct, key=lambda hit: -hit.priority)),
            retrieve_hits=tuple(sorted(retrieve, key=lambda hit: -hit.priority)),
            disabled_hits=tuple(sorted(disabled, key=lambda hit: -hit.priority)),
            suppression_reasons=tuple(dict.fromkeys(reasons)),
        )
        if self.log_decisions:
            blocked = bool(suppressed or disabled or deduplicated)
            blocked_categories = sum(
                bool(items) for items in (suppressed, disabled, deduplicated)
            )
            emitted = bool(decision.construct_hits or decision.retrieve_hits)
            if (emitted and blocked) or blocked_categories > 1:
                gate_outcome = "mixed"
            elif emitted:
                gate_outcome = "emitted"
            elif deduplicated:
                gate_outcome = "deduplicated"
            elif disabled:
                gate_outcome = "disabled"
            elif suppressed:
                gate_outcome = "suppressed"
            else:
                gate_outcome = "no_match"
            self.decision_log.append(
                self._audit_record(
                    decision_id=decision_id,
                    context=context,
                    signals=signals,
                    transitions=transitions,
                    candidate_hits=candidate_construct + candidate_retrieve,
                    suppressed_hits=suppressed,
                    disabled_hits=disabled,
                    deduplicated_hits=deduplicated,
                    decision=decision,
                    gate_outcome=gate_outcome,
                    issue_candidates=issue_candidates,
                    issue_assessments=issue_assessments,
                    issue_classifier_error=issue_classifier_error,
                    issue_classifier_metrics=self.last_classifier_metrics,
                )
            )
        return decision

    @staticmethod
    def _bounded_evidence(values: tuple[str, ...]) -> list[str]:
        """Keep audit evidence useful without duplicating full trajectories."""
        return [value[:240] for value in values[:3]]

    @classmethod
    def _hit_to_dict(cls, hit: TriggerHit) -> dict[str, Any]:
        return {
            "rule_id": hit.rule_id,
            "channel": hit.channel.value,
            "tier": hit.target_tier.value,
            "issue_id": hit.issue_id,
            "reason": hit.reason,
            "evidence": cls._bounded_evidence(hit.evidence),
            "evidence_revision": hit.evidence_revision,
            "evidence_fingerprint": hit.evidence_fingerprint,
            "priority": hit.priority,
            "source_event_id": hit.source_event_id,
            "source_step_id": hit.source_step_id,
            "evidence_step_ids": list(hit.evidence_step_ids),
            "subject_key": hit.subject_key,
            "recommended_action": hit.recommended_action,
            "construction_strength": hit.construction_strength,
        }

    @classmethod
    def _audit_record(
        cls,
        *,
        decision_id: str,
        context: TriggerContext,
        signals,
        transitions,
        candidate_hits: list[TriggerHit],
        suppressed_hits: list[dict[str, Any]],
        disabled_hits: list[TriggerHit],
        deduplicated_hits: list[dict[str, Any]],
        decision: TriggerDecision,
        gate_outcome: str,
        issue_candidates=(),
        issue_assessments=(),
        issue_classifier_error: str | None = None,
        issue_classifier_metrics: dict | None = None,
    ) -> dict[str, Any]:
        matched_signals = {
            name: cls._bounded_evidence(evidence)
            for name, evidence in signals.matches.items()
            if evidence
        }
        scoped_matches = {
            scope: {
                name: cls._bounded_evidence(evidence)
                for name, evidence in matches.items()
                if evidence
            }
            for scope, matches in signals.scoped_matches.items()
            if any(matches.values())
        }
        emitted_hits = list(decision.construct_hits) + list(decision.retrieve_hits)
        return {
            "event_type": "trigger_evaluation",
            "decision_id": decision_id,
            "timestamp": datetime.now(UTC).isoformat(),
            "session_id": context.session_id,
            "task_id": context.task_id,
            "step": context.step,
            "stage": context.lifecycle_stage,
            "input": {
                "task_description_length": len(context.task_description),
                "observation_length": len(context.observation),
                "analysis_length": len(context.analysis),
                "plan_length": len(context.plan),
                "evaluator_feedback_length": len(context.evaluator_feedback),
                "command_count": len(context.commands),
                "artifact_count": len(context.artifacts),
                "reward": context.reward,
                "evaluation_passed": context.evaluation_passed,
                "task_description_sha256": hashlib.sha256(
                    context.task_description.encode("utf-8")
                ).hexdigest(),
                "observation_sha256": hashlib.sha256(
                    context.observation.encode("utf-8")
                ).hexdigest(),
                "analysis_sha256": hashlib.sha256(
                    context.analysis.encode("utf-8")
                ).hexdigest(),
                "plan_sha256": hashlib.sha256(
                    context.plan.encode("utf-8")
                ).hexdigest(),
                "evaluator_feedback_sha256": hashlib.sha256(
                    context.evaluator_feedback.encode("utf-8")
                ).hexdigest(),
            },
            "signal_summary": {
                "failure_fingerprint": signals.failure_fingerprint,
                "command_signature": signals.command_signature,
                "plan_signature": signals.plan_signature,
                "subject_key": signals.subject_key,
                "nonzero_exit": signals.nonzero_exit,
            },
            "matched_signals": matched_signals,
            "scoped_matches": scoped_matches,
            "issue_candidates": [item.to_dict() for item in issue_candidates],
            "issue_assessments": [item.to_dict() for item in issue_assessments],
            "issue_classifier_error": issue_classifier_error,
            "issue_classifier_metrics": dict(issue_classifier_metrics or {}),
            "state_transitions": [
                {
                    "issue_id": transition.issue_id,
                    "issue_type": transition.issue_type,
                    "before": transition.before.value if transition.before else None,
                    "after": transition.after.value,
                    "revision": transition.revision,
                }
                for transition in transitions
            ],
            "candidate_hits": [cls._hit_to_dict(hit) for hit in candidate_hits],
            "suppressed_hits": suppressed_hits,
            "disabled_hits": [cls._hit_to_dict(hit) for hit in disabled_hits],
            "deduplicated_hits": deduplicated_hits,
            "emitted_hits": [cls._hit_to_dict(hit) for hit in emitted_hits],
            # Compatibility fields retained for existing analysis scripts.
            "construct": [hit.rule_id for hit in decision.construct_hits],
            "retrieve": [hit.rule_id for hit in decision.retrieve_hits],
            "disabled": [
                {"rule_id": hit.rule_id, "tier": hit.target_tier.value}
                for hit in decision.disabled_hits
            ],
            "suppression": list(decision.suppression_reasons),
            "no_action": decision.no_action,
            "gate_outcome": gate_outcome,
        }

    def _attach_source_identity(
        self,
        hits: list[TriggerHit],
        context: TriggerContext,
        observed_subject_key: str,
    ) -> list[TriggerHit]:
        enriched: list[TriggerHit] = []
        for hit in hits:
            issue = self.state.issues.get(hit.issue_id)
            source_step = issue.opened_step if issue is not None else context.step
            evidence_steps = (
                tuple(issue.evidence_step_ids)
                if issue is not None and issue.evidence_step_ids
                else (context.step,)
            )
            if hit.rule_id == "MEM-004":
                proxy_steps = [
                    record.step
                    for record in self.state.verification_ledger
                    if "mechanical" in record.attributes
                ]
                if proxy_steps:
                    source_step = proxy_steps[-1]
                    evidence_steps = (source_step, context.step)
            if context.step not in evidence_steps:
                evidence_steps += (context.step,)
            source_event_id = (
                f"{context.session_id}:{context.task_id}:"
                f"{source_step}:{hit.rule_id}"
            )
            recommended_actions = {
                "MEM-001": "save_knowledge",
                "MEM-002": "save_knowledge",
                "MEM-003": "save_procedural",
                "MEM-004": "save_procedural",
                "MEM-005": "save_procedural",
                # MEM-006 means an authoritative boundary still persists. It is
                # a candidate open status, never a completed knowledge claim.
                "MEM-006": "update_status",
                "MEM-007": "update_status",
            }
            enriched.append(
                replace(
                    hit,
                    source_session_id=context.session_id,
                    source_task_id=context.task_id,
                    source_step_id=source_step,
                    source_event_id=source_event_id,
                    evidence_step_ids=evidence_steps,
                    subject_key=(
                        issue.subject_key if issue is not None
                        else observed_subject_key
                    ),
                    recommended_action=recommended_actions.get(hit.rule_id),
                    construction_strength=(
                        "high"
                        if hit.rule_id == "MEM-007"
                        and "remains unverified" in hit.reason
                        else None
                    ),
                )
            )
        return enriched

    def _apply_capability_switches(
        self, hits: list[TriggerHit]
    ) -> tuple[list[TriggerHit], list[TriggerHit]]:
        enabled: list[TriggerHit] = []
        disabled: list[TriggerHit] = []
        for hit in hits:
            tier_enabled = (
                self.session_memory_enabled
                if hit.target_tier == MemoryTier.WORKING
                else self.ltm_enabled
            )
            (enabled if tier_enabled else disabled).append(hit)
        return enabled, disabled

    def _record_evidence_fingerprints(
        self, hits: list[TriggerHit], step: int
    ) -> list[StateTransition]:
        """Persist INT-05/07 evidence identity and reopen on new direct proof."""
        transitions: list[StateTransition] = []
        seen: set[tuple[str, str]] = set()
        for hit in hits:
            if hit.rule_id not in {"INT-05", "INT-07"} or not hit.evidence_fingerprint:
                continue
            marker = (hit.rule_id, hit.issue_id)
            if marker in seen:
                continue
            seen.add(marker)
            issue = self.state.issues.get(hit.issue_id)
            if issue is None:
                continue
            previous = issue.evidence_fingerprints.get(hit.rule_id)
            issue.evidence_fingerprints[hit.rule_id] = hit.evidence_fingerprint
            if previous == hit.evidence_fingerprint:
                continue
            if issue.lifecycle_state in {
                IssueLifecycle.VERIFIED_RESOLVED,
                IssueLifecycle.CLOSED,
            }:
                before = issue.lifecycle_state
                issue.lifecycle_state = IssueLifecycle.ACTIONABLE
                issue.last_updated_step = step
                if step not in issue.evidence_step_ids:
                    issue.evidence_step_ids.append(step)
                issue.revision += 1
                transitions.append(
                    StateTransition(
                        issue_id=issue.issue_id,
                        issue_type=issue.issue_type,
                        before=before,
                        after=IssueLifecycle.ACTIONABLE,
                        revision=issue.revision,
                    )
                )
        return transitions

    def _new_hits(
        self, hits: list[TriggerHit]
    ) -> tuple[list[TriggerHit], list[dict[str, Any]]]:
        emitted: list[TriggerHit] = []
        deduplicated: list[dict[str, Any]] = []
        artifact_version = max(
            (
                int(snapshot.get("version", 0))
                for snapshot in self.state.artifact_snapshots.values()
            ),
            default=0,
        )
        for hit in hits:
            # Semantic evidence already represents the relevant artifact fact.
            # Appending a generic artifact version would re-emit unchanged proof
            # after unrelated file mutations and defeat fingerprint deduplication.
            emission_key = f"{hit.emission_key}:{self.state.lifecycle_stage}"
            if not hit.evidence_fingerprint:
                emission_key = f"{emission_key}:{artifact_version}"
            if emission_key in self.state.emission_ledger:
                deduplicated.append(
                    {
                        "hit": self._hit_to_dict(hit),
                        "emission_key": emission_key,
                    }
                )
                continue
            self.state.emission_ledger.add(emission_key)
            emitted.append(hit)
        return emitted, deduplicated

    def _apply_suppression(
        self,
        construct: list[TriggerHit],
        retrieve: list[TriggerHit],
        reasons: list[str],
    ) -> tuple[list[TriggerHit], list[TriggerHit], list[dict[str, Any]]]:
        """Apply issue-specific gates while preserving direct P0 evidence."""
        reason_set = set(reasons)
        suppressed_reasons: dict[str, list[str]] = {}
        suppressed_hits: dict[str, TriggerHit] = {}

        def suppress(hit: TriggerHit, reason: str) -> None:
            suppressed_reasons.setdefault(hit.emission_key, []).append(reason)
            suppressed_hits[hit.emission_key] = hit

        if "correct_probe_in_progress" in reason_set:
            remediation_ids = {
                issue.issue_id
                for issue in self.state.issues.values()
                if issue.lifecycle_state.value == "remediation_in_progress"
            }
            kept = []
            for hit in retrieve:
                if hit.issue_id in remediation_ids:
                    suppress(hit, "correct_probe_in_progress")
                else:
                    kept.append(hit)
            retrieve = kept
        if "source_block_only" in reason_set:
            source_ids = {
                issue.issue_id
                for issue in self.state.issues.values()
                if issue.issue_type == "source_blocked"
            }
            kept = []
            for hit in retrieve:
                if hit.issue_id in source_ids or hit.rule_id == "INT-03":
                    suppress(hit, "source_block_only")
                else:
                    kept.append(hit)
            retrieve = kept
        if "insufficient_evidence" in reason_set:
            kept_construct = []
            for hit in construct:
                if hit.priority < 2:
                    suppress(hit, "insufficient_evidence")
                else:
                    kept_construct.append(hit)
            construct = kept_construct
            kept_retrieve = []
            for hit in retrieve:
                if hit.priority < 2:
                    suppress(hit, "insufficient_evidence")
                else:
                    kept_retrieve.append(hit)
            retrieve = kept_retrieve

        suppressed = [
            {
                "hit": self._hit_to_dict(suppressed_hits[key]),
                "reasons": list(dict.fromkeys(values)),
            }
            for key, values in suppressed_reasons.items()
        ]
        return construct, retrieve, suppressed

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state.to_dict(),
            "decisions": list(self.decision_log),
            "issue_classifier_metrics": dict(self.classifier_metrics),
        }

    def close(self) -> None:
        self.state_manager.close()
