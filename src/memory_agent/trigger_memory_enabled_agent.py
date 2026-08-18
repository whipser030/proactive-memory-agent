"""Terminus2 variant used only by the deterministic trigger harness."""

import asyncio
import json
import logging
import hashlib
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from harbor.agents.terminus_2.terminus_2 import Terminus2
from harbor.llms.base import ContextLengthExceededError
from harbor.llms.lite_llm import LiteLLM

from .memory.universal_memory import UniversalMemory
from .harness.triggers import MemoryTier, TriggerContext, TriggerDecision, TriggerEngine
from .harness.triggers.issue_classifier import IssueClassifier
from .harness.triggers.models import TriggerChannel, TriggerHit
from .harness.session_memory.agent import SessionMemoryAgent
from .harness.session_memory.controller import (
    SessionMemoryController,
    SessionRoutingError,
)
from .harness.session_memory.models import SessionMemoryResult, TriggerObservation
from .harness.cross_session.models import LTMRecord
from .harness.cross_session.profile import TaskProfileBuildError, TaskProfileBuilder
from .harness.cross_session.repository import SQLiteLTMRepository
from .harness.cross_session.service import LTMService

logger = logging.getLogger(__name__)


class TriggerMemoryEnabledTerminus2(Terminus2):
    """Memory-enabled agent isolated from the legacy interval-trigger path."""

    def __init__(
        self,
        logs_dir: Path,
        model_name: str,
        memory_model_name: str = "openrouter/anthropic/claude-opus-4.6",
        memory_model_info: dict | None = None,
        memory_api_base: str | None = None,
        memory_api_key: str | None = None,
        memory_request_timeout_sec: float = 600.0,
        memory_temperature: float = 0.3,
        memory_max_thinking_tokens: int | None = None,
        memory_keep_thinking: bool = False,
        memory_use_structured_tools: bool = True,
        sliding_window_size: int = 8,
        reset_status_on_episode: bool = True,
        reset_knowledge_on_episode: bool = False,
        reset_procedural_on_episode: bool = False,
        injection_method: str = "system_prompt",
        operation_triggers: bool = False,
        session_memory: bool = False,
        ltm_config: dict | None = None,
        ltm_db_path: Path | None = None,
        ltm_scope_id: str | None = None,
        ltm_source_task_id: str | None = None,
        trigger_policy: dict | None = None,
        truncation_pairs: int = 0,
        **kwargs,
    ):
        if not operation_triggers:
            raise ValueError(
                "TriggerMemoryEnabledTerminus2 requires operation_triggers=true"
            )
        super().__init__(logs_dir=logs_dir, model_name=model_name, truncation_pairs=truncation_pairs, **kwargs)

        # Memory components
        self._memory_llm = LiteLLM(
            model_name=memory_model_name,
            api_base=memory_api_base,
            api_key=memory_api_key,
            request_timeout_sec=memory_request_timeout_sec,
            temperature=memory_temperature,
            max_thinking_tokens=memory_max_thinking_tokens,
            model_info=memory_model_info,
        )
        self._working_memory = UniversalMemory()
        self._working_memory_agent = SessionMemoryAgent(
            llm=self._memory_llm,
            memory=self._working_memory,
            keep_thinking=memory_keep_thinking,
            use_structured_tools=memory_use_structured_tools,
        )
        self._session_memory_controller = SessionMemoryController(
            self._working_memory_agent
        )
        self._issue_classifier = IssueClassifier(self._memory_llm)
        self._injection_method = injection_method
        self._operation_triggers_enabled = operation_triggers
        self._session_memory_enabled = session_memory
        self._ltm_config = dict(ltm_config or {"enabled": False})
        self._ltm_enabled = bool(self._ltm_config.get("enabled"))
        self._ltm_scope_id = ltm_scope_id or ""
        self._ltm_source_task_id = ltm_source_task_id or ""
        self._ltm_session_id = f"session-{uuid.uuid4()}"
        self._ltm_service: LTMService | None = None
        if self._ltm_enabled:
            if not ltm_db_path or not self._ltm_scope_id or not self._ltm_source_task_id:
                raise ValueError("enabled LTM requires explicit database path and scope")
            embedding = self._ltm_config.get("embedding") or {}
            rerank = self._ltm_config.get("rerank") or {}
            if not embedding.get("model_name") or not rerank.get("model_name"):
                raise ValueError("enabled LTM requires embedding and rerank model names")
            repository = SQLiteLTMRepository(
                Path(ltm_db_path),
                embedding_model=embedding["model_name"],
                dimension=int(embedding["dimension"]),
            )
            self._ltm_service = LTMService(repository, self._ltm_config)
        self._task_profile_builder = TaskProfileBuilder(self._memory_llm)
        self._wm_profile = ""
        self._ltm_profile = ""
        self._ltm_cooldown_ids: set[str] = set()
        self._pending_task_profile_record: LTMRecord | None = None
        self._trigger_policy = dict(trigger_policy or {})
        self._trigger_engine: TriggerEngine | None = None
        self._trigger_audit_path = Path(logs_dir) / "trigger_events.jsonl"
        self._persisted_trigger_decision_ids: set[str] = set()

        # Snapshot support (set by runner if enroot.save_snapshots=true)
        self._environment = None
        self._snapshot_dir: Path | None = None

        # Reset config
        self._reset_status_on_episode = reset_status_on_episode
        self._reset_knowledge_on_episode = reset_knowledge_on_episode
        self._reset_procedural_on_episode = reset_procedural_on_episode

        # Sliding window size for memory agent context
        self._sliding_window_size = sliding_window_size

        # Task description (for sliding window grounding)
        self._task_description: str = ""

        # Phase 2: Pending context injection — None means no intervention
        self._pending_injection: str | None = None
        self._pending_injection_rule_ids: tuple[str, ...] = ()
        self._pending_injection_decision_ids: tuple[str, ...] = ()
        self._injection_used: bool = False

        # Accumulated trajectory steps (NEVER cleared — sliding window)
        # Each entry: {step, observation, analysis, plan, commands}
        self._accumulated_observations: list[dict] = []

        # Tracking
        self._memory_trigger_count: int = 0
        self._memory_operation_count: int = 0
        self._injection_count: int = 0
        # Keep trigger routing and Phase 2 outcomes separate.  In particular,
        # a construction-only call never ran Phase 2 and is not a no-op.
        self._trigger_no_action_count: int = 0
        self._maintenance_only_count: int = 0
        self._no_intervention_count: int = 0
        self._memory_error_count: int = 0
        self._memory_warning_count: int = 0
        self._trigger_gate_evaluation_count: int = 0
        self._trigger_audit_write_error_count: int = 0
        self._injection_prepared_count: int = 0
        self._injection_delivered_count: int = 0
        self._injection_undelivered_count: int = 0
        self._memory_prompt_tokens: int = 0
        self._memory_completion_tokens: int = 0
        self._memory_reasoning_tokens: int = 0
        self._memory_visible_completion_tokens: int = 0
        self._memory_cache_tokens: int = 0
        self._memory_model_call_count: int = 0
        self._memory_cost_usd: float = 0.0
        self._memory_latency_sec: float = 0.0
        self._memory_step_in_episode: int = 0

        # Memory trajectory log
        self._memory_trajectory_steps: list[dict] = []

    @property
    def memory(self) -> UniversalMemory:
        return self._working_memory

    @property
    def working_memory(self) -> UniversalMemory:
        return self._working_memory

    @property
    def ltm_memory(self):
        """LTM is intentionally not exposed as an in-memory bank."""
        return None

    # -----------------------------------------------------------------
    # Trajectory accumulation & sliding window
    # -----------------------------------------------------------------

    def _accumulate_step(
        self,
        step: int,
        observation: str,
        analysis: str | None = None,
        plan: str | None = None,
        commands: list | None = None,
    ) -> None:
        """Accumulate a full step: what the agent thought + what happened."""
        self._accumulated_observations.append({
            "step": step,
            "observation": observation,
            "analysis": analysis,
            "plan": plan,
            "commands": [str(c) for c in commands] if commands else None,
        })

    def _get_memory_agent_context(self) -> str:
        """Build context for the memory agent: task description + sliding window.

        The memory agent acts as selective attention — it always sees:
        1. The original task description (for grounding in requirements)
        2. A sliding window of the last N steps (recent behavior)
        The memory BANK provides long-term context beyond the window.
        """
        parts = []

        # Always include task description
        if self._task_description:
            parts.append(f"[Task Description]\n{self._task_description}")

        # Sliding window of recent steps (skip first entry which is task description,
        # already included above via [Task Description] section)
        window = self._accumulated_observations[1:][-self._sliding_window_size:]
        if window:
            parts.append("[Recent Trajectory (last {} steps)]".format(len(window)))
            for entry in window:
                parts.append(self._format_step_entry(entry))

        return "\n\n".join(parts)

    @staticmethod
    def _format_step_entry(entry: dict) -> str:
        step = entry["step"]
        sections = [f"[Step {step}]"]

        if entry.get("analysis"):
            sections.append(f"Agent Analysis: {entry['analysis']}")

        if entry.get("plan"):
            sections.append(f"Agent Plan: {entry['plan']}")

        if entry.get("commands"):
            cmds = entry["commands"][:5]
            cmd_str = "; ".join(cmds)
            if len(entry["commands"]) > 5:
                cmd_str += f" (+{len(entry['commands']) - 5} more)"
            sections.append(f"Commands Executed: {cmd_str}")

        obs = entry.get("observation", "")
        # Keep the raw observation for trigger extraction. Action-context
        # compaction is staged and only changes old tool-result copies in Chat.
        # Pass it through unchanged so memory agent sees exactly what action agent saw
        sections.append(f"Terminal Output: {obs}")

        return "\n".join(sections)

    # -----------------------------------------------------------------
    # Memory agent trigger
    # -----------------------------------------------------------------

    async def _append_ltm_operation(self, operation, *, origin: str) -> None:
        if self._ltm_service is None or not operation.success or not operation.content:
            return
        metadata = dict(operation.metadata or {})
        record = LTMRecord(
            memory_id=operation.memory_id or str(uuid.uuid4()),
            scope_id=self._ltm_scope_id,
            source_task_id=self._ltm_source_task_id,
            source_session_id=self._ltm_session_id,
            source_event_id=str(metadata.get("source_event_id") or ""),
            source_step_id=int(metadata.get("source_step_id") or 0),
            memory_type=(
                "procedural" if operation.action.endswith("procedural") else "knowledge"
            ),
            origin=origin,
            content=operation.content,
            scope=str(metadata.get("scope") or ""),
            metadata=metadata,
        )
        await self._ltm_service.append(record)

    async def _retrieve_ltm_candidates(
        self, hits, *, current_plan: str, task_start: bool = False
    ) -> list[dict]:
        if self._ltm_service is None:
            return []
        trigger_text = "\n".join(
            f"{hit.reason}: {'; '.join(hit.evidence)}" for hit in hits
        )
        vector_query = "\n".join(
            item for item in (
                self._ltm_profile,
                trigger_text,
                "problem_type=" + ",".join(hit.rule_id for hit in hits),
                "current_plan=" + current_plan[:1500],
            ) if item
        )
        rerank_query = "\n".join(
            item for item in (
                self._wm_profile,
                self._ltm_profile,
                trigger_text,
                current_plan[:1500],
            ) if item
        )
        matches = await self._ltm_service.retrieve(
            vector_query=vector_query,
            rerank_query=rerank_query,
            current_task_id=self._ltm_source_task_id,
            cooldown_ids=self._ltm_cooldown_ids,
        )
        candidates = [
            {
                "memory_id": item.record.memory_id,
                "memory_type": item.record.memory_type,
                "content": item.record.content,
                "scope": item.record.scope,
                # INT-03 uses provenance from MEM-003 to distinguish a verified
                # closed-loop recovery from merely similar procedural text.
                "metadata": item.record.metadata,
                "rerank_score": item.rerank_score,
            }
            for item in matches
        ]
        if task_start:
            self._ltm_cooldown_ids.update(item["memory_id"] for item in candidates)
        return candidates

    def _record_profile_model_calls(self, responses, latencies) -> list[dict]:
        calls = []
        for response, latency in zip(responses, latencies):
            metrics = self._working_memory_agent._model_call_metrics(
                "task_profile", response, latency
            )
            self._memory_model_call_count += 1
            self._memory_prompt_tokens += metrics["prompt_tokens"] or 0
            self._memory_completion_tokens += metrics["completion_tokens"] or 0
            self._memory_reasoning_tokens += metrics["reasoning_tokens"] or 0
            self._memory_visible_completion_tokens += (
                metrics["visible_completion_tokens"] or 0
            )
            self._memory_cache_tokens += metrics["cache_tokens"] or 0
            self._memory_cost_usd += metrics["cost_usd"] or 0.0
            self._memory_latency_sec += latency
            calls.append(metrics)
        return calls

    async def _build_task_profiles(self, prompt: str) -> bool:
        """Build profiles; LTM append is scheduled beside historical retrieval."""
        try:
            profiles = await self._task_profile_builder.build(
                prompt, include_ltm=self._ltm_enabled
            )
            profile_model_calls = self._record_profile_model_calls(
                profiles.responses, profiles.latencies
            )
            self._wm_profile = profiles.wm_content
            self._ltm_profile = profiles.ltm_content
            source_event_id = (
                "task-profile:"
                f"{self._ltm_source_task_id or hashlib.sha1(prompt.encode()).hexdigest()[:16]}"
            )
            stored_profiles = [
                replace(
                    item,
                    source_event_id=source_event_id,
                    source_step_id=1,
                )
                for item in profiles.requirements
            ]
            self._working_memory_agent.replace_profiles(stored_profiles)
            self._pending_task_profile_record = None
            # A missing LTM content or scope is a valid "nothing reusable"
            # outcome. Keep the WM profile and skip cross-task persistence.
            if (
                self._ltm_service is not None
                and profiles.ltm_content
                and profiles.ltm_scope
            ):
                self._pending_task_profile_record = LTMRecord(
                    memory_id=str(uuid.uuid4()),
                    scope_id=self._ltm_scope_id,
                    source_task_id=self._ltm_source_task_id,
                    source_session_id=self._ltm_session_id,
                    source_event_id=source_event_id,
                    source_step_id=1,
                    memory_type="knowledge",
                    origin="task_profile",
                    content=profiles.ltm_content,
                    scope=profiles.ltm_scope,
                    metadata={"profile": True},
                )
            self._memory_trajectory_steps.append(
                {
                    "event_type": "task_profile",
                    "step_count": 1,
                    "source_event_id": source_event_id,
                    "wm_profile_saved": True,
                    "profile_requirement_count": len(stored_profiles),
                    "ltm_profile_requested": self._ltm_enabled,
                    "model_calls": profile_model_calls,
                }
            )
            return True
        except Exception as exc:  # runtime profile failure must not stop Action
            if isinstance(exc, TaskProfileBuildError):
                failed_calls = self._record_profile_model_calls(
                    exc.responses, exc.latencies
                )
            else:
                failed_calls = []
            self._memory_error_count += 1
            logger.error("Task profile generation failed; falling back to MEM-001: %s", exc)
            self._memory_trajectory_steps.append(
                {
                    "event_type": "task_profile_error",
                    "step_count": 1,
                    "error": f"{type(exc).__name__}: {exc}",
                    "fallback": "MEM-001",
                    "model_calls": failed_calls,
                }
            )
            return False

    async def _append_task_profile_record(self, record: LTMRecord) -> None:
        try:
            await self._ltm_service.append(record)
        except Exception as exc:
            self._memory_error_count += 1
            logger.error("Task profile LTM append failed closed: %s", exc)
            self._memory_trajectory_steps.append(
                {
                    "event_type": "ltm_runtime_error",
                    "operation": "task_profile_append",
                    "step_count": 1,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    async def _run_profile_ltm_operations(
        self, *, record: LTMRecord, decision: TriggerDecision, prompt: str
    ) -> None:
        """Overlap profile embedding/save with historical embedding/retrieval."""
        await asyncio.gather(
            self._append_task_profile_record(record),
            self._trigger_memory_agent(
                1,
                run_maintenance=False,
                run_retrieval=True,
                trigger_decision=decision,
                observation_override=prompt,
            ),
        )

    async def _trigger_memory_agent(
        self,
        step_count: int,
        *,
        run_maintenance: bool = True,
        run_retrieval: bool = True,
        trigger_decision: TriggerDecision | None = None,
        observation_override: str | None = None,
        current_plan: str = "",
    ) -> None:
        """Route one trigger decision without falling back to legacy behavior."""
        self._memory_trigger_count += 1
        trigger_step = self._memory_step_in_episode
        combined_trajectory = observation_override or self._get_memory_agent_context()

        if trigger_decision is None:
            self._memory_error_count += 1
            self._session_memory_controller.metrics["routing_errors"] += 1
            self._record_memory_step(
                trigger_step=trigger_step,
                step_count=step_count,
                observation=combined_trajectory,
                result=None,
                error="routing_error: trigger decision is required",
                trigger_decision=None,
            )
            return

        try:
            results: list[SessionMemoryResult] = []
            ltm_errors: list[str] = []
            ran_maintenance = False
            ran_retrieval = False
            controller_construct_hits = (
                trigger_decision.construct_hits if run_maintenance else ()
            )
            controller_retrieve_hits = (
                trigger_decision.retrieve_hits if run_retrieval else ()
            )
            retrieval_requested = bool(controller_retrieve_hits)
            ltm_candidates: list[dict] = []
            ltm_retrieve_hits = [
                hit for hit in controller_retrieve_hits
                if hit.target_tier == MemoryTier.LTM
            ]
            if ltm_retrieve_hits and getattr(self, "_ltm_service", None) is not None:
                try:
                    ltm_candidates = await self._retrieve_ltm_candidates(
                        ltm_retrieve_hits,
                        current_plan=current_plan,
                        task_start=any(
                            hit.rule_id == "PROFILE-RETRIEVE"
                            for hit in ltm_retrieve_hits
                        ),
                    )
                except Exception as exc:  # fail closed for this LTM retrieval
                    ltm_errors.append(
                        f"ltm_retrieval: {type(exc).__name__}: {exc}"
                    )
                    logger.error("LTM retrieval failed closed: %s", exc, exc_info=True)
                if not ltm_candidates:
                    controller_retrieve_hits = tuple(
                        hit for hit in controller_retrieve_hits
                        if hit.target_tier != MemoryTier.LTM
                    )
            if controller_construct_hits or controller_retrieve_hits:
                session_decision = TriggerDecision(
                    construct_hits=controller_construct_hits,
                    retrieve_hits=controller_retrieve_hits,
                    disabled_hits=trigger_decision.disabled_hits,
                    suppression_reasons=trigger_decision.suppression_reasons,
                    decision_id=trigger_decision.decision_id,
                )
                results.append(
                    await self._session_memory_controller.execute(
                        session_decision,
                        observation=combined_trajectory,
                        step_count=step_count,
                        current_plan=current_plan,
                        extra_metadata={"ltm_candidates": ltm_candidates},
                    )
                )
                ran_maintenance = bool(session_decision.construct_hits)
                ran_retrieval = bool(session_decision.retrieve_hits)

            result = self._merge_memory_results(results)
            if retrieval_requested and not ran_retrieval:
                # A retrieval trigger with no eligible records is a deliberate
                # no-intervention. Phase 2 was skipped, so never label it as a
                # maintenance-only call or imply that the model judged it.
                result.injection_status = "no_candidates"
            if ltm_errors:
                result.errors = list(result.errors or []) + ltm_errors

            if getattr(self, "_ltm_service", None) is not None:
                for operation in result.operations:
                    if operation.action.startswith("save_ltm_"):
                        try:
                            await self._append_ltm_operation(operation, origin="trigger")
                        except Exception as exc:  # append rolls back and Action continues
                            operation.success = False
                            operation.error = f"ltm_append: {type(exc).__name__}: {exc}"
                            self._memory_error_count += 1
                            logger.error("LTM append failed: %s", exc, exc_info=True)

            self._memory_operation_count += len(result.operations)
            self._memory_prompt_tokens += result.prompt_tokens
            self._memory_completion_tokens += result.completion_tokens
            self._memory_reasoning_tokens += result.reasoning_tokens
            self._memory_visible_completion_tokens += result.visible_completion_tokens
            self._memory_cache_tokens += result.cache_tokens
            self._memory_model_call_count += len(result.model_calls or [])
            self._memory_cost_usd += result.cost_usd
            self._memory_latency_sec += result.latency_sec
            self._memory_error_count += len(result.errors or [])

            # Handle context decision
            if result.should_inject and result.context_for_action:
                execution_outcome = "injection"
                self._pending_injection = result.context_for_action
                self._pending_injection_rule_ids = tuple(dict.fromkeys(
                    hit.rule_id for hit in trigger_decision.retrieve_hits
                ))
                self._pending_injection_decision_ids = (
                    (trigger_decision.decision_id,)
                    if trigger_decision.decision_id else ()
                )
                self._injection_used = False
                self._injection_count += 1
                self._injection_prepared_count = (
                    getattr(self, "_injection_prepared_count", 0) + 1
                )
                self._append_trigger_audit_event(
                    {
                        "event_type": "injection_prepared",
                        "decision_ids": list(self._pending_injection_decision_ids),
                        "rule_ids": list(self._pending_injection_rule_ids),
                        "step": step_count,
                        "context_length": len(result.context_for_action),
                    }
                )
                logger.info(
                    f"[Step {step_count}] INJECT: "
                    f"{result.context_for_action[:100]}..."
                )
            elif retrieval_requested:
                # Either Phase 2 chose silence or no candidates existed and it
                # was skipped. Both are retrieval outcomes, not maintenance.
                execution_outcome = "no_intervention"
                self._no_intervention_count += 1
                logger.debug(f"[Step {step_count}] NO-INTERVENTION")
            else:
                # Only Phase 1 ran; absence of Injection is expected here.
                execution_outcome = "maintenance_only"
                self._maintenance_only_count += 1
                logger.debug(f"[Step {step_count}] MAINTENANCE-ONLY")

            # Record in trajectory
            self._record_memory_step(
                trigger_step=trigger_step,
                step_count=step_count,
                observation=combined_trajectory,
                result=result,
                trigger_decision=trigger_decision,
                execution_outcome=execution_outcome,
            )

            # Save container snapshot if enabled
            if self._snapshot_dir and self._environment:
                await self._save_container_snapshot(step_count)

        except SessionRoutingError as e:
            self._memory_error_count += 1
            self._record_memory_step(
                trigger_step=trigger_step,
                step_count=step_count,
                observation=combined_trajectory,
                result=None,
                error=f"routing_error: {e}",
                trigger_decision=trigger_decision,
            )
        except Exception as e:
            self._memory_error_count += 1
            logger.error(f"Memory agent error at step {step_count}: {e}", exc_info=True)
            self._record_memory_step(
                trigger_step=trigger_step,
                step_count=step_count,
                observation=combined_trajectory,
                result=None,
                error=str(e),
                trigger_decision=trigger_decision,
            )

    @staticmethod
    def _operation_metadata(
        tier: MemoryTier,
        hits: list,
        trigger_step_id: int,
        current_plan: str = "",
        decision_id: str = "",
    ) -> dict:
        source_event_ids = list(dict.fromkeys(
            hit.source_event_id for hit in hits if hit.source_event_id
        ))
        source_step_ids = list(dict.fromkeys(
            hit.source_step_id for hit in hits if hit.source_step_id
        ))
        evidence_step_ids = sorted({
            step
            for hit in hits
            for step in hit.evidence_step_ids
        })
        observations = [
            TriggerObservation(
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
            )
            for hit in hits
        ]
        metadata = {
            "memory_tier": tier.value,
            "source_session_id": hits[0].source_session_id,
            "source_task_id": hits[0].source_task_id,
            "source_step_id": source_step_ids[0] if source_step_ids else trigger_step_id,
            "source_step_ids": source_step_ids,
            "source_event_ids": source_event_ids,
            "evidence_step_ids": evidence_step_ids,
            "trigger_step_id": trigger_step_id,
            "trigger_rule_ids": list(dict.fromkeys(hit.rule_id for hit in hits)),
            "issue_ids": list(dict.fromkeys(hit.issue_id for hit in hits)),
            "subject_keys": list(dict.fromkeys(hit.subject_key for hit in hits)),
            "recommended_actions": list(dict.fromkeys(
                hit.recommended_action for hit in hits if hit.recommended_action
            )),
            "trigger_observations": [item.to_dict() for item in observations],
            "current_plan": current_plan,
            "decision_id": decision_id,
        }
        if len(source_event_ids) == 1:
            metadata["source_event_id"] = source_event_ids[0]
        return metadata

    @staticmethod
    def _merge_memory_results(
        results: list[SessionMemoryResult],
    ) -> SessionMemoryResult:
        """Combine independently triggered phases into one auditable step result."""
        if not results:
            return SessionMemoryResult(operations=[], should_inject=False)
        return SessionMemoryResult(
            operations=[op for result in results for op in result.operations],
            should_inject=any(result.should_inject for result in results),
            context_for_action=next(
                (result.context_for_action for result in reversed(results) if result.context_for_action),
                None,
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
            candidate_memory_ids=next(
                (r.candidate_memory_ids for r in reversed(results) if r.candidate_memory_ids), []
            ),
            candidate_memory_types=next(
                (r.candidate_memory_types for r in reversed(results) if r.candidate_memory_types), []
            ),
            candidate_memory_tiers=next(
                (r.candidate_memory_tiers for r in reversed(results) if r.candidate_memory_tiers), []
            ),
            selected_memory_ids=next(
                (r.selected_memory_ids for r in reversed(results) if r.selected_memory_ids), []
            ),
            selected_memory_types=next(
                (r.selected_memory_types for r in reversed(results) if r.selected_memory_types), []
            ),
            selected_memory_tiers=next(
                (r.selected_memory_tiers for r in reversed(results) if r.selected_memory_tiers), []
            ),
            selected_memory_contents=next(
                (r.selected_memory_contents for r in reversed(results) if r.selected_memory_contents), []
            ),
            selected_injections=next(
                (r.selected_injections for r in reversed(results) if r.selected_injections), []
            ),
            injection_status=next(
                (r.injection_status for r in reversed(results) if r.injection_status != "not_run"),
                "not_run",
            ),
            retrieval_family=next(
                (r.retrieval_family for r in results if r.retrieval_family),
                None,
            ),
            phase2_family_results=[
                item
                for result in results
                for item in result.phase2_family_results
            ],
        )

    def _append_trigger_audit_event(self, event: dict) -> None:
        """Append a Trigger audit event without changing routing on I/O errors."""
        path = getattr(self, "_trigger_audit_path", None)
        if path is None:
            return
        payload = dict(event)
        payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(payload, ensure_ascii=False, default=str))
                stream.write("\n")
                stream.flush()
        except Exception as exc:  # noqa: BLE001 - audit must not alter routing
            self._trigger_audit_write_error_count = (
                getattr(self, "_trigger_audit_write_error_count", 0) + 1
            )
            logger.warning("Failed to append Trigger audit event: %s", exc)

    def _persist_trigger_decision_audit(self, decision: TriggerDecision) -> None:
        if not decision.decision_id or self._trigger_engine is None:
            return
        persisted = getattr(self, "_persisted_trigger_decision_ids", set())
        if decision.decision_id in persisted:
            return
        record = next(
            (
                item for item in reversed(self._trigger_engine.decision_log)
                if item.get("decision_id") == decision.decision_id
            ),
            None,
        )
        if record is None:
            return
        self._append_trigger_audit_event(record)
        persisted.add(decision.decision_id)
        self._persisted_trigger_decision_ids = persisted

    def _record_injection_audit(
        self,
        status: str,
        *,
        decision_ids: tuple[str, ...],
        rule_ids: tuple[str, ...],
        reason: str | None = None,
        action_step: int | None = None,
    ) -> None:
        counter_name = f"_injection_{status}_count"
        setattr(self, counter_name, getattr(self, counter_name, 0) + 1)
        event = {
            "event_type": f"injection_{status}",
            "decision_ids": list(decision_ids),
            "rule_ids": list(rule_ids),
        }
        if reason is not None:
            event["reason"] = reason
        if action_step is not None:
            event["action_step"] = action_step
        self._append_trigger_audit_event(event)

    def _trigger_audit_summary(self) -> dict:
        decisions = (
            list(self._trigger_engine.decision_log)
            if self._trigger_engine is not None else []
        )
        outcomes = {
            name: 0
            for name in (
                "no_match", "suppressed", "disabled", "deduplicated",
                "emitted", "mixed",
            )
        }
        per_rule: dict[str, dict[str, int]] = {}

        def count(rule_id: str | None, bucket: str) -> None:
            if not rule_id:
                return
            rule = per_rule.setdefault(
                rule_id,
                {
                    "candidate": 0,
                    "suppressed": 0,
                    "disabled": 0,
                    "deduplicated": 0,
                    "emitted": 0,
                },
            )
            rule[bucket] += 1

        for record in decisions:
            outcome = record.get("gate_outcome")
            if outcome in outcomes:
                outcomes[outcome] += 1
            for hit in record.get("candidate_hits", []):
                count(hit.get("rule_id"), "candidate")
            for item in record.get("suppressed_hits", []):
                count((item.get("hit") or {}).get("rule_id"), "suppressed")
            for hit in record.get("disabled_hits", []):
                count(hit.get("rule_id"), "disabled")
            for item in record.get("deduplicated_hits", []):
                count((item.get("hit") or {}).get("rule_id"), "deduplicated")
            for hit in record.get("emitted_hits", []):
                count(hit.get("rule_id"), "emitted")
        return {
            "total_gate_evaluations": self._trigger_gate_evaluation_count,
            **{f"total_{name}": value for name, value in outcomes.items()},
            "total_injections_prepared": self._injection_prepared_count,
            "total_injections_delivered": self._injection_delivered_count,
            "total_injections_undelivered": self._injection_undelivered_count,
            "audit_write_errors": self._trigger_audit_write_error_count,
            "per_rule_counts": per_rule,
        }

    def _record_issue_classifier_usage(self, step_count: int, stage: str) -> None:
        """Count the classifier as Memory LLM work and surface fail-closed errors."""
        if self._trigger_engine is None:
            return
        metrics = dict(self._trigger_engine.last_classifier_metrics or {})
        if metrics:
            self._memory_model_call_count += metrics.get("model_call_count", 0)
            self._memory_prompt_tokens += metrics.get("prompt_tokens", 0)
            self._memory_completion_tokens += metrics.get("completion_tokens", 0)
            self._memory_visible_completion_tokens += metrics.get(
                "completion_tokens", 0
            )
            self._memory_reasoning_tokens += metrics.get("reasoning_tokens", 0)
            self._memory_cache_tokens += metrics.get("cache_tokens", 0)
            self._memory_cost_usd += metrics.get("cost_usd", 0.0)
            self._memory_latency_sec += metrics.get("latency_sec", 0.0)
        audit = (
            self._trigger_engine.decision_log[-1]
            if self._trigger_engine.decision_log else {}
        )
        if audit.get("issue_classifier_error"):
            self._memory_error_count += 1
            logger.warning(
                "Issue classifier failed closed at %s step %s: %s",
                stage,
                step_count,
                audit["issue_classifier_error"],
            )

    async def _evaluate_trigger_gate(
        self,
        *,
        step_count: int,
        observation: str,
        analysis: str = "",
        plan: str = "",
        commands: list | None = None,
        lifecycle_stage: str = "running",
        suppress_rule_ids: tuple[str, ...] = (),
    ) -> TriggerDecision:
        if self._trigger_engine is None:
            raise RuntimeError("operation trigger engine is not initialized")
        self._trigger_gate_evaluation_count += 1
        trigger_context = TriggerContext(
                session_id=self._trigger_engine.state.session_id,
                task_id=self._trigger_engine.state.task_id,
                step=step_count,
                task_description=self._task_description,
                observation=observation,
                analysis=analysis or "",
                plan=plan or "",
                commands=tuple(str(command) for command in (commands or [])),
                lifecycle_stage=lifecycle_stage,
            )
        evaluate_async = getattr(self._trigger_engine, "evaluate_async", None)
        if evaluate_async is None:  # compatibility for isolated legacy fakes
            decision = self._trigger_engine.evaluate(trigger_context)
        else:
            decision = await evaluate_async(trigger_context)
            self._record_issue_classifier_usage(step_count, lifecycle_stage)
        if suppress_rule_ids:
            suppressed_rule_set = set(suppress_rule_ids)
            decision = TriggerDecision(
                construct_hits=tuple(
                    hit for hit in decision.construct_hits
                    if hit.rule_id not in suppress_rule_ids
                ),
                retrieve_hits=decision.retrieve_hits,
                disabled_hits=decision.disabled_hits,
                suppression_reasons=decision.suppression_reasons + tuple(
                    f"{rule_id}:replaced_by_task_profile" for rule_id in suppress_rule_ids
                ),
                decision_id=decision.decision_id,
            )
            if self._trigger_engine.decision_log:
                audit = self._trigger_engine.decision_log[-1]
                emitted = list(audit.get("emitted_hits") or [])
                replaced = [
                    hit for hit in emitted
                    if hit.get("rule_id") in suppressed_rule_set
                ]
                audit["emitted_hits"] = [
                    hit for hit in emitted
                    if hit.get("rule_id") not in suppressed_rule_set
                ]
                audit.setdefault("suppressed_hits", []).extend(
                    {
                        "hit": hit,
                        "reason": "replaced_by_task_profile",
                    }
                    for hit in replaced
                )
                if replaced:
                    audit["gate_outcome"] = (
                        "mixed" if audit["emitted_hits"] else "suppressed"
                    )
        self._persist_trigger_decision_audit(decision)
        if decision.no_action:
            self._trigger_no_action_count += 1
            audit = (
                self._trigger_engine.decision_log[-1]
                if self._trigger_engine.decision_log else {}
            )
            logger.debug(
                "Trigger gate no-action at step %s: %s",
                step_count,
                audit.get("gate_outcome", "not_logged"),
            )
            return decision
        logger.info(
            "Trigger gate at step %s: construct=%s retrieve=%s",
            step_count,
            [hit.rule_id for hit in decision.construct_hits],
                [hit.rule_id for hit in decision.retrieve_hits],
        )
        await self._trigger_memory_agent(
            step_count,
            run_maintenance=bool(decision.construct_hits),
            run_retrieval=bool(decision.retrieve_hits),
            trigger_decision=decision,
            current_plan=plan or "",
        )
        return decision

    async def process_post_evaluation(
        self,
        evaluation: dict,
        artifacts: list[dict] | None = None,
    ) -> TriggerDecision | None:
        """Feed reward/evaluator evidence into the independent correction chain."""
        if not self._operation_triggers_enabled or self._trigger_engine is None:
            return None
        step = max(self._trigger_engine.state.current_step + 1, self._memory_step_in_episode + 2)
        feedback = json.dumps(evaluation, ensure_ascii=False, default=str)
        self._trigger_gate_evaluation_count += 1
        decision = await self._trigger_engine.evaluate_async(
            TriggerContext(
                session_id=self._trigger_engine.state.session_id,
                task_id=self._trigger_engine.state.task_id,
                step=step,
                task_description=self._task_description,
                observation=self._get_memory_agent_context(),
                lifecycle_stage="post_evaluation",
                artifacts=tuple(artifacts or []),
                reward=evaluation.get("reward"),
                evaluation_passed=evaluation.get("passed"),
                evaluator_feedback=feedback,
            )
        )
        self._record_issue_classifier_usage(step, "post_evaluation")
        self._persist_trigger_decision_audit(decision)
        if decision.construct_hits:
            post_evaluation_context = (
                f"{self._get_memory_agent_context()}\n\n"
                f"[Post-task Evaluation]\n{feedback}\n\n"
                f"[Artifacts]\n{json.dumps(artifacts or [], ensure_ascii=False, default=str)}"
            )
            await self._trigger_memory_agent(
                step,
                run_maintenance=True,
                run_retrieval=False,
                trigger_decision=decision,
                observation_override=post_evaluation_context,
            )
        elif decision.no_action:
            self._trigger_no_action_count += 1
        self._trigger_engine.close()
        return decision

    # -----------------------------------------------------------------
    # Injection mechanism
    # -----------------------------------------------------------------

    def _get_memory_system_prompt(self) -> str | None:
        """Return memory system prompt when Phase 2 decided to inject.

        Returns None when no intervention is pending.
        After context is used once, it is cleared (one-shot).
        """
        if self._pending_injection and not self._injection_used:
            self._injection_used = True
            prompt = (
                "<memory_context>\n"
                "The following context from memory may be relevant to your current work "
                "(these are observations, not directives \u2014 verify before acting):\n"
                f"{self._pending_injection}\n"
                "</memory_context>"
            )
            # Clear after use
            self._pending_injection = None
            self._injection_used = False
            return prompt
        return None

    def _record_undelivered_injection_warning(
        self,
        reason: str,
        *,
        rule_ids: tuple[str, ...] | None = None,
        pending_context: str | None = None,
    ) -> None:
        """Audit every failed delivery and warn specifically for INT-07."""
        active_rules = rule_ids or self._pending_injection_rule_ids
        active_decisions = getattr(self, "_pending_injection_decision_ids", ())
        active_context = (
            pending_context
            if pending_context is not None
            else self._pending_injection
        )
        if not active_context:
            return
        self._record_injection_audit(
            "undelivered",
            decision_ids=active_decisions,
            rule_ids=active_rules,
            reason=reason,
            action_step=getattr(self, "_active_action_step", None),
        )
        if "INT-07" in active_rules:
            self._memory_warning_count += 1
            self._memory_trajectory_steps.append(
                {
                    "step_id": len(self._memory_trajectory_steps) + 1,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "level": "warning",
                    "warning_code": "unresolved_wm_injection_not_delivered",
                    "reason": reason,
                    "trigger_decision_ids": list(active_decisions),
                    "trigger_rule_ids": list(active_rules),
                    "pending_context": active_context,
                }
            )
        self._pending_injection = None
        self._pending_injection_rule_ids = ()
        self._pending_injection_decision_ids = ()

    # -----------------------------------------------------------------
    # -----------------------------------------------------------------
    # Override agent loop (truncation inherited from Terminus2)
    # -----------------------------------------------------------------

    async def _run_agent_loop(
        self,
        initial_prompt: str,
        chat,
        logging_dir: Path | None = None,
        original_instruction: str = "",
    ) -> int:
        """Override agent loop to integrate V3 memory system."""
        if self._context is None:
            raise RuntimeError("Agent context is not set.")
        if self._session is None:
            raise RuntimeError("Session is not set.")

        # Patch chat.chat to inject memory context (when available)
        _original_chat_fn = chat.chat

        async def _memory_aware_chat(prompt, logging_path=None, **kwargs):
            pending_context = self._pending_injection
            pending_rules = self._pending_injection_rule_ids
            pending_decisions = self._pending_injection_decision_ids
            memory_context = self._get_memory_system_prompt()
            if memory_context:
                if self._injection_method == "user_turn":
                    # Append memory context to the user prompt
                    prompt = prompt + "\n\n" + memory_context
                else:
                    # Inject as system prompt (default)
                    if "system" not in kwargs:
                        kwargs["system"] = memory_context
            try:
                response = await _original_chat_fn(
                    prompt, logging_path=logging_path, **kwargs
                )
            except Exception:
                self._record_undelivered_injection_warning(
                    "action_agent_call_failed",
                    rule_ids=pending_rules,
                    pending_context=pending_context,
                )
                raise
            if memory_context:
                self._record_injection_audit(
                    "delivered",
                    decision_ids=pending_decisions,
                    rule_ids=pending_rules,
                    action_step=getattr(self, "_active_action_step", None),
                )
                self._pending_injection_rule_ids = ()
                self._pending_injection_decision_ids = ()
            return response

        chat.chat = _memory_aware_chat

        # Reset memory state for new episode
        self._memory_step_in_episode = 0
        self._accumulated_observations.clear()
        self._pending_injection = None
        self._pending_injection_rule_ids = ()
        self._pending_injection_decision_ids = ()
        self._injection_used = False
        self._task_description = ""
        self._trigger_engine = None
        self._session_memory_controller.reset()
        self._wm_profile = ""
        self._ltm_profile = ""
        self._ltm_cooldown_ids.clear()
        self._pending_task_profile_record = None

        # Optionally reset memory based on config
        if self._reset_status_on_episode:
            self._working_memory.update_status("")
        if self._reset_knowledge_on_episode:
            self._working_memory.knowledge.clear()
        if self._reset_procedural_on_episode:
            self._working_memory.procedural.clear()

        prompt = initial_prompt

        # Store task description for sliding window (always available)
        self._task_description = prompt

        task_key = hashlib.sha1(prompt.encode()).hexdigest()[:16]
        self._trigger_engine = TriggerEngine(
            session_id=f"session-{id(self):x}",
            task_id=task_key,
            session_memory_enabled=self._session_memory_enabled,
            ltm_enabled=self._ltm_enabled,
            issue_classifier=self._issue_classifier,
            **self._trigger_policy,
        )

        # Accumulate step 1 and trigger memory agent (bank management)
        self._accumulate_step(step=1, observation=prompt)
        profile_succeeded = await self._build_task_profiles(prompt)
        if (
            profile_succeeded
            and self._ltm_service is not None
            and self._pending_task_profile_record is not None
        ):
            profile_hit = TriggerHit(
                rule_id="PROFILE-RETRIEVE",
                channel=TriggerChannel.RETRIEVE,
                issue_id="task-profile-retrieve",
                reason="retrieve reusable guidance for the current task profile",
                evidence=(self._ltm_profile,),
                evidence_revision=1,
                target_tier=MemoryTier.LTM,
                source_session_id=self._ltm_session_id,
                source_task_id=self._ltm_source_task_id,
                source_step_id=1,
                source_event_id=f"profile-retrieve:{self._ltm_source_task_id}",
                evidence_step_ids=(1,),
                subject_key="task_profile",
            )
            await self._run_profile_ltm_operations(
                record=self._pending_task_profile_record,
                decision=TriggerDecision(
                    retrieve_hits=(profile_hit,),
                    decision_id=f"profile-retrieve:{self._ltm_source_task_id}",
                ),
                prompt=prompt,
            )
        await self._evaluate_trigger_gate(
            step_count=1,
            observation=prompt,
            lifecycle_stage="task_start",
            suppress_rule_ids=("MEM-001",) if profile_succeeded else (),
        )

        for episode in range(self._max_episodes):
            self._n_episodes = episode + 1
            self._memory_step_in_episode = episode + 1

            if not await self._session.is_session_alive():
                self._record_undelivered_injection_warning("session_closed")
                logger.debug("Session has ended")
                return episode + 1

            logging_paths = self._setup_episode_logging(logging_dir, episode)

            # Capture injection BEFORE chat call (chat consumes & clears it)
            step_injection = self._pending_injection
            step_injection_rule_ids = self._pending_injection_rule_ids
            step_injection_decision_ids = self._pending_injection_decision_ids
            self._active_action_step = episode + 1

            # Track tokens
            tokens_before_input = chat.total_input_tokens
            tokens_before_output = chat.total_output_tokens
            tokens_before_cache = chat.total_cache_tokens
            cost_before = chat.total_cost

            # Handle LLM interaction
            try:
                (
                    commands,
                    is_task_complete,
                    feedback,
                    analysis,
                    plan,
                    llm_response,
                ) = await self._handle_llm_interaction(
                    chat, prompt, logging_paths, original_instruction, self._session
                )
            except ContextLengthExceededError:
                # Truncation already attempted by Terminus2._query_llm if configured
                logger.warning(f"[Step {episode + 1}] Context length exceeded, terminating task.")
                from harbor.models.trajectories import Step as TrajStep
                self._trajectory_steps.append(
                    TrajStep(
                        step_id=len(self._trajectory_steps) + 1,
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        source="system",
                        message="CONTEXT_LENGTH_EXCEEDED: Task terminated because the action agent's context window was full.",
                        extra={"context_length_exceeded": True},
                    )
                )
                self._dump_trajectory()
                raise

            # Handle pending subagent refs (summarization)
            if self._pending_subagent_refs:
                from harbor.models.trajectories import Step, Observation, ObservationResult
                self._trajectory_steps.append(
                    Step(
                        step_id=len(self._trajectory_steps) + 1,
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        source="system",
                        message="Performed context summarization.",
                        observation=Observation(
                            results=[
                                ObservationResult(
                                    subagent_trajectory_ref=self._pending_subagent_refs
                                )
                            ]
                        ),
                    )
                )
                self._pending_subagent_refs = None

            # Handle handoff prompt
            if self._pending_handoff_prompt:
                from harbor.models.trajectories import Step
                if self._linear_history:
                    self._split_trajectory_on_summarization(self._pending_handoff_prompt)
                else:
                    self._trajectory_steps.append(
                        Step(
                            step_id=len(self._trajectory_steps) + 1,
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            source="user",
                            message=self._pending_handoff_prompt,
                        )
                    )
                self._pending_handoff_prompt = None

            # Build trajectory message
            if self._save_raw_content_in_trajectory:
                message_content = llm_response.content
            else:
                message_parts = []
                if analysis:
                    message_parts.append(f"Analysis: {analysis}")
                if plan:
                    message_parts.append(f"Plan: {plan}")
                message_content = "\n".join(message_parts) if message_parts else ""

            # Update context
            self._context.n_input_tokens = chat.total_input_tokens
            self._context.n_output_tokens = chat.total_output_tokens
            self._context.n_cache_tokens = chat.total_cache_tokens
            self._context.cost_usd = chat.total_cost if chat.total_cost > 0 else None

            self._record_asciinema_marker(f"Episode {episode}: {len(commands)} commands")

            # Handle parsing errors
            if feedback and "ERROR:" in feedback:
                prompt = (
                    f"Previous response had parsing errors:\n{feedback}\n\n"
                    f"Please fix these issues and provide a proper "
                    f"{self._get_error_response_type()}."
                )
                cache_tokens_used = chat.total_cache_tokens - tokens_before_cache
                step_cost = chat.total_cost - cost_before
                self._record_step(
                    episode, llm_response, message_content, prompt,
                    tokens_before_input, tokens_before_output,
                    cache_tokens_used, step_cost, chat, is_error=True
                )
                continue

            # Execute commands
            timeout_occurred, terminal_output = await self._execute_commands(
                commands, self._session
            )

            was_pending_completion = self._pending_completion

            # Build observation
            if is_task_complete:
                if self._pending_completion:
                    observation = terminal_output
                else:
                    self._pending_completion = True
                    observation = self._get_completion_confirmation_message(terminal_output)
            else:
                self._pending_completion = False
                if feedback and "WARNINGS:" in feedback:
                    observation = (
                        f"Previous response had warnings:\n{feedback}\n\n"
                        f"{terminal_output}"
                    )
                else:
                    observation = terminal_output

            # Record step
            cache_tokens_used = chat.total_cache_tokens - tokens_before_cache
            step_cost = chat.total_cost - cost_before
            self._record_step_full(
                episode, commands, is_task_complete, llm_response,
                message_content, observation, tokens_before_input,
                tokens_before_output, cache_tokens_used, step_cost, chat,
                injection=step_injection,
                injection_rule_ids=step_injection_rule_ids,
                injection_decision_ids=step_injection_decision_ids,
            )

            # Dump trajectory
            self._dump_trajectory()

            # The trigger gate must observe completion intent before the loop
            # returns, otherwise final-acceptance retrieval can never fire.
            gate_decision = None
            if self._operation_triggers_enabled:
                self._accumulate_step(
                    step=episode + 2,
                    observation=observation,
                    analysis=analysis,
                    plan=plan,
                    commands=commands,
                )
                gate_decision = await self._evaluate_trigger_gate(
                    step_count=episode + 2,
                    observation=observation,
                    analysis=analysis or "",
                    plan=plan or "",
                    commands=commands,
                    lifecycle_stage=("submission" if is_task_complete else "running"),
                )

            # Check task completion
            if is_task_complete:
                if was_pending_completion:
                    if gate_decision and gate_decision.retrieve_hits:
                        prompt = observation
                        continue
                    logger.info(
                        f"Task complete. Working memory: {len(self._working_memory)} entries, "
                        f"{self._memory_trigger_count} triggers, "
                        f"{self._injection_count} injections, "
                        f"{self._no_intervention_count} no-interventions, "
                        f"{self._maintenance_only_count} maintenance-only"
                    )
                    self._record_undelivered_injection_warning(
                        "task_loop_closed"
                    )
                    return episode + 1
                else:
                    prompt = observation
                    continue

            # === MEMORY: accumulate full step and check trigger ===
            prompt = observation

        self._record_undelivered_injection_warning("max_turns_exhausted")
        return self._n_episodes

    # -----------------------------------------------------------------
    # Step recording
    # -----------------------------------------------------------------

    def _record_step(
        self, episode, llm_response, message_content, observation,
        tokens_before_input, tokens_before_output, cache_tokens_used,
        step_cost, chat, is_error=False
    ):
        """Record an error step in the trajectory."""
        from harbor.models.trajectories import Step, Observation, ObservationResult, Metrics

        self._trajectory_steps.append(
            Step(
                step_id=len(self._trajectory_steps) + 1,
                timestamp=datetime.now(timezone.utc).isoformat(),
                source="agent",
                model_name=self._model_name,
                message=llm_response.content,
                reasoning_content=llm_response.reasoning_content,
                observation=Observation(
                    results=[ObservationResult(content=observation)]
                ),
                metrics=Metrics(
                    prompt_tokens=(
                        chat.total_input_tokens - tokens_before_input
                        if llm_response.usage else None
                    ),
                    completion_tokens=(
                        chat.total_output_tokens - tokens_before_output
                        if llm_response.usage else None
                    ),
                    reasoning_tokens=(
                        llm_response.usage.reasoning_tokens
                        if llm_response.usage else None
                    ),
                    cached_tokens=cache_tokens_used if cache_tokens_used > 0 else None,
                    cost_usd=step_cost if step_cost > 0 else None,
                    prompt_token_ids=llm_response.prompt_token_ids,
                    completion_token_ids=llm_response.completion_token_ids,
                    logprobs=llm_response.logprobs,
                ),
            )
        )

    def _record_step_full(
        self, episode, commands, is_task_complete, llm_response,
        message_content, observation, tokens_before_input,
        tokens_before_output, cache_tokens_used, step_cost, chat,
        injection: str | None = None,
        injection_rule_ids: tuple[str, ...] = (),
        injection_decision_ids: tuple[str, ...] = (),
    ):
        """Record a full step in the trajectory."""
        from harbor.models.trajectories import (
            Step, Observation, ObservationResult, Metrics, ToolCall
        )

        tool_calls = None
        observation_results = []

        if not self._save_raw_content_in_trajectory:
            tool_calls_list = []
            if commands:
                for i, cmd in enumerate(commands):
                    tool_call_id = f"call_{episode}_{i + 1}"
                    tool_calls_list.append(
                        ToolCall(
                            tool_call_id=tool_call_id,
                            function_name="bash_command",
                            arguments={
                                "keystrokes": cmd.keystrokes,
                                "duration": cmd.duration_sec,
                            },
                        )
                    )
            if tool_calls_list:
                tool_calls = tool_calls_list

            if observation:
                observation_results.append(ObservationResult(content=observation))
        else:
            if observation:
                observation_results.append(ObservationResult(content=observation))

        # Build metadata with injection info
        extra = {}
        if injection:
            extra["memory_context"] = injection
            extra["memory_trigger_rule_ids"] = list(injection_rule_ids)
            extra["memory_trigger_decision_ids"] = list(injection_decision_ids)
        if is_task_complete:
            extra["task_complete"] = True

        self._trajectory_steps.append(
            Step(
                step_id=len(self._trajectory_steps) + 1,
                timestamp=datetime.now(timezone.utc).isoformat(),
                source="agent",
                model_name=self._model_name,
                message=message_content if not self._save_raw_content_in_trajectory else llm_response.content,
                reasoning_content=llm_response.reasoning_content,
                tool_calls=tool_calls,
                observation=Observation(results=observation_results) if observation_results else None,
                extra=extra if extra else None,
                metrics=Metrics(
                    prompt_tokens=(
                        chat.total_input_tokens - tokens_before_input
                        if llm_response.usage else None
                    ),
                    completion_tokens=(
                        chat.total_output_tokens - tokens_before_output
                        if llm_response.usage else None
                    ),
                    reasoning_tokens=(
                        llm_response.usage.reasoning_tokens
                        if llm_response.usage else None
                    ),
                    cached_tokens=cache_tokens_used if cache_tokens_used > 0 else None,
                    cost_usd=step_cost if step_cost > 0 else None,
                    prompt_token_ids=llm_response.prompt_token_ids,
                    completion_token_ids=llm_response.completion_token_ids,
                    logprobs=llm_response.logprobs,
                ),
            )
        )

    # -----------------------------------------------------------------
    # Container snapshot
    # -----------------------------------------------------------------

    async def _save_container_snapshot(self, step_count: int) -> None:
        """Export current container state as sqsh file for RL rollout acceleration."""
        try:
            container_name = getattr(self._environment, '_container_name', None)
            if not container_name:
                return

            sqsh_path = self._snapshot_dir / f"snapshot_step_{step_count:04d}.sqsh"
            logger.info(f"[Step {step_count}] Saving container snapshot to {sqsh_path}...")

            import asyncio
            data_dir = getattr(self._environment, '_data_dir', '')
            env = {**__import__('os').environ, "ENROOT_DATA_PATH": str(data_dir)}
            proc = await asyncio.create_subprocess_exec(
                "enroot", "export", "-f", "-o", str(sqsh_path), container_name,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=300)

            if proc.returncode == 0:
                size_gb = sqsh_path.stat().st_size / 1e9
                logger.info(f"[Step {step_count}] Snapshot saved ({size_gb:.1f} GB)")
            else:
                logger.warning(f"[Step {step_count}] Snapshot failed: {stderr.decode()[:200]}")
        except Exception as e:
            logger.warning(f"[Step {step_count}] Snapshot error: {e}")

    # -----------------------------------------------------------------
    # Memory trajectory logging
    # -----------------------------------------------------------------

    def _record_memory_step(
        self,
        trigger_step: int,
        step_count: int,
        observation: str,
        result: SessionMemoryResult | None,
        error: str | None = None,
        trigger_decision: TriggerDecision | None = None,
        execution_outcome: str | None = None,
    ) -> None:
        """Record a memory agent invocation in the trajectory."""
        entry = {
            "step_id": len(self._memory_trajectory_steps) + 1,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "trigger_step": trigger_step,
            "step_count": step_count,
            "observation_len": len(observation),
        }
        if trigger_decision is not None:
            entry["trigger_decision"] = {
                "decision_id": trigger_decision.decision_id,
                "construct": [hit.rule_id for hit in trigger_decision.construct_hits],
                "retrieve": [hit.rule_id for hit in trigger_decision.retrieve_hits],
                "construct_tiers": [hit.target_tier.value for hit in trigger_decision.construct_hits],
                "retrieve_tiers": [hit.target_tier.value for hit in trigger_decision.retrieve_hits],
                "disabled": [
                    {"rule_id": hit.rule_id, "tier": hit.target_tier.value}
                    for hit in trigger_decision.disabled_hits
                ],
                "suppression": list(trigger_decision.suppression_reasons),
                "no_action": trigger_decision.no_action,
            }
        if execution_outcome is not None:
            entry["execution_outcome"] = execution_outcome

        if result:
            working_memory = getattr(self, "_working_memory", None)
            entry["operations"] = [
                {
                    "action": op.action,
                    "memory_id": op.memory_id,
                    "content": op.content,
                    "success": op.success,
                    "error": op.error,
                    "metadata": op.metadata,
                }
                for op in result.operations
            ]
            entry["should_inject"] = result.should_inject
            entry["context_for_action"] = result.context_for_action or ""
            entry["retrieval_selection"] = {
                "candidate_memory_ids": result.candidate_memory_ids,
                "candidate_memory_types": result.candidate_memory_types,
                "candidate_memory_tiers": result.candidate_memory_tiers,
                "selected_memory_ids": result.selected_memory_ids,
                "selected_memory_types": result.selected_memory_types,
                "selected_memory_tiers": result.selected_memory_tiers,
                "selected_memory_contents": result.selected_memory_contents,
                "selected_injections": result.selected_injections,
                "selections": [
                    {
                        "memory_id": memory_id,
                        "memory_type": memory_type,
                        "memory_tier": memory_tier,
                        "memory_content": memory_content,
                        "injection": injection,
                    }
                    for memory_id, memory_type, memory_tier, memory_content, injection in zip(
                        result.selected_memory_ids,
                        result.selected_memory_types,
                        result.selected_memory_tiers,
                        result.selected_memory_contents,
                        result.selected_injections,
                    )
                ],
                "trigger_rule_ids": (
                    [hit.rule_id for hit in trigger_decision.retrieve_hits]
                    if trigger_decision is not None else []
                ),
                "injected_content": result.context_for_action or "",
                "status": result.injection_status,
            }
            entry["raw_response_phase1"] = result.raw_response_phase1 or ""
            entry["raw_response_phase2"] = result.raw_response_phase2 or ""
            entry["reasoning_phase1"] = result.reasoning_phase1 or ""
            entry["reasoning_phase2"] = result.reasoning_phase2 or ""
            entry["user_prompt_phase1"] = result.user_prompt_phase1 or ""
            entry["user_prompt_phase2"] = result.user_prompt_phase2 or ""
            entry["phase2_family_results"] = result.phase2_family_results
            entry["observation"] = observation or ""
            entry["model_calls"] = result.model_calls or []
            entry["errors"] = result.errors or []
            entry["metrics"] = {
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "reasoning_tokens": result.reasoning_tokens,
                "visible_completion_tokens": result.visible_completion_tokens,
                "cache_tokens": result.cache_tokens,
                "cost_usd": result.cost_usd,
                "latency_sec": result.latency_sec,
            }
            entry["memory_snapshot"] = {
                "working_memory": {
                    "working_memory": working_memory.status if working_memory else "",
                    "knowledge_count": len(working_memory.knowledge) if working_memory else 0,
                    "procedural_count": len(working_memory.procedural) if working_memory else 0,
                    "profile_count": len(
                        getattr(self._working_memory_agent, "profiles", ())
                    ),
                    "working_status_count": len(
                        self._working_memory_agent.working_statuses
                    ),
                },
                "ltm": {
                    "backend": "sqlite" if self._ltm_enabled else "disabled",
                    "record_count": (
                        self._ltm_service.repository.count()
                        if self._ltm_service is not None else 0
                    ),
                },
            }
        else:
            entry["error"] = error

        self._memory_trajectory_steps.append(entry)

    def save_memory(self, path: str) -> None:
        """Save memory bank and trajectory to files."""
        from pathlib import Path as P
        p = P(path)
        p.parent.mkdir(parents=True, exist_ok=True)

        # Trigger mode owns only the session bank. Cross-session memory is
        # already committed to the lane SQLite database and never memory.json.
        working_path = p.parent / "working_memory.json"
        working_path.write_text(
            json.dumps(self._working_memory_agent.to_dict(), indent=2),
            encoding="utf-8",
        )

        # Keep the crash-resilient stream beside the final Memory artifacts as
        # well as in the live Action log directory where it is appended.
        trigger_audit_output = p.parent / "trigger_events.jsonl"
        live_audit_path = getattr(self, "_trigger_audit_path", None)
        if live_audit_path is not None and live_audit_path.exists():
            try:
                if live_audit_path.resolve() != trigger_audit_output.resolve():
                    import shutil

                    shutil.copyfile(live_audit_path, trigger_audit_output)
            except Exception as exc:  # noqa: BLE001 - Memory save remains usable
                self._trigger_audit_write_error_count += 1
                logger.warning("Failed to copy Trigger audit stream: %s", exc)

        # Save memory trajectory
        traj_path = p.parent / "trajectory_memory.json"
        audit_summary = self._trigger_audit_summary()
        traj_data = {
            "schema_version": "memory-trajectory-v4",
            "memory_model_name": self._memory_llm._model_name if self._memory_llm else "unknown",
            "trigger_config": {
                "operation_triggers": self._operation_triggers_enabled,
                "session_memory": self._session_memory_enabled,
                "ltm_enabled": getattr(self, "_ltm_enabled", False),
                "trigger_policy": self._trigger_policy,
                "trigger_audit_file": trigger_audit_output.name,
            },
            "summary": {
                "total_triggers": self._memory_trigger_count,
                "total_operations": self._memory_operation_count,
                "total_injections": self._injection_count,
                # Backward-compatible alias: no-op now means Phase 2 explicitly
                # returned no_intervention; maintenance-only is never included.
                "total_noops": self._no_intervention_count,
                "total_no_interventions": self._no_intervention_count,
                "total_maintenance_only": self._maintenance_only_count,
                "total_trigger_no_actions": self._trigger_no_action_count,
                "total_warnings": self._memory_warning_count,
                "final_working_memory_size": len(self._working_memory),
                "final_profile_count": len(
                    getattr(self._working_memory_agent, "profiles", ())
                ),
                "final_working_status_count": len(
                    self._working_memory_agent.working_statuses
                ),
                "final_ltm_size": (
                    self._ltm_service.repository.count()
                    if getattr(self, "_ltm_service", None) is not None else 0
                ),
                "ltm_metrics": (
                    dict(self._ltm_service.metrics)
                    if getattr(self, "_ltm_service", None) is not None else {}
                ),
                "model_call_count": self._memory_model_call_count,
                "prompt_tokens": self._memory_prompt_tokens,
                "completion_tokens": self._memory_completion_tokens,
                "reasoning_tokens": self._memory_reasoning_tokens,
                "visible_completion_tokens": self._memory_visible_completion_tokens,
                "cache_tokens": self._memory_cache_tokens,
                **audit_summary,
            },
            "steps": self._memory_trajectory_steps,
        }
        if self._trigger_engine is not None:
            traj_data["trigger_gate"] = self._trigger_engine.snapshot()
        traj_data["working_memory"] = self._session_memory_controller.snapshot()
        traj_path.write_text(json.dumps(traj_data, indent=2, default=str))

    def get_memory_stats(self) -> dict:
        """Get memory statistics."""
        return {
            "memory_size": len(self._working_memory),
            "knowledge_count": len(self._working_memory.knowledge),
            "procedural_count": len(self._working_memory.procedural),
            "trigger_count": self._memory_trigger_count,
            "operation_count": self._memory_operation_count,
            "injection_count": self._injection_count,
            # Canonical split metrics for experiment analysis.
            "noop_count": self._no_intervention_count,
            "no_intervention_count": self._no_intervention_count,
            "maintenance_only_count": self._maintenance_only_count,
            "trigger_no_action_count": self._trigger_no_action_count,
            "error_count": self._memory_error_count,
            "warning_count": self._memory_warning_count,
            "input_tokens": self._memory_prompt_tokens,
            "output_tokens": self._memory_completion_tokens,
            "reasoning_tokens": self._memory_reasoning_tokens,
            "visible_output_tokens": self._memory_visible_completion_tokens,
            "cache_tokens": self._memory_cache_tokens,
            "model_call_count": self._memory_model_call_count,
            "cost_usd": self._memory_cost_usd,
            "latency_sec": self._memory_latency_sec,
            "operation_triggers": self._operation_triggers_enabled,
            "session_memory": self._session_memory_enabled,
            "ltm_enabled": getattr(self, "_ltm_enabled", False),
            "working_memory_size": len(self._working_memory),
            "ltm_memory_size": (
                self._ltm_service.repository.count()
                if getattr(self, "_ltm_service", None) is not None else 0
            ),
            "ltm_metrics": (
                dict(self._ltm_service.metrics)
                if getattr(self, "_ltm_service", None) is not None else {}
            ),
            "trigger_gate_decisions": (
                len(self._trigger_engine.decision_log)
                if self._trigger_engine is not None
                else 0
            ),
            "trigger_audit": self._trigger_audit_summary(),
            "issue_classifier_metrics": (
                dict(self._trigger_engine.classifier_metrics)
                if self._trigger_engine is not None else {}
            ),
            "working_memory_metrics": dict(
                self._session_memory_controller.metrics
            ),
        }
