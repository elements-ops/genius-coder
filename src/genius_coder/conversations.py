"""Persisted chat threads for the desktop window."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from genius_coder.paths import ensure_home, home

_ID = re.compile(r"^conv_[a-f0-9]{12}$")


def conversations_dir() -> Path:
    path = home() / "conversations"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_conversations(query: str = "") -> list[dict]:
    needle = (query or "").strip().lower()
    rows = []
    folder = conversations_dir()
    for path in folder.glob("conv_*.json"):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if needle and needle not in _haystack(item):
            continue
        rows.append(_summary(item))
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    return rows


def create_conversation(title: str = "") -> dict:
    ensure_home()
    now = _now()
    item = {
        "id": "conv_" + uuid.uuid4().hex[:12],
        "title": (title or "").strip(),
        "renamed": bool((title or "").strip()),
        "created_at": now,
        "updated_at": now,
        "messages": [],
    }
    _write(item)
    return item


def get_conversation(conversation_id: str) -> dict | None:
    path = _path(conversation_id)
    if path is None or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def rename_conversation(conversation_id: str, title: str) -> dict | None:
    item = get_conversation(conversation_id)
    if item is None:
        return None
    item["title"] = title.strip() or item.get("title") or ""
    item["renamed"] = True
    item["updated_at"] = _now()
    _write(item)
    return item


def delete_conversation(conversation_id: str) -> bool:
    path = _path(conversation_id)
    if path is None or not path.is_file():
        return False
    path.unlink()
    return True


def append_message(conversation_id: str, message: dict) -> dict | None:
    item = get_conversation(conversation_id)
    if item is None:
        return None
    content = str(message.get("content") or "")
    stored = {
        "id": "msg_" + uuid.uuid4().hex[:12],
        "role": message.get("role") or "assistant",
        "content": content,
        "attachments": list(message.get("attachments") or []),
        "steps": list(message.get("steps") or []),
        "error": bool(message.get("error")),
        "created_at": _now(),
    }
    item.setdefault("messages", []).append(stored)
    if stored["role"] == "user" and not item.get("renamed"):
        first = content.strip().splitlines()[0] if content.strip() else ""
        if first:
            item["title"] = first[:32]
    item["updated_at"] = stored["created_at"]
    _write(item)
    return item


def _summary(item: dict) -> dict:
    return {
        "id": item.get("id"),
        "title": item.get("title") or "",
        "created_at": item.get("created_at"),
        "updated_at": item.get("updated_at"),
        "preview": _preview(item),
        "count": len(item.get("messages") or []),
    }


def _preview(item: dict) -> str:
    for message in reversed(item.get("messages") or []):
        text = str(message.get("content") or "").strip().replace("\n", " ")
        if text:
            return text[:80]
    return ""


def _haystack(item: dict) -> str:
    parts = [str(item.get("title") or "")]
    for message in item.get("messages") or []:
        parts.append(str(message.get("content") or ""))
    return "\n".join(parts).lower()


def _path(conversation_id: str) -> Path | None:
    if not _ID.fullmatch(conversation_id or ""):
        return None
    return conversations_dir() / f"{conversation_id}.json"


def _write(item: dict) -> None:
    path = _path(item["id"])
    if path is None:
        raise ValueError("对话编号不正确。")
    path.write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
