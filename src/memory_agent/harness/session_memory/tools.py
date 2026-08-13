"""Tool schema used only by the trigger-driven session memory agent."""

SESSION_BANK_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "memory_save_knowledge",
            "description": "Save a task-local fact, contract, or verified capability.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "Precise evidence-grounded content."}
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_save_procedural",
            "description": "Save a verified recovery procedure or a scoped safety guardrail for this task.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "Trigger, action, validation, and scope."}
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_update_status",
            "description": (
                "Create or revise one task-local working status. Reuse issue_id for the "
                "same concern; mark resolved only after the required check succeeds."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_id": {
                        "type": "string",
                        "description": "Stable identifier reused while revising the same concern.",
                    },
                    "subject": {
                        "type": "string",
                        "description": "Short name of the artifact or requirement at risk.",
                    },
                    "state": {
                        "type": "string",
                        "enum": ["open", "resolved"],
                        "description": "Whether the required check is still outstanding.",
                    },
                    "evidence": {
                        "type": "string",
                        "description": "Observed evidence only; do not convert suspicion into fact.",
                    },
                    "required_check": {
                        "type": "string",
                        "description": "Concrete check needed to resolve this status.",
                    },
                },
                "required": [
                    "issue_id",
                    "subject",
                    "state",
                    "evidence",
                    "required_check",
                ],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_delete",
            "description": "Delete a related task-local entry only after its replacement is saved or it is directly invalidated.",
            "parameters": {
                "type": "object",
                "properties": {
                    "memory_id": {"type": "string", "description": "Existing Working Memory ID."}
                },
                "required": ["memory_id"],
            },
        },
    },
]


# Profile state updates are accepted only by the INT-05/07 controller path.
_PROFILE_UPDATES = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "requirement_id": {"type": "string"},
            "state": {
                "type": "string",
                "enum": ["unverified", "satisfied", "violated"],
            },
            "evidence": {
                "type": "string",
                "description": "Direct observable evidence supporting the new state.",
            },
        },
        "required": ["requirement_id", "state", "evidence"],
        "additionalProperties": False,
    },
}


# Phase 2 may adapt a selected memory to the current trajectory, but every
# injected sentence must remain attributable to one candidate memory ID.
SESSION_RETRIEVAL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "select_memories",
            "description": (
                "Select candidate memories and provide the grounded text to inject. "
                "Injection may quote or reason from the selected memory plus visible "
                "trajectory, but must not introduce unsupported facts."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "selections": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "properties": {
                                "memory_id": {
                                    "type": "string",
                                    "description": "An exact ID from this call's candidates.",
                                },
                                "injection": {
                                    "type": "string",
                                    "description": (
                                        "Context for the Action Agent grounded in this "
                                        "memory and the visible current situation."
                                    ),
                                },
                            },
                            "required": ["memory_id", "injection"],
                            "additionalProperties": False,
                        },
                    },
                    "profile_updates": _PROFILE_UPDATES,
                },
                "required": ["selections"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "no_intervention",
            "description": "Return no intervention when no candidate adds value now.",
            "parameters": {
                "type": "object",
                "properties": {"profile_updates": _PROFILE_UPDATES},
                "additionalProperties": False,
            },
        },
    },
]


LTM_SAVE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "memory_save_ltm_knowledge",
            "description": (
                "Save a task-independent fact or guardrail candidate derived "
                "from verified evidence. Remove task names, paths, and transient state."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "Generalized fact, trigger condition, and scope.",
                    },
                    "scope": {
                        "type": "string",
                        "description": "Tasks or conditions where this candidate applies.",
                    },
                    "exclusions": {
                        "type": "string",
                        "description": "Known boundaries where it must not be generalized.",
                    },
                },
                "required": ["content", "scope"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_save_ltm_procedural",
            "description": (
                "Save a generalized recovery or validation guardrail candidate "
                "whose source episode has direct closed-loop evidence."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": (
                            "Trigger condition, failure pattern, corrective principle, "
                            "and success criterion without task-specific entities."
                        ),
                    },
                    "scope": {
                        "type": "string",
                        "description": "Tasks or conditions where this candidate applies.",
                    },
                    "exclusions": {
                        "type": "string",
                        "description": "Known boundaries where it must not be generalized.",
                    },
                },
                "required": ["content", "scope"],
            },
        },
    },
]


def tools_for_construction_mode(mode: str) -> list[dict]:
    """Expose only the stores enabled for this construction call."""
    if mode == "ltm_only":
        return LTM_SAVE_TOOLS
    if mode == "dual_write":
        return SESSION_BANK_TOOLS + LTM_SAVE_TOOLS
    return SESSION_BANK_TOOLS
