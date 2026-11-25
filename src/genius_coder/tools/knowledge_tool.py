"""Search and rebuild the per-project code index."""

from __future__ import annotations

from genius_coder.knowledge import overview, refresh, search
from genius_coder.tools.base import Tool, ToolContext, obj_schema


class KnowledgeTool(Tool):
    name = "knowledge"
    description = "检索当前仓库的代码索引：目录结构、符号、依赖和接口。大项目先 rebuild，再 search。"
    parameters = obj_schema(
        {
            "action": {"type": "string", "description": "search、overview 或 rebuild"},
            "query": {"type": "string"},
            "full": {"type": "boolean", "description": "rebuild 时是否忽略增量缓存"},
        },
        ["action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        action = str(args.get("action") or "")
        if action == "rebuild":
            return {"ok": True, **refresh(ctx.workspace, full=bool(args.get("full")))}
        if action == "overview":
            return {"ok": True, **overview(ctx.workspace)}
        if action == "search":
            return {"ok": True, "hits": search(ctx.workspace, str(args.get("query") or ""))}
        return {"ok": False, "error": "action 只能是 search、overview 或 rebuild。"}
