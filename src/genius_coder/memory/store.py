"""Human-editable Markdown notes plus a SQLite index."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from genius_coder.paths import ensure_home


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _new_id() -> str:
    return "mem_" + uuid.uuid4().hex[:12]


@dataclass
class Memory:
    id: str
    scope: str
    title: str
    body: str
    tags: str
    created_at: str
    updated_at: str
    source_path: str

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "scope": self.scope,
            "title": self.title,
            "body": self.body,
            "tags": self.tags,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "source_path": self.source_path,
        }


def render_markdown(item: Memory) -> str:
    title = item.title.replace("\n", " ").strip()
    tags = item.tags.replace("\n", " ").strip()
    return (
        "---\n"
        f"id: {item.id}\n"
        f"title: {title}\n"
        f"tags: {tags}\n"
        f"scope: {item.scope}\n"
        f"created_at: {item.created_at}\n"
        f"updated_at: {item.updated_at}\n"
        "---\n\n"
        f"{item.body.strip()}\n"
    )


def parse_markdown(text: str) -> dict[str, str]:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            meta: dict[str, str] = {}
            for line in text[4:end].splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip()
            meta["body"] = text[end + 5 :].strip()
            return meta
    return {"title": "", "body": text.strip()}


class MemoryStore:
    def __init__(self, root: Path, scope: str):
        self.root = root
        self.scope = scope
        self.notes = root / "notes"
        self.notes.mkdir(parents=True, exist_ok=True)
        self.db_path = root / "index.sqlite"
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(str(self.db_path), timeout=5, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._fts = False
        self._init_db()

    def close(self) -> None:
        self.conn.close()

    def _init_db(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                scope TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                source_path TEXT NOT NULL
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS embeddings (
                memory_id TEXT PRIMARY KEY,
                model TEXT,
                vector TEXT
            )
            """
        )
        try:
            self.conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(id UNINDEXED, title, body, tags)"
            )
            self._fts = True
        except sqlite3.OperationalError:
            self._fts = False
        self.conn.commit()

    def add(self, title: str, body: str, tags: str = "") -> Memory:
        title = title.strip()
        body = body.strip()
        if not title or not body:
            from genius_coder.i18n import t

            raise ValueError(t("err.memory_empty"))
        now = _now()
        item = Memory(
            id=_new_id(),
            scope=self.scope,
            title=title,
            body=body,
            tags=tags.strip(),
            created_at=now,
            updated_at=now,
            source_path="",
        )
        path = self.notes / f"{item.id}.md"
        item.source_path = str(path)
        path.write_text(render_markdown(item), encoding="utf-8")
        with self._lock:
            self._upsert_row(item)
            self.conn.commit()
        self._maybe_embed(item)
        return item

    def update(self, memory_id: str, *, title: str | None = None, body: str | None = None, tags: str | None = None) -> Memory:
        current = self.get(memory_id)
        if current is None:
            raise KeyError(memory_id)
        item = Memory(
            id=current.id,
            scope=current.scope,
            title=current.title if title is None else title.strip(),
            body=current.body if body is None else body.strip(),
            tags=current.tags if tags is None else tags.strip(),
            created_at=current.created_at,
            updated_at=_now(),
            source_path=current.source_path,
        )
        if not item.title or not item.body:
            from genius_coder.i18n import t

            raise ValueError(t("err.memory_empty"))
        Path(item.source_path).write_text(render_markdown(item), encoding="utf-8")
        with self._lock:
            self._upsert_row(item)
            self.conn.commit()
        self._maybe_embed(item)
        return item

    def delete(self, memory_id: str) -> bool:
        current = self.get(memory_id)
        if current is None:
            return False
        path = Path(current.source_path)
        if path.exists():
            path.unlink()
        with self._lock:
            self.conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self.conn.execute("DELETE FROM embeddings WHERE memory_id = ?", (memory_id,))
            if self._fts:
                self.conn.execute("DELETE FROM memories_fts WHERE id = ?", (memory_id,))
            self.conn.commit()
        return True

    def get(self, memory_id: str) -> Memory | None:
        row = self.conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return _row_to_memory(row) if row else None

    def list_all(self, limit: int = 100) -> list[Memory]:
        self.sync()
        rows = self.conn.execute(
            "SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [_row_to_memory(row) for row in rows]

    def search(self, query: str, limit: int = 20) -> list[Memory]:
        self.sync()
        query = query.strip()
        if not query:
            return self.list_all(limit)
        found: dict[str, tuple[int, Memory]] = {}
        like = _like_pattern(query)
        rows = self.conn.execute(
            """
            SELECT * FROM memories
            WHERE title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\'
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()
        for row in rows:
            item = _row_to_memory(row)
            rank = 0 if query.lower() in item.title.lower() else 1
            found[item.id] = (rank, item)
        if self._fts:
            fts_query = _fts_query(query)
            if fts_query:
                try:
                    fts_rows = self.conn.execute(
                        """
                        SELECT memories.* FROM memories_fts
                        JOIN memories ON memories.id = memories_fts.id
                        WHERE memories_fts MATCH ?
                        LIMIT ?
                        """,
                        (fts_query, limit),
                    ).fetchall()
                except sqlite3.OperationalError:
                    fts_rows = []
                for row in fts_rows:
                    item = _row_to_memory(row)
                    found.setdefault(item.id, (1, item))
        vector_ranks = self._vector_ranks(query)
        for memory_id, score in vector_ranks:
            if score <= 0:
                continue
            if memory_id in found:
                rank, item = found[memory_id]
                found[memory_id] = (rank - score, item)
            else:
                item = self.get(memory_id)
                if item is not None:
                    found[memory_id] = (1 - score, item)
        ordered = sorted(found.values(), key=lambda pair: (pair[0], pair[1].updated_at))
        return [item for _, item in ordered[:limit]]

    def sync(self) -> int:
        """Pull hand-edited Markdown back into SQLite."""
        changed = 0
        seen: set[str] = set()
        with self._lock:
            for path in sorted(self.notes.glob("*.md")):
                parsed = parse_markdown(path.read_text(encoding="utf-8"))
                memory_id = parsed.get("id") or path.stem
                if not parsed.get("id"):
                    memory_id = path.stem if path.stem.startswith("mem_") else _new_id()
                title = parsed.get("title") or path.stem
                body = parsed.get("body", "").strip()
                if not body:
                    continue
                created = parsed.get("created_at") or _now()
                updated = parsed.get("updated_at") or _now()
                item = Memory(
                    id=memory_id,
                    scope=parsed.get("scope") or self.scope,
                    title=title,
                    body=body,
                    tags=parsed.get("tags", ""),
                    created_at=created,
                    updated_at=updated,
                    source_path=str(path),
                )
                if path.name != f"{item.id}.md":
                    target = self.notes / f"{item.id}.md"
                    path.write_text(render_markdown(item), encoding="utf-8")
                    if path != target:
                        target.write_text(render_markdown(item), encoding="utf-8")
                        path.unlink()
                        item.source_path = str(target)
                self._upsert_row(item)
                seen.add(item.id)
                changed += 1
            rows = self.conn.execute("SELECT id, source_path FROM memories").fetchall()
            for row in rows:
                if row["id"] not in seen or not Path(row["source_path"]).exists():
                    self.conn.execute("DELETE FROM memories WHERE id = ?", (row["id"],))
                    if self._fts:
                        self.conn.execute("DELETE FROM memories_fts WHERE id = ?", (row["id"],))
            self.conn.commit()
        return changed

    def save_embedding(self, memory_id: str, model: str, vector: list[float]) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO embeddings (memory_id, model, vector) VALUES (?, ?, ?)
                ON CONFLICT(memory_id) DO UPDATE SET model = excluded.model, vector = excluded.vector
                """,
                (memory_id, model, json.dumps(vector)),
            )
            self.conn.commit()

    def _maybe_embed(self, item: Memory) -> None:
        embedder = getattr(self, "embedder", None)
        if embedder is None:
            return
        try:
            vector = embedder(f"{item.title}\n{item.body}")
        except Exception:
            return
        if vector:
            self.save_embedding(item.id, "configured", vector)

    def _vector_ranks(self, query: str) -> list[tuple[str, float]]:
        embedder = getattr(self, "embedder", None)
        if embedder is None or not query:
            return []
        try:
            query_vector = embedder(query)
        except Exception:
            return []
        if not query_vector:
            return []
        rows = self.conn.execute("SELECT memory_id, vector FROM embeddings").fetchall()
        ranked: list[tuple[str, float]] = []
        for row in rows:
            try:
                vector = json.loads(row["vector"])
            except json.JSONDecodeError:
                continue
            ranked.append((row["memory_id"], cosine(query_vector, vector)))
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked[:10]

    def _upsert_row(self, item: Memory) -> None:
        self.conn.execute(
            """
            INSERT INTO memories (id, scope, title, body, tags, created_at, updated_at, source_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                scope = excluded.scope,
                title = excluded.title,
                body = excluded.body,
                tags = excluded.tags,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at,
                source_path = excluded.source_path
            """,
            (item.id, item.scope, item.title, item.body, item.tags, item.created_at, item.updated_at, item.source_path),
        )
        if self._fts:
            self.conn.execute("DELETE FROM memories_fts WHERE id = ?", (item.id,))
            self.conn.execute(
                "INSERT INTO memories_fts (id, title, body, tags) VALUES (?, ?, ?, ?)",
                (item.id, item.title, item.body, item.tags),
            )


def _row_to_memory(row: sqlite3.Row) -> Memory:
    return Memory(
        id=row["id"],
        scope=row["scope"],
        title=row["title"],
        body=row["body"],
        tags=row["tags"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        source_path=row["source_path"],
    )


def _like_pattern(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _fts_query(query: str) -> str | None:
    tokens = re.findall(r"[A-Za-z0-9_]{2,}", query)
    if not tokens:
        return None
    return " OR ".join(tokens)


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    na = math.sqrt(sum(a * a for a in left))
    nb = math.sqrt(sum(b * b for b in right))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def open_store(root: Path, scope: str) -> MemoryStore:
    root.mkdir(parents=True, exist_ok=True)
    (root / "notes").mkdir(exist_ok=True)
    return MemoryStore(root, scope)


def write_memory_readme(root: Path, scope_label: str) -> None:
    ensure_home()
    path = root / "README.md"
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""# 记忆目录（{scope_label}）

这里的 `notes/*.md` 是给人看的记忆。每条笔记有一段开头信息（id、标题、标签）。

- 直接改 Markdown，然后运行 `genius-coder memory sync`，或在下次搜索时自动同步。
- 不要把密钥、令牌、密码写进记忆。
- 本目录由天才程序员维护，作者山泽野修。
""",
        encoding="utf-8",
    )
