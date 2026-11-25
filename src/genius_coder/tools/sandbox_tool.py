"""Run a command in Docker or Windows Sandbox instead of the host."""

from __future__ import annotations

import shlex

from genius_coder.sandbox import prepare_execution
from genius_coder.tools.base import Tool, ToolContext, ToolError, obj_schema
from genius_coder.tools.files import run_process


class SandboxRun(Tool):
    name = "sandbox_run"
    description = "在 Docker 或 Windows 沙盒里运行不受信任的命令。没有沙箱时拒绝在宿主机执行。"
    parameters = obj_schema(
        {
            "command": {"type": "string", "description": "要在沙箱里执行的命令"},
        },
        ["command"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        command = str(args.get("command") or "").strip()
        if not command:
            raise ToolError("command 不能为空。")
        try:
            argv = shlex.split(command)
        except ValueError as exc:
            raise ToolError(f"命令无法解析：{exc}") from exc
        decision = prepare_execution(ctx.config.sandbox, argv, ctx.workspace, for_reverse=True)
        if decision["mode"] == "refuse":
            return {"ok": False, "error": decision["message"]}
        runner = (ctx.runners or {}).get("process", run_process)
        if decision["mode"] == "windows-sandbox":
            folder = ctx.workspace / ".genius-coder"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "genius-sandbox.cmd").write_text(decision["script"], encoding="utf-8")
            wsb_path = folder / "command.wsb"
            wsb_path.write_text(decision["wsb"], encoding="utf-8")
            result = runner([*decision["launch"], str(wsb_path)], ctx.workspace, ctx.config.safety.command_timeout_sec)
            result["sandbox"] = "windows-sandbox"
            result["wsb"] = str(wsb_path)
            return result
        result = runner(decision["argv"], ctx.workspace, ctx.config.safety.command_timeout_sec)
        result["sandbox"] = decision["mode"]
        return result
