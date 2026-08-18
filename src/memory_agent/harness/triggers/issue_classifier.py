"""LLM semantic confirmation for disputed Issue Types."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

from .issue_classifier_prompts import ISSUE_CLASSIFIER_SYSTEM, ISSUE_CLASSIFIER_TOOLS
from .models import IssueAssessment, IssueCandidate


@dataclass(frozen=True)
class IssueClassificationResult:
    assessments: tuple[IssueAssessment, ...]
    metrics: dict
    error: str | None = None


class IssueClassifier:
    """One structured LLM call; invalid or failed output rejects all candidates."""

    def __init__(self, llm) -> None:
        self.llm = llm

    @staticmethod
    def _tool(call) -> tuple[str | None, dict]:
        if hasattr(call, "function"):
            name = call.function.name
            arguments = call.function.arguments
        else:
            name = getattr(call, "name", None)
            arguments = (
                getattr(call, "args", None)
                or getattr(call, "arguments", None)
                or {}
            )
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        return name, arguments

    @staticmethod
    def _metrics(response, latency: float) -> dict:
        usage = getattr(response, "usage", None)
        return {
            "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
            "reasoning_tokens": int(getattr(usage, "reasoning_tokens", 0) or 0),
            "cache_tokens": int(getattr(usage, "cache_tokens", 0) or 0),
            "cost_usd": float(getattr(usage, "cost_usd", 0.0) or 0.0),
            "latency_sec": latency,
            "model_call_count": 1,
        }

    async def classify(
        self, candidates: tuple[IssueCandidate, ...]
    ) -> IssueClassificationResult:
        if not candidates:
            return IssueClassificationResult((), {}, None)
        prompt = json.dumps(
            {"issue_candidates": [item.to_dict() for item in candidates]},
            ensure_ascii=False,
            indent=2,
        )
        started = time.perf_counter()
        try:
            response = await self.llm.call(
                prompt=prompt,
                system=ISSUE_CLASSIFIER_SYSTEM,
                tools=ISSUE_CLASSIFIER_TOOLS,
            )
            metrics = self._metrics(response, time.perf_counter() - started)
            calls = list(getattr(response, "tool_calls", None) or [])
            if len(calls) != 1:
                raise ValueError("classifier must call exactly one tool")
            name, arguments = self._tool(calls[0])
            if name != "classify_issue_candidates":
                raise ValueError(f"unexpected classifier tool: {name}")
            rows = arguments.get("assessments")
            if not isinstance(rows, list):
                raise ValueError("classifier assessments must be a list")
            by_id = {item.candidate_id: item for item in candidates}
            if {row.get("candidate_id") for row in rows} != set(by_id):
                raise ValueError("classifier must assess every candidate exactly once")
            if len(rows) != len(by_id):
                raise ValueError("classifier returned duplicate candidate assessments")
            assessments: list[IssueAssessment] = []
            for row in rows:
                candidate = by_id[row["candidate_id"]]
                confirmed = bool(row.get("confirmed"))
                confirmed_type = row.get("confirmed_type")
                evidence = tuple(
                    str(item).strip()
                    for item in (row.get("supporting_evidence") or [])
                    if str(item).strip()
                )
                if confirmed and (
                    confirmed_type != candidate.candidate_type or not evidence
                ):
                    raise ValueError("confirmed assessment requires matching type and evidence")
                supplied = "\n".join(candidate.evidence_spans).casefold()
                if confirmed and any(
                    item.casefold() not in supplied for item in evidence
                ):
                    raise ValueError("supporting evidence must quote candidate evidence")
                if not confirmed:
                    confirmed_type = None
                    evidence = ()
                assessments.append(IssueAssessment(
                    candidate_id=candidate.candidate_id,
                    confirmed=confirmed,
                    confirmed_type=confirmed_type,
                    reason=str(row.get("reason") or "").strip(),
                    supporting_evidence=evidence,
                ))
            return IssueClassificationResult(tuple(assessments), metrics, None)
        except Exception as exc:  # fail closed; Action Agent must continue
            return IssueClassificationResult(
                assessments=tuple(
                    IssueAssessment(
                        candidate_id=item.candidate_id,
                        confirmed=False,
                        confirmed_type=None,
                        reason="classifier_error_fail_closed",
                    )
                    for item in candidates
                ),
                metrics=(
                    self._metrics(response, time.perf_counter() - started)
                    if "response" in locals() else {
                        "latency_sec": time.perf_counter() - started,
                        "model_call_count": 1,
                    }
                ),
                error=f"{type(exc).__name__}: {exc}",
            )
