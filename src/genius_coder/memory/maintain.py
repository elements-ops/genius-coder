"""Suggest duplicate and stale memories, then merge or expire with a backup."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from genius_coder.memory.store import Memory, MemoryStore


def _bigrams(text: str) -> set[str]:
    compact = "".join(ch.lower() for ch in text if not ch.isspace())
    if len(compact) < 2:
        return {compact} if compact else set()
    return {compact[index : index + 2] for index in range(len(compact) - 1)}


def similarity(left: Memory, right: Memory) -> float:
    a = _bigrams(left.title + left.body)
    b = _bigrams(right.title + right.body)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _parse_time(value: str) -> datetime:
    text = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def preview(store: MemoryStore, *, threshold: float, stale_days: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    items = store.list_all(500)
    duplicates = []
    for index, left in enumerate(items):
        for right in items[index + 1 :]:
            score = similarity(left, right)
            if score >= threshold:
                duplicates.append(
                    {
                        "score": round(score, 3),
                        "keep": left.to_dict(),
                        "drop": right.to_dict(),
                    }
                )
    cutoff = now - timedelta(days=stale_days)
    stale = [item.to_dict() for item in items if _parse_time(item.updated_at) < cutoff]
    return {"duplicates": duplicates, "stale": stale}


def snapshot(store: MemoryStore) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    dest = store.root / "backups" / stamp
    notes = dest / "notes"
    notes.mkdir(parents=True)
    for path in store.notes.glob("*.md"):
        shutil.copy2(path, notes / path.name)
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "files": sorted(path.name for path in notes.glob("*.md")),
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (store.root / "backups" / "latest").write_text(stamp, encoding="utf-8")
    return dest


def list_backups(store: MemoryStore) -> list[str]:
    root = store.root / "backups"
    if not root.is_dir():
        return []
    return sorted((path.name for path in root.iterdir() if path.is_dir()), reverse=True)


def merge(store: MemoryStore, keep_id: str, drop_id: str) -> dict:
    keep = store.get(keep_id)
    drop = store.get(drop_id)
    if keep is None or drop is None:
        raise KeyError("要合并的记忆不存在。")
    backup = snapshot(store)
    body = keep.body.rstrip() + f"\n\n---\n合并自 {drop.title}\n\n" + drop.body.strip()
    store.update(keep_id, body=body)
    store.delete(drop_id)
    return {"ok": True, "backup": backup.name, "kept": keep_id, "removed": drop_id}


def expire(store: MemoryStore, ids: list[str]) -> dict:
    backup = snapshot(store)
    removed = [memory_id for memory_id in ids if store.delete(memory_id)]
    return {"ok": True, "backup": backup.name, "removed": removed}


def undo(store: MemoryStore, backup_id: str | None = None) -> dict:
    root = store.root / "backups"
    if backup_id is None:
        pointer = root / "latest"
        if not pointer.is_file():
            raise FileNotFoundError("没有可撤销的备份。")
        backup_id = pointer.read_text(encoding="utf-8").strip()
    source = root / backup_id / "notes"
    if not source.is_dir():
        raise FileNotFoundError("找不到这份备份。")
    for path in store.notes.glob("*.md"):
        path.unlink()
    for path in source.glob("*.md"):
        shutil.copy2(path, store.notes / path.name)
    store.sync()
    return {"ok": True, "restored": backup_id, "count": len(list(store.notes.glob('*.md')))}
