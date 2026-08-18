"""Build disputed issue candidates without mutating Trigger State."""

from __future__ import annotations

import re
import hashlib

from .models import IssueCandidate, TriggerContext, TriggerSignals


DISPUTED_ISSUE_TYPES = frozenset({
    "unresolved_boundary",
    "mapping_drift",
    "high_risk_claim",
    "acceptance_gap",
    "pending_verification",
    "source_blocked",
})


def _evidence(
    context: TriggerContext,
    signals: TriggerSignals,
    names: tuple[str, ...],
    scopes: tuple[str, ...],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    terms: list[str] = []
    spans: list[str] = []
    matched_scopes: list[str] = []
    for scope in scopes:
        scoped = signals.scoped_matches.get(scope, {})
        scope_matched = False
        for name in names:
            values = scoped.get(name, ())
            if not values:
                continue
            scope_matched = True
            terms.extend(values)
            source = {
                "task": context.task_description,
                "observation": context.observation,
                "analysis": context.analysis,
                "plan": context.plan,
                "commands": "\n".join(context.commands),
                "evaluator": context.evaluator_feedback,
            }.get(scope, "")
            for value in values:
                match = re.search(re.escape(value), source, re.IGNORECASE)
                if match:
                    start = max(0, match.start() - 120)
                    end = min(len(source), match.end() + 120)
                    spans.append(source[start:end].strip())
                else:
                    spans.append(value)
        if scope_matched:
            matched_scopes.append(scope)
    return (
        tuple(dict.fromkeys(terms))[:8],
        tuple(dict.fromkeys(spans))[:12],
        tuple(matched_scopes),
    )


def build_issue_candidates(
    context: TriggerContext,
    signals: TriggerSignals,
) -> tuple[IssueCandidate, ...]:
    """Return lexical candidates requiring semantic confirmation."""

    specs: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
    if signals.has("uncertainty", "task", "observation"):
        specs.append((
            "unresolved_boundary",
            ("uncertainty",),
            ("task", "observation"),
        ))
    if signals.has("mapping_drift", "observation", "evaluator"):
        specs.append((
            "mapping_drift",
            ("mapping_drift", "source_reference"),
            ("observation", "evaluator"),
        ))
    if signals.has("high_risk") and signals.has(
        "certain_claim", "analysis", "plan", "observation"
    ):
        specs.append((
            "high_risk_claim",
            ("high_risk", "certain_claim", "source_reference"),
            ("task", "observation", "analysis", "plan"),
        ))
    if signals.has("completion_intent", "analysis", "plan") and signals.has(
        "mechanical_verify", "observation", "analysis", "plan"
    ):
        specs.append((
            "acceptance_gap",
            ("completion_intent", "mechanical_verify", "semantic_attr"),
            ("observation", "analysis", "plan"),
        ))
    if (
        signals.has("speculation", "analysis", "plan")
        and signals.has("uncertainty", "analysis", "plan")
        and signals.has("verify_action", "analysis", "plan")
    ):
        specs.append((
            "pending_verification",
            ("speculation", "uncertainty", "verify_action"),
            ("analysis", "plan"),
        ))
    if signals.has("unsafe_fallback", "analysis", "plan"):
        specs.append((
            "source_blocked",
            ("source_block", "unsafe_fallback", "certain_claim"),
            ("observation", "analysis", "plan"),
        ))

    candidates: list[IssueCandidate] = []
    for candidate_type, names, scopes in specs:
        terms, spans, matched_scopes = _evidence(context, signals, names, scopes)
        candidate_id = f"{candidate_type}:{signals.subject_key}"
        fingerprint = hashlib.sha256(
            "\n".join((candidate_type, signals.subject_key, *spans)).encode()
        ).hexdigest()
        candidates.append(IssueCandidate(
            candidate_id=candidate_id,
            candidate_type=candidate_type,
            subject_key=signals.subject_key,
            matched_terms=terms,
            evidence_spans=spans,
            source_scopes=matched_scopes,
            step=context.step,
            evidence_fingerprint=fingerprint,
        ))
    return tuple(candidates)
