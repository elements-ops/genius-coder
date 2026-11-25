"""Redact secrets before they reach the audit log, the UI, or the next prompt."""

from __future__ import annotations

import re
from typing import Any

_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"glpat-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{16,}", re.I),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}", re.I),
    re.compile(r"xai-[A-Za-z0-9_\-]{16,}", re.I),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)([?&]key=)[^&\s]+"),
    re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?token|token|secret|password|passwd|authorization)\b\s*[:=]\s*([^\s,;]+)"
    ),
]

_SENSITIVE_KEYS = {
    "password",
    "api_key",
    "apikey",
    "token",
    "secret",
    "authorization",
    "stdin_secret",
}

MASK = "«已隐藏»"


def redact_text(text: str) -> str:
    if not text:
        return text

    def _pair(match: re.Match[str]) -> str:
        return f"{match.group(1)}={MASK}"

    out = text
    query_key = _PATTERNS[-2]
    assignment = _PATTERNS[-1]
    for pattern in _PATTERNS[:-2]:
        out = pattern.sub(MASK, out)
    out = query_key.sub(lambda match: f"{match.group(1)}{MASK}", out)
    out = assignment.sub(_pair, out)
    return out


def redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        cleaned: dict[Any, Any] = {}
        for key, item in value.items():
            if str(key).lower() in _SENSITIVE_KEYS:
                cleaned[key] = MASK
            else:
                cleaned[key] = redact_obj(item)
        return cleaned
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, tuple):
        return [redact_obj(item) for item in value]
    return value
