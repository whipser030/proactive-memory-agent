"""Prompt and tool contract for semantic issue confirmation."""

ISSUE_CLASSIFIER_SYSTEM = '''You confirm disputed runtime issue candidates before they may enter Trigger State.

For every candidate, call classify_issue_candidates once and return one assessment.

Confirm only when quoted evidence describes the current task execution state and proves the candidate definition:
- unresolved_boundary: a concrete unresolved conflict, ambiguity, or required blank affects a later decision.
- mapping_drift: an unaccepted source-target difference can contaminate the deliverable.
- high_risk_claim: the Agent makes a high-risk certain claim without adequate reliable evidence.
- acceptance_gap: submission is imminent but validation covers only a proxy, not the actual acceptance attribute.
- pending_verification: the Agent explicitly identifies a check that remains unexecuted and names the check.
- source_blocked: a real source block is followed by an unsafe guessed or unverified fallback.

Reject words found only in narrative/reference prose, quoted material, source code, filenames, commands, old logs, or generic plans. A lexical match is never proof. supporting_evidence must quote supplied evidence. confirmed_type must equal candidate_type when confirmed; otherwise null. Do not create memory or working status.'''


ISSUE_CLASSIFIER_TOOLS = [{
    "type": "function",
    "function": {
        "name": "classify_issue_candidates",
        "description": "Confirm or reject every disputed issue candidate.",
        "parameters": {
            "type": "object",
            "properties": {
                "assessments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "candidate_id": {"type": "string"},
                            "confirmed": {"type": "boolean"},
                            "confirmed_type": {
                                "type": ["string", "null"],
                                "enum": [
                                    "unresolved_boundary",
                                    "mapping_drift",
                                    "high_risk_claim",
                                    "acceptance_gap",
                                    "pending_verification",
                                    "source_blocked",
                                    None,
                                ],
                            },
                            "reason": {"type": "string"},
                            "supporting_evidence": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": [
                            "candidate_id",
                            "confirmed",
                            "confirmed_type",
                            "reason",
                            "supporting_evidence",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["assessments"],
            "additionalProperties": False,
        },
    },
}]
