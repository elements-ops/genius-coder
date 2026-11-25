"""Memory tool exposed to the agent."""

from __future__ import annotations

from genius_coder.memory.store import MemoryStore
from genius_coder.tools.base import Tool, ToolContext, ToolError, obj_schema


class MemoryTool(Tool):
    name = "memory"
    description = "读写持久记忆。scope 用 global（所有项目）或 project（当前工作区）。可 add、search、list、update、delete。不要保存密钥。"
    parameters = obj_schema(
        {
            "action": {"type": "string", "description": "add、search、list、update、delete"},
            "scope": {"type": "string", "description": "global 或 project，默认 global"},
            "title": {"type": "string"},
            "body": {"type": "string"},
            "tags": {"type": "string", "description": "逗号分隔"},
            "query": {"type": "string"},
            "id": {"type": "string"},
            "limit": {"type": "integer"},
        },
        ["action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        store = _store(ctx, str(args.get("scope") or "global"))
        action = str(args.get("action") or "")
        if action == "add":
            item = store.add(str(args.get("title") or ""), str(args.get("body") or ""), str(args.get("tags") or ""))
            return {"ok": True, "memory": item.to_dict()}
        if action == "update":
            memory_id = str(args.get("id") or "")
            if not memory_id:
                raise ToolError("update 需要 id。")
            item = store.update(
                memory_id,
                title=args.get("title"),
                body=args.get("body"),
                tags=args.get("tags"),
            )
            return {"ok": True, "memory": item.to_dict()}
        if action == "delete":
            memory_id = str(args.get("id") or "")
            if not store.delete(memory_id):
                return {"ok": False, "error": "没有这条记忆。"}
            return {"ok": True, "deleted": memory_id}
        if action == "list":
            items = store.list_all(int(args.get("limit") or 50))
            return {"ok": True, "memories": [item.to_dict() for item in items]}
        if action == "search":
            items = store.search(str(args.get("query") or ""), int(args.get("limit") or 10))
            return {"ok": True, "memories": [item.to_dict() for item in items]}
        raise ToolError("memory action 只能是 add、search、list、update、delete。")


def _store(ctx: ToolContext, scope: str) -> MemoryStore:
    if scope == "project":
        return ctx.project_memory
    if scope == "global":
        return ctx.global_memory
    raise ToolError("scope 只能是 global 或 project。")
