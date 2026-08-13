"""Normalize runtime inputs into deterministic candidate signals."""

from __future__ import annotations

import re

from .models import TriggerContext, TriggerSignals
from .patterns import PatternRegistry
from .signatures import action_signature, command_signature, failure_fingerprint, subject_key


class SignalExtractor:
    SCOPES = ("task", "observation", "analysis", "plan", "commands", "evaluator")

    def __init__(self, patterns: PatternRegistry) -> None:
        self.patterns = patterns

    @staticmethod
    def _acceptance_evidence(*texts: str) -> tuple[str, ...]:
        """Extract deterministic acceptance facts, not whole noisy observations."""
        evidence: list[str] = []
        page_patterns = (
            r"\b(?:textpages|number\s+of\s+pages|page\s+count)\s*[:=]?\s*(\d+)\b",
            r"\b(\d+)\s+pages?\b",
            r"\b(\d+)\s*页\b",
        )
        for text in texts:
            for pattern in page_patterns:
                for match in re.finditer(pattern, text or "", re.I):
                    evidence.append(f"page_count:{int(match.group(1))}")
            for match in re.finditer(
                r"\b(?:file\s*name|filename)\s*[:=]\s*['\"]?([^\s'\";,]+)",
                text or "",
                re.I,
            ):
                evidence.append(f"filename:{match.group(1).lower()}")
            for match in re.finditer(
                r"\bmissing\s+(?:required\s+)?(?:field|item)\s*[:=]?\s*['\"]?([\w.-]+)",
                text or "",
                re.I,
            ):
                evidence.append(f"missing_field:{match.group(1).lower()}")
            if re.search(r"\bvalidation\s+(?:failed|failure)\b|验证失败|校验失败", text or "", re.I):
                evidence.append("validation_result:failed")
        return tuple(dict.fromkeys(evidence))

    @staticmethod
    def _acceptance_conflicts(
        task_description: str, acceptance_evidence: tuple[str, ...]
    ) -> tuple[str, ...]:
        """Return only direct contradictions with explicit task constraints."""
        required_pages = {
            int(match.group(1))
            for match in re.finditer(
                r"\bexactly\s+(\d+)\s*(?:-|\s)?pages?\b",
                task_description or "",
                re.I,
            )
        }
        observed_pages = {
            int(item.partition(":")[2])
            for item in acceptance_evidence
            if item.startswith("page_count:")
        }
        conflicts = [
            f"page_count_mismatch:{required}->{observed}"
            for required in sorted(required_pages)
            for observed in sorted(observed_pages)
            if required != observed
        ]
        return tuple(conflicts)

    def extract(self, context: TriggerContext) -> TriggerSignals:
        scoped_text = {
            "task": context.task_description,
            "observation": context.observation,
            "analysis": context.analysis,
            "plan": context.plan,
            "commands": "\n".join(context.commands),
            "evaluator": context.evaluator_feedback,
        }
        scoped: dict[str, dict[str, tuple[str, ...]]] = {}
        combined: dict[str, list[str]] = {name: [] for name in self.patterns.patterns}
        for scope, text in scoped_text.items():
            scoped[scope] = {}
            for name in self.patterns.patterns:
                found = self.patterns.find(name, text)
                scoped[scope][name] = found
                combined[name].extend(found)

        subject = subject_key(
            context.observation,
            context.plan,
            "\n".join(context.commands),
            context.task_description,
        )
        command = command_signature(context.commands)
        acceptance_evidence = self._acceptance_evidence(
            context.observation,
            context.evaluator_feedback,
        )
        return TriggerSignals(
            matches={name: tuple(values) for name, values in combined.items()},
            scoped_matches=scoped,
            failure_fingerprint=failure_fingerprint(
                context.observation, command, subject
            ),
            command_signature=command,
            plan_signature=action_signature(context.plan),
            subject_key=subject,
            # Only tool/runtime/evaluator observations qualify. Agent analysis
            # and plans are intentions or claims, not direct completion proof.
            acceptance_evidence=acceptance_evidence,
            acceptance_conflicts=self._acceptance_conflicts(
                context.task_description,
                acceptance_evidence,
            ),
            nonzero_exit=bool(
                re.search(r"\b(?:exit code|return code)\s*[1-9]\d*\b", context.observation, re.I)
            ),
        )
