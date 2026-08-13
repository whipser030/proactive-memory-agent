"""Task-profile storage and lifecycle, isolated from memory banks."""

from __future__ import annotations

from dataclasses import replace

from .models import ProfileRequirement


class ProfileController:
    """Own task requirements without mixing them into knowledge/procedural."""

    _VALID_STATES = {"unverified", "satisfied", "violated"}

    def __init__(self) -> None:
        self._profiles: dict[str, ProfileRequirement] = {}
        self._injected: set[str] = set()

    @property
    def profiles(self) -> tuple[ProfileRequirement, ...]:
        return tuple(self._profiles.values())

    def clear(self) -> None:
        self._profiles.clear()
        self._injected.clear()

    def replace(self, profiles: list[ProfileRequirement]) -> None:
        validated: dict[str, ProfileRequirement] = {}
        for profile in profiles:
            self._validate(profile)
            if profile.requirement_id in validated:
                raise ValueError(
                    f"duplicate profile requirement_id: {profile.requirement_id}"
                )
            validated[profile.requirement_id] = profile
        self._profiles = validated
        self._injected.clear()

    def update_state(
        self, requirement_id: str, state: str, evidence: str
    ) -> ProfileRequirement:
        if state not in self._VALID_STATES:
            raise ValueError(f"invalid profile state: {state}")
        current = self._profiles.get(requirement_id)
        if current is None:
            raise KeyError(f"unknown profile requirement: {requirement_id}")
        evidence = evidence.strip()
        if state != "unverified" and not evidence:
            raise ValueError("profile state evidence is required")
        updated = replace(current, state=state, evidence=evidence)
        self._profiles[requirement_id] = updated
        # New semantic evidence reopens selection. A satisfied requirement is
        # filtered by state; violated/unverified may be surfaced once again.
        if updated.state != current.state or updated.evidence != current.evidence:
            self._injected.discard(requirement_id)
        return updated

    def candidates(self) -> tuple[ProfileRequirement, ...]:
        """Return requirements that still need acceptance-state review."""
        return tuple(
            item
            for item in self._profiles.values()
            if item.state in {"unverified", "violated"}
        )

    def selection_allowed(self, requirement_id: str) -> bool:
        """Allow one injection until direct evidence changes the requirement."""
        return requirement_id not in self._injected

    def mark_injected(self, memory_ids: list[str]) -> None:
        prefix = "wm:profile:"
        for memory_id in memory_ids:
            if not memory_id.startswith(prefix):
                continue
            requirement_id = memory_id[len(prefix):]
            if requirement_id in self._profiles:
                self._injected.add(requirement_id)

    @classmethod
    def _validate(cls, profile: ProfileRequirement) -> None:
        if not profile.requirement_id.strip():
            raise ValueError("profile requirement_id is required")
        if not profile.source_quote.strip():
            raise ValueError("profile source_quote is required")
        if not profile.requirement.strip():
            raise ValueError("profile requirement is required")
        if not profile.verification.strip():
            raise ValueError("profile verification is required")
        if profile.state not in cls._VALID_STATES:
            raise ValueError(f"invalid profile state: {profile.state}")
