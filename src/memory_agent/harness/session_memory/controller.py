"""Working-memory orchestration for the deterministic trigger path."""

from __future__ import annotations

from ..triggers.models import MemoryTier, TriggerDecision, TriggerHit
from .agent import SessionMemoryAgent
from .models import SessionMemoryResult, TriggerObservation
from .prompts import (
    RETRIEVAL_FAMILY_ORDER,
    TRIGGER_FAMILY_ORDER,
    retrieval_family_for_rule,
    trigger_family_for_rule,
)


class SessionRoutingError(RuntimeError):
    """Raised when trigger mode is invoked without a routable decision."""


class SessionMemoryController:
    def __init__(self, agent: SessionMemoryAgent) -> None:
        self.agent = agent
        self.metrics = {
            "construction_triggers": 0,
            "retrieval_triggers": 0,
            "maintenance_calls": 0,
            "retrieval_calls": 0,
            "phase2_family_selections": 0,
            "phase2_family_no_interventions": 0,
            "operations": 0,
            "injections": 0,
            "no_interventions": 0,
            "empty_maintenance_result": 0,
            "routing_errors": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "cache_tokens": 0,
            "cost_usd": 0.0,
            "latency_sec": 0.0,
            "errors": 0,
        }

    def reset(self) -> None:
        self.agent.clear_session()

    def _related_entries(self, hit: TriggerHit) -> tuple[tuple[str, ...], tuple[str, ...]]:
        related: list[str] = []
        reasons: list[str] = []
        selected_memory = self.agent.memory
        if hit.target_tier == MemoryTier.LTM:
            selected_memory = getattr(self.agent, "ltm_memory", None)
            if selected_memory is None:
                return (), ()
        entries = [
            ("knowledge", entry) for entry in selected_memory.knowledge
        ] + [
            ("procedural", entry) for entry in selected_memory.procedural
        ]
        status_metadata = (
            selected_memory.status_metadata
            if hit.target_tier == MemoryTier.WORKING else {}
        )
        for memory_type, entry in entries:
            metadata = entry.metadata
            same_source = bool(
                hit.source_event_id
                and metadata.get("source_event_id") == hit.source_event_id
                and hit.recommended_action == f"save_{memory_type}"
            )
            same_issue = bool(
                hit.issue_id and hit.issue_id in metadata.get("issue_ids", [])
            )
            same_subject = bool(
                hit.subject_key
                and hit.subject_key in metadata.get("subject_keys", [])
            )
            if not (same_source or same_issue or same_subject):
                continue
            related.append(entry.id)
            if same_source:
                reasons.append("same_source_revision_or_duplicate")
            if same_subject and not same_source:
                reasons.append("new_evidence_may_supersede_subject_entry")
            if hit.rule_id == "MEM-003" and same_issue:
                reasons.append("issue_verified_resolved")
        if hit.issue_id and hit.issue_id in status_metadata.get("issue_ids", []):
            if hit.rule_id == "MEM-003":
                reasons.append("resolved_or_superseded_status")
            else:
                reasons.append("unresolved_status_requires_tracking")
        return tuple(dict.fromkeys(related)), tuple(dict.fromkeys(reasons))

    def _observation(self, hit: TriggerHit) -> TriggerObservation:
        related_ids, maintenance_reasons = self._related_entries(hit)
        return TriggerObservation(
            rule_id=hit.rule_id,
            channel=hit.channel.value,
            recommended_action=hit.recommended_action,
            reason=hit.reason,
            evidence=hit.evidence,
            issue_id=hit.issue_id,
            subject_key=hit.subject_key,
            source_event_id=hit.source_event_id,
            source_step_id=hit.source_step_id,
            evidence_step_ids=hit.evidence_step_ids,
            target_tier=hit.target_tier.value,
            construction_strength=hit.construction_strength,
            related_memory_ids=related_ids,
            maintenance_reasons=maintenance_reasons,
        )

    @staticmethod
    def _metadata(
        observations: list[TriggerObservation],
        step_count: int,
        current_plan: str,
        construction_mode: str | None = None,
        decision_id: str = "",
    ) -> dict:
        source_ids = list(dict.fromkeys(
            item.source_event_id for item in observations if item.source_event_id
        ))
        source_steps = list(dict.fromkeys(
            item.source_step_id for item in observations if item.source_step_id
        ))
        target_tiers = [
            tier.value for tier in (MemoryTier.WORKING, MemoryTier.LTM)
            if any(item.target_tier == tier.value for item in observations)
        ]
        metadata = {
            "memory_tier": (
                "dual" if len(target_tiers) > 1 else target_tiers[0]
            ),
            "target_tiers": target_tiers,
            "trigger_step_id": step_count,
            "source_event_id": source_ids[0] if len(source_ids) == 1 else None,
            "source_event_ids": source_ids,
            "source_step_id": source_steps[0] if len(source_steps) == 1 else step_count,
            "source_step_ids": source_steps,
            "evidence_step_ids": sorted({
                step for item in observations for step in item.evidence_step_ids
            }),
            "trigger_rule_ids": list(dict.fromkeys(item.rule_id for item in observations)),
            "issue_ids": list(dict.fromkeys(item.issue_id for item in observations if item.issue_id)),
            "subject_keys": list(dict.fromkeys(item.subject_key for item in observations if item.subject_key)),
            "recommended_actions": list(dict.fromkeys(
                item.recommended_action for item in observations if item.recommended_action
            )),
            "trigger_observations": [item.to_dict() for item in observations],
            "current_plan": current_plan,
            "decision_id": decision_id,
        }
        if construction_mode:
            metadata["construction_mode"] = construction_mode
        return metadata

    @staticmethod
    def _construction_batches(
        hits: list[TriggerHit],
    ) -> list[tuple[str, str, list[TriggerHit]]]:
        """Batch one semantic family at a time, preserving same-source dual writes."""
        by_family: dict[str, list[TriggerHit]] = {}
        for hit in hits:
            by_family.setdefault(trigger_family_for_rule(hit.rule_id), []).append(hit)

        family_order = {
            family: index for index, family in enumerate(TRIGGER_FAMILY_ORDER)
        }
        ordered_families = sorted(
            by_family,
            key=lambda family: family_order.get(family, len(family_order)),
        )
        batches: list[tuple[str, str, list[TriggerHit]]] = []
        for family in ordered_families:
            batches.extend(
                SessionMemoryController._tier_batches(family, by_family[family])
            )
        return batches

    @staticmethod
    def _tier_batches(
        family: str,
        hits: list[TriggerHit],
    ) -> list[tuple[str, str, list[TriggerHit]]]:
        working_sources = {
            hit.source_event_id for hit in hits
            if hit.target_tier == MemoryTier.WORKING and hit.source_event_id
        }
        ltm_sources = {
            hit.source_event_id for hit in hits
            if hit.target_tier == MemoryTier.LTM and hit.source_event_id
        }
        paired_sources = working_sources & ltm_sources
        dual = [hit for hit in hits if hit.source_event_id in paired_sources]
        remaining = [hit for hit in hits if hit.source_event_id not in paired_sources]
        batches: list[tuple[str, str, list[TriggerHit]]] = []
        if dual:
            batches.append(("dual_write", family, dual))
        working = [
            hit for hit in remaining if hit.target_tier == MemoryTier.WORKING
        ]
        if working:
            batches.append(("wm_only", family, working))
        ltm = [hit for hit in remaining if hit.target_tier == MemoryTier.LTM]
        if ltm:
            batches.append(("ltm_only", family, ltm))
        return batches

    @staticmethod
    def _retrieval_batches(
        hits: list[TriggerHit],
    ) -> list[tuple[str, list[TriggerHit]]]:
        """Group retrieval hits by policy without mixing semantic judgments."""
        by_family: dict[str, list[TriggerHit]] = {}
        for hit in hits:
            family = retrieval_family_for_rule(hit.rule_id)
            by_family.setdefault(family, []).append(hit)
        order = {
            family: index for index, family in enumerate(RETRIEVAL_FAMILY_ORDER)
        }
        return [
            (family, by_family[family])
            for family in sorted(by_family, key=order.__getitem__)
        ]

    def _record_result(self, result: SessionMemoryResult) -> None:
        self.metrics["operations"] += len(result.operations)
        self.metrics["prompt_tokens"] += result.prompt_tokens
        self.metrics["completion_tokens"] += result.completion_tokens
        self.metrics["reasoning_tokens"] += result.reasoning_tokens
        self.metrics["cache_tokens"] += result.cache_tokens
        self.metrics["cost_usd"] += result.cost_usd
        self.metrics["latency_sec"] += result.latency_sec
        self.metrics["errors"] += len(result.errors or [])

    @staticmethod
    def _merge(results: list[SessionMemoryResult]) -> SessionMemoryResult:
        if not results:
            return SessionMemoryResult(operations=[], should_inject=False)

        def unique_rows(
            id_attr: str,
            type_attr: str,
            tier_attr: str,
            content_attr: str | None = None,
            injection_attr: str | None = None,
        ) -> list[dict]:
            rows: list[dict] = []
            seen: set[str] = set()
            for result in results:
                ids = getattr(result, id_attr)
                types = getattr(result, type_attr)
                tiers = getattr(result, tier_attr)
                contents = getattr(result, content_attr) if content_attr else []
                injections = (
                    getattr(result, injection_attr) if injection_attr else []
                )
                for index, memory_id in enumerate(ids):
                    if memory_id in seen:
                        continue
                    seen.add(memory_id)
                    row = {
                        "memory_id": memory_id,
                        "memory_type": types[index],
                        "memory_tier": tiers[index],
                    }
                    if content_attr:
                        row["content"] = contents[index]
                    if injection_attr:
                        row["injection"] = injections[index]
                    rows.append(row)
            return rows

        candidates = unique_rows(
            "candidate_memory_ids",
            "candidate_memory_types",
            "candidate_memory_tiers",
        )
        # Retrieval results arrive in policy-priority order. First occurrence
        # wins so duplicate memory IDs retain the strongest family's wording.
        selections = unique_rows(
            "selected_memory_ids",
            "selected_memory_types",
            "selected_memory_tiers",
            "selected_memory_contents",
            "selected_injections",
        )
        phase2_results = [
            item
            for result in results
            for item in result.phase2_family_results
        ]
        if selections:
            injection_status = "selected"
        else:
            statuses = [
                result.injection_status
                for result in results
                if result.injection_status != "not_run"
            ]
            injection_status = statuses[0] if statuses else "not_run"
        return SessionMemoryResult(
            operations=[op for result in results for op in result.operations],
            should_inject=bool(selections),
            context_for_action=(
                "\n\n".join(row["injection"] for row in selections)
                if selections else None
            ),
            raw_response_phase1=next((r.raw_response_phase1 for r in results if r.raw_response_phase1), None),
            raw_response_phase2=next((r.raw_response_phase2 for r in results if r.raw_response_phase2), None),
            reasoning_phase1=next((r.reasoning_phase1 for r in results if r.reasoning_phase1), None),
            reasoning_phase2=next((r.reasoning_phase2 for r in results if r.reasoning_phase2), None),
            user_prompt_phase1=next((r.user_prompt_phase1 for r in results if r.user_prompt_phase1), None),
            user_prompt_phase2=next((r.user_prompt_phase2 for r in results if r.user_prompt_phase2), None),
            prompt_tokens=sum(r.prompt_tokens for r in results),
            completion_tokens=sum(r.completion_tokens for r in results),
            reasoning_tokens=sum(r.reasoning_tokens for r in results),
            visible_completion_tokens=sum(r.visible_completion_tokens for r in results),
            cache_tokens=sum(r.cache_tokens for r in results),
            cost_usd=sum(r.cost_usd for r in results),
            latency_sec=sum(r.latency_sec for r in results),
            model_calls=[call for r in results for call in (r.model_calls or [])],
            errors=[error for r in results for error in (r.errors or [])],
            candidate_memory_ids=[row["memory_id"] for row in candidates],
            candidate_memory_types=[row["memory_type"] for row in candidates],
            candidate_memory_tiers=[row["memory_tier"] for row in candidates],
            selected_memory_ids=[row["memory_id"] for row in selections],
            selected_memory_types=[row["memory_type"] for row in selections],
            selected_memory_tiers=[row["memory_tier"] for row in selections],
            selected_memory_contents=[row["content"] for row in selections],
            selected_injections=[row["injection"] for row in selections],
            injection_status=injection_status,
            phase2_family_results=phase2_results,
        )

    async def execute(
        self,
        decision: TriggerDecision | None,
        *,
        observation: str,
        step_count: int,
        current_plan: str = "",
        extra_metadata: dict | None = None,
    ) -> SessionMemoryResult:
        if decision is None:
            self.metrics["routing_errors"] += 1
            raise SessionRoutingError("trigger decision is required")

        construct_hits = list(decision.construct_hits)
        retrieve_hits = list(decision.retrieve_hits)
        results: list[SessionMemoryResult] = []

        try:
            retrieval_batches = self._retrieval_batches(retrieve_hits)
        except ValueError as exc:
            self.metrics["routing_errors"] += 1
            raise SessionRoutingError(str(exc)) from exc

        if construct_hits:
            self.metrics["construction_triggers"] += len(construct_hits)
            for construction_mode, trigger_family, batch in self._construction_batches(
                construct_hits
            ):
                observations = [self._observation(hit) for hit in batch]
                metadata = self._metadata(
                    observations,
                    step_count,
                    current_plan,
                    construction_mode,
                    decision.decision_id,
                )
                metadata["trigger_family"] = trigger_family
                maintenance = await self.agent.process_maintenance(
                    observation=observation,
                    step_count=step_count,
                    operation_metadata=metadata,
                )
                self.metrics["maintenance_calls"] += 1
                if not maintenance.operations:
                    self.metrics["empty_maintenance_result"] += 1
                self._record_result(maintenance)
                results.append(maintenance)

        if retrieve_hits:
            self.metrics["retrieval_triggers"] += len(retrieve_hits)
            for retrieval_family, batch in retrieval_batches:
                observations = [self._observation(hit) for hit in batch]
                metadata = self._metadata(
                    observations,
                    step_count,
                    current_plan,
                    decision_id=decision.decision_id,
                )
                metadata.update(extra_metadata or {})
                # Routing is derived only from validated Trigger rules. Caller
                # metadata may add candidates but must not replace the policy.
                metadata["retrieval_family"] = retrieval_family
                retrieval = await self.agent.process_retrieval(
                    observation=observation,
                    step_count=step_count,
                    operation_metadata=metadata,
                )
                self.metrics["retrieval_calls"] += sum(
                    call.get("phase") == "phase2"
                    for call in (retrieval.model_calls or [])
                )
                if retrieval.injection_status == "selected":
                    self.metrics["phase2_family_selections"] += 1
                elif retrieval.injection_status == "no_intervention":
                    self.metrics["phase2_family_no_interventions"] += 1
                self._record_result(retrieval)
                results.append(retrieval)

        merged = self._merge(results)
        if retrieve_hits:
            if merged.should_inject:
                self.metrics["injections"] += 1
            else:
                self.metrics["no_interventions"] += 1
        return merged

    def snapshot(self) -> dict:
        return {"metrics": dict(self.metrics), "memory": self.agent.to_dict()}
