"""Stable signatures used to correlate events across turns."""

from __future__ import annotations

import re


_PATH = re.compile(r"(?:^|\s)(?:/[^\s:]+)+")
_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ][0-9:.+Z-]+\b")
_HEX_ID = re.compile(r"\b[0-9a-f]{8,}\b", re.IGNORECASE)
_LINE_NO = re.compile(r"\bline\s+\d+\b", re.IGNORECASE)
_SPACE = re.compile(r"\s+")
_FILE = re.compile(
    r"\b[\w.-]+\.(?:pdf|docx|xlsx|pptx|csv|json|ya?ml|zip|txt|md|css|html|py|sh)\b",
    re.IGNORECASE,
)
_EXCEPTION = re.compile(
    r"\b(?:TypeError|KeyError|ImportError|ModuleNotFoundError|AttributeError|"
    r"SyntaxError|ValueError|FileNotFoundError|PermissionError|HTTPError)\b",
    re.IGNORECASE,
)


def normalize_text(value: str) -> str:
    value = _PATH.sub(" <path>", value)
    value = _TIMESTAMP.sub("<timestamp>", value)
    value = _HEX_ID.sub("<id>", value)
    value = _LINE_NO.sub("line <n>", value)
    value = re.sub(r"\b\d{5,}\b", "<n>", value)
    return _SPACE.sub(" ", value).strip().lower()


def subject_key(*values: str) -> str:
    joined = "\n".join(value for value in values if value)
    files = _FILE.findall(joined)
    if files:
        return files[-1].lower()
    path_match = _PATH.search(joined)
    if path_match:
        return normalize_text(path_match.group(0))[:120]
    return "task"


def command_signature(commands: tuple[str, ...] | list[str]) -> str | None:
    if not commands:
        return None
    command = normalize_text(str(commands[-1]))
    tokens = command.split()
    return " ".join(tokens[:8]) if tokens else None


def action_signature(text: str) -> str | None:
    normalized = normalize_text(text)
    verbs = re.findall(
        r"\b(?:test|verify|validate|check|inspect|parse|render|diff|compare|"
        r"recalculate|compile|retry|rerun|switch|replace|generate|submit)\b",
        normalized,
    )
    if not verbs:
        return None
    files = _FILE.findall(normalized)
    return ":".join(dict.fromkeys(verbs + [item.lower() for item in files]))


def failure_fingerprint(text: str, command: str | None, subject: str) -> str | None:
    normalized = normalize_text(text)
    exception = _EXCEPTION.search(normalized)
    error_lines = [
        line for line in normalized.split("\n")
        if re.search(r"error|exception|failed|fatal|not found|no such|unsupported|missing", line)
    ]
    if not exception and not error_lines:
        return None
    core = exception.group(0).lower() if exception else error_lines[-1][:160]
    mechanism = (command or "unknown").split(" ", 1)[0]
    return f"{core}|{mechanism}|{subject}"
