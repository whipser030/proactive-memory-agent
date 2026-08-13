"""Exact-content deduplication for trigger-gated working-memory saves."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Literal

from ...memory.universal_memory import MemoryEntry, UniversalMemory


MemoryType = Literal["knowledge", "procedural"]


@dataclass(frozen=True)
class DeduplicatedSave:
    """Result of one exact-content working-memory save."""

    memory_id: str
    created: bool


def _content_fingerprint(content: str) -> str:
    normalized = " ".join(content.lower().split())
    return hashlib.sha1(normalized.encode()).hexdigest()[:16]


def _unique(values: list[Any]) -> list[Any]:
    seen: set[str] = set()
    result: list[Any] = []
    for value in values:
        marker = json.dumps(value, ensure_ascii=False, sort_keys=True)
        if marker in seen:
            continue
        seen.add(marker)
        result.append(value)
    return result


def _provenance_values(
    metadata: dict[str, Any], plural_key: str, singular_key: str
) -> list[Any]:
    values = list(metadata.get(plural_key) or [])
    singular = metadata.get(singular_key)
    if singular is not None:
        values.append(singular)
    return values


def _merge_duplicate_metadata(
    entry: MemoryEntry,
    incoming: dict[str, Any],
    fingerprint: str,
) -> None:
    """Merge new provenance into an existing exact-content entry."""
    merged = dict(entry.metadata)
    for key, value in incoming.items():
        if key not in merged:
            merged[key] = value

    list_keys = (
        "evidence_step_ids",
        "issue_ids",
        "subject_keys",
        "trigger_rule_ids",
        "recommended_actions",
        "target_tiers",
        "trigger_observations",
    )
    for key in list_keys:
        values = list(merged.get(key) or []) + list(incoming.get(key) or [])
        if values:
            merged[key] = _unique(values)

    source_event_ids = _unique(
        _provenance_values(entry.metadata, "source_event_ids", "source_event_id")
        + _provenance_values(incoming, "source_event_ids", "source_event_id")
    )
    if source_event_ids:
        merged["source_event_ids"] = source_event_ids
        merged["source_event_id"] = (
            source_event_ids[0] if len(source_event_ids) == 1 else None
        )

    source_step_ids = _unique(
        _provenance_values(entry.metadata, "source_step_ids", "source_step_id")
        + _provenance_values(incoming, "source_step_ids", "source_step_id")
    )
    if source_step_ids:
        merged["source_step_ids"] = source_step_ids
        merged["source_step_id"] = (
            source_step_ids[0] if len(source_step_ids) == 1 else None
        )

    merged["content_fingerprint"] = fingerprint
    merged["deduplicated_save_count"] = int(
        entry.metadata.get("deduplicated_save_count", 0)
    ) + 1
    entry.metadata = merged


def save_deduplicated_working_memory(
    memory: UniversalMemory,
    memory_type: MemoryType,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> DeduplicatedSave:
    """Save once per normalized content within one WM memory type.

    Exact duplicates reuse the existing ID and merge provenance. Knowledge and
    procedural entries remain separate. Different content is always saved as a
    new entry so revisions keep the existing save-before-delete behavior.
    """
    incoming = dict(metadata or {})
    fingerprint = _content_fingerprint(content)
    entries = memory.knowledge if memory_type == "knowledge" else memory.procedural

    for entry in entries:
        existing_fingerprint = entry.metadata.get("content_fingerprint")
        if existing_fingerprint is None:
            existing_fingerprint = _content_fingerprint(entry.content)
        if existing_fingerprint != fingerprint:
            continue
        _merge_duplicate_metadata(entry, incoming, fingerprint)
        return DeduplicatedSave(memory_id=entry.id, created=False)

    incoming.setdefault("content_fingerprint", fingerprint)
    if memory_type == "knowledge":
        memory_id = memory.save_knowledge(content, metadata=incoming)
    else:
        memory_id = memory.save_procedural(content, metadata=incoming)
    return DeduplicatedSave(memory_id=memory_id, created=True)
