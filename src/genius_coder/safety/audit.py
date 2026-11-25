"""Append-only audit log. Values are redacted before they touch disk."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from genius_coder.paths import audit_path, ensure_home
from genius_coder.safety.redact import redact_obj
from genius_coder.textutil import clip


def record(
    *,
    session_id: str,
    tool: str,
    risk: str,
    args: dict,
    ok: bool,
    summary: str,
    approved: bool | None = None,
) -> dict[str, Any]:
    ensure_home()
    text, _ = clip(summary, 800)
    event = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "tool": tool,
        "risk": risk,
        "approved": approved,
        "ok": ok,
        "args": redact_obj(args),
        "summary": redact_obj(text),
    }
    path = audit_path()
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def read_recent(limit: int = 50) -> list[dict[str, Any]]:
    path = audit_path()
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    events: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events
