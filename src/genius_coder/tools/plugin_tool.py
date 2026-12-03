"""Read or run an installed plugin. Permissions and the safety policy both apply."""

from __future__ import annotations

import shlex
import subprocess

from genius_coder.encodingutil import decode_output
from genius_coder.i18n import t
from genius_coder.plugins import load_enabled
from genius_coder.tools.base import Tool, ToolContext, obj_schema


class PluginTool(Tool):
    name = "plugin"
    description = "读取已启用插件的入口，或在它声明了 run_command 权限时执行一条命令。危险命令仍按安全策略确认。"
    parameters = obj_schema(
        {
            "name": {"type": "string"},
            "action": {"type": "string", "description": "read 或 run"},
            "command": {"type": "string"},
        },
        ["name", "action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        name = str(args.get("name") or "")
        plugin = next((item for item in load_enabled() if item["name"] == name), None)
        if plugin is None:
            return {"ok": False, "error": t("plugin.not_enabled")}
        action = str(args.get("action") or "")
        if action == "read":
            if "read" not in plugin["permissions"]:
                return {"ok": False, "error": t("plugin.no_read")}
            return {"ok": True, "text": plugin["text"]}
        if action == "run":
            if "run_command" not in plugin["permissions"]:
                return {"ok": False, "error": t("plugin.no_run")}
            command = str(args.get("command") or "")
            runner = (ctx.runners or {}).get("process")
            if runner is not None:
                return runner(shlex.split(command), ctx.workspace, 30)
            try:
                completed = subprocess.run(shlex.split(command), cwd=ctx.workspace, capture_output=True, timeout=30)
            except subprocess.TimeoutExpired as exc:
                return {"ok": False, "stdout": decode_output(exc.stdout), "stderr": "命令超时。"}
            return {
                "ok": completed.returncode == 0,
                "stdout": decode_output(completed.stdout),
                "stderr": decode_output(completed.stderr),
            }
        return {"ok": False, "error": t("plugin.bad_action")}
