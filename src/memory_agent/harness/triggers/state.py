"""Session-scoped state ownership and lifecycle cleanup."""

from __future__ import annotations

from .correlator import EventCorrelator
from .models import IssueLifecycle, SessionTriggerState, StateTransition, TriggerContext, TriggerSignals


class TriggerStateManager:
    def __init__(
        self,
        session_id: str,
        task_id: str,
        *,
        repeat_threshold: int = 2,
        ephemeral_ttl_steps: int = 2,
        max_open_issues: int = 128,
    ) -> None:
        self.state = SessionTriggerState(session_id=session_id, task_id=task_id)
        self.correlator = EventCorrelator(repeat_threshold)
        self.ephemeral_ttl_steps = ephemeral_ttl_steps
        self.max_open_issues = max_open_issues

    def update(
        self,
        context: TriggerContext,
        signals: TriggerSignals,
        *,
        confirmed_issue_types: frozenset[str] | None = None,
    ) -> tuple[StateTransition, ...]:
        transitions = self.correlator.update(
            self.state,
            context,
            signals,
            confirmed_issue_types=confirmed_issue_types,
        )
        self._expire_ephemeral(context.step)
        self._bound_issue_count()
        return tuple(transitions)

    def _expire_ephemeral(self, step: int) -> None:
        transient = {"source_blocked", "unresolved_boundary"}
        for issue in self.state.issues.values():
            if issue.issue_type not in transient:
                continue
            if issue.lifecycle_state not in {
                IssueLifecycle.OBSERVED,
                IssueLifecycle.PENDING_EVIDENCE,
            }:
                continue
            if step - issue.last_updated_step >= self.ephemeral_ttl_steps:
                issue.lifecycle_state = IssueLifecycle.CLOSED
                issue.revision += 1

    def _bound_issue_count(self) -> None:
        if len(self.state.issues) <= self.max_open_issues:
            return
        removable = sorted(
            (
                issue for issue in self.state.issues.values()
                if issue.lifecycle_state in {IssueLifecycle.CLOSED, IssueLifecycle.VERIFIED_RESOLVED}
            ),
            key=lambda issue: issue.last_updated_step,
        )
        for issue in removable:
            if len(self.state.issues) <= self.max_open_issues:
                break
            self.state.issues.pop(issue.issue_id, None)

    def close(self) -> None:
        for issue in self.state.issues.values():
            if issue.lifecycle_state != IssueLifecycle.VERIFIED_RESOLVED:
                issue.lifecycle_state = IssueLifecycle.CLOSED
                issue.revision += 1
        self.state.lifecycle_stage = "closed"
