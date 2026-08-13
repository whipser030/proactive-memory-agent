"""Deterministic, step-aware compaction for old terminal observations."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, floor


TRUNCATION_MARKER = "[... staged tool result truncation"
TOOL_RESULT_MARKERS = (
    "New Terminal Output:\n",
    "Current terminal state:\n",
    "Current Terminal Output:\n",
)


@dataclass(frozen=True)
class StagedCompactionResult:
    messages: list[dict]
    triggered: bool
    prefix_step_count: int
    retained_step_count: int
    truncated_result_count: int
    omitted_bytes: int


def compact_old_tool_results(
    messages: list[dict],
    *,
    current_tokens: int,
    context_limit: int,
    trigger_ratio: float = 0.50,
    compact_prefix_ratio: float = 0.60,
    max_result_bytes: int = 10_000,
    force: bool = False,
) -> StagedCompactionResult:
    """Trim only tool-result payloads in the oldest complete step prefix.

    A Terminus2 step is the atomic ``user observation + assistant response``
    pair stored by ``Chat``. The pending prompt is deliberately absent from
    ``messages`` and is therefore always protected with the newest tail.
    """
    copied = [dict(message) for message in messages]
    completed_steps = len(copied) // 2
    prefix_steps = floor(completed_steps * compact_prefix_ratio)
    retained_steps = completed_steps - prefix_steps
    # ``ceil`` ensures compaction starts only after the configured fraction is
    # actually reached (for example, 50/101 tokens is still below 50%).
    threshold = ceil(context_limit * trigger_ratio)
    triggered = force or (context_limit > 0 and current_tokens >= threshold)
    if not triggered or prefix_steps <= 0:
        return StagedCompactionResult(
            copied, triggered, prefix_steps, retained_steps, 0, 0
        )

    truncated = 0
    omitted = 0
    for message_index in range(0, prefix_steps * 2, 2):
        message = copied[message_index]
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if not isinstance(content, str) or TRUNCATION_MARKER in content:
            continue
        compacted, omitted_for_message = _compact_tool_result_payload(
            content, max_result_bytes=max_result_bytes
        )
        if omitted_for_message <= 0:
            continue
        message["content"] = compacted
        truncated += 1
        omitted += omitted_for_message

    return StagedCompactionResult(
        copied, triggered, prefix_steps, retained_steps, truncated, omitted
    )


def _compact_tool_result_payload(
    content: str, *, max_result_bytes: int
) -> tuple[str, int]:
    marker_index = -1
    marker = ""
    for candidate in TOOL_RESULT_MARKERS:
        candidate_index = content.find(candidate)
        if candidate_index >= 0 and (marker_index < 0 or candidate_index < marker_index):
            marker_index = candidate_index
            marker = candidate
    if marker_index < 0:
        return content, 0

    payload_start = marker_index + len(marker)
    prefix = content[:payload_start]
    payload = content[payload_start:]
    payload_bytes = payload.encode("utf-8")
    if len(payload_bytes) <= max_result_bytes:
        return content, 0

    half = max_result_bytes // 2
    head = payload_bytes[:half].decode("utf-8", errors="ignore")
    tail = payload_bytes[-half:].decode("utf-8", errors="ignore")
    retained = len(head.encode("utf-8")) + len(tail.encode("utf-8"))
    omitted = len(payload_bytes) - retained
    notice = (
        "\n[... staged tool result truncation; "
        f"original_bytes={len(payload_bytes)}; retained_bytes={retained}; "
        f"omitted_bytes={omitted} ...]\n"
    )
    return f"{prefix}{head}{notice}{tail}", omitted
