"""Persisted task plans and checkpoints."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from genius_coder.paths import ensure_home, home
from genius_coder.safety.redact import redact_obj


def tasks_dir() -> Path:
    path = home() / "tasks"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_plan(text: str) -> list[dict]:
    raw = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", raw, re.S)
    if fenced:
        raw = fenced.group(1)
    else:
        start = min((index for index in (raw.find("{"), raw.find("[")) if index >= 0), default=-1)
        if start > 0:
            raw = raw[start:]
    data = json.loads(raw)
    steps = data.get("steps") if isinstance(data, dict) else data
    if not isinstance(steps, list) or not steps:
        raise ValueError("计划里没有步骤。")
    cleaned = []
    for index, step in enumerate(steps, start=1):
        if isinstance(step, str):
            step = {"title": step}
        if not isinstance(step, dict) or not str(step.get("title") or "").strip():
            raise ValueError(f"第 {index} 步缺少标题。")
        difficulty = str(step.get("difficulty") or "simple")
        if difficulty not in {"simple", "hard"}:
            difficulty = "simple"
        cleaned.append(
            {
                "title": str(step["title"]).strip(),
                "detail": str(step.get("detail") or "").strip(),
                "difficulty": difficulty,
            }
        )
    return cleaned


def plan_prompt(task: str) -> str:
    return (
        "请只输出 JSON，不要调用工具。格式："
        '{"steps":[{"title":"短标题","detail":"做什么","difficulty":"simple 或 hard"}]}。'
        "把需要设计或高风险的步骤标成 hard，其余标成 simple。任务："
        + task
    )


def save_task(payload: dict) -> Path:
    ensure_home()
    payload = dict(payload)
    payload["updated_at"] = _now()
    payload.setdefault("created_at", payload["updated_at"])
    path = tasks_dir() / f"{payload['id']}.json"
    path.write_text(json.dumps(redact_obj(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_task(task_id: str) -> dict | None:
    path = tasks_dir() / f"{task_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def list_tasks() -> list[dict]:
    rows = []
    if not tasks_dir().exists():
        return rows
    for path in sorted(tasks_dir().glob("task_*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        rows.append(
            {
                "id": data.get("id"),
                "prompt": data.get("prompt"),
                "status": data.get("status"),
                "updated_at": data.get("updated_at"),
                "steps": len(data.get("plan") or []),
            }
        )
    return rows
