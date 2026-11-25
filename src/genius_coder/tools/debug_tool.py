"""Drive cdb/WinDbg or generate an x64dbg script. Requires authorized=true."""

from __future__ import annotations

from genius_coder.debug import prepare_debug
from genius_coder.tools.base import Tool, ToolContext, ToolError, obj_schema
from genius_coder.tools.files import resolve_path, run_process


class DebugTool(Tool):
    name = "debug_tool"
    description = (
        "用 cdb（WinDbg / Visual Studio 调试工具）或 x64dbg 脚本查看断点、单步、寄存器和内存。"
        "只能调试你拥有合法权利的程序。必须 authorized=true，并填写 rights_basis。"
    )
    parameters = obj_schema(
        {
            "action": {"type": "string", "description": "detect、cdb 或 x64dbg"},
            "target": {"type": "string"},
            "commands": {"type": "array", "items": {"type": "string"}, "description": "例如 bp app!main、r、sti、db"},
            "authorized": {"type": "boolean"},
            "rights_basis": {"type": "string"},
        },
        ["action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        action = str(args.get("action") or "")
        if action == "detect":
            from genius_coder.debug import debugger_available

            return {"ok": True, "cdb": debugger_available("cdb"), "x64dbg": debugger_available("x64dbg")}
        if not args.get("authorized"):
            return {"ok": False, "error": "已拒绝。调试前请设置 authorized=true，并填写 rights_basis。"}
        basis = str(args.get("rights_basis") or "").strip()
        if len(basis) < 4:
            return {"ok": False, "error": "请用 rights_basis 说明你为何有权调试这个程序。"}
        target = resolve_path(ctx, args.get("target"), must_exist=True)
        try:
            plan = prepare_debug(action, target, list(args.get("commands") or []), ctx.workspace)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        if action == "x64dbg":
            path = ctx.workspace / ".genius-coder" / "x64dbg.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(plan["script"], encoding="utf-8")
        if not plan.get("executable"):
            return {
                "ok": False,
                "error": f"未找到 {action}。已生成命令，但没有启动调试器。",
                "plan": {key: value for key, value in plan.items() if key != "script"} | {"script": plan.get("script", "")},
                "rights_basis": basis,
            }
        runner = (ctx.runners or {}).get("process", run_process)
        result = runner(plan["argv"], ctx.workspace, max(ctx.config.safety.command_timeout_sec, 120))
        result["backend"] = plan["backend"]
        result["rights_basis"] = basis
        return result
