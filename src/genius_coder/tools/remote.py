"""SSH inventory actions: exec, monitor, recipes, upload."""

from __future__ import annotations

import shlex

from genius_coder.catalogs import MONITOR_SCRIPT, RECIPES
from genius_coder.config import find_server
from genius_coder.secrets import load_secret, recipe_account, ssh_account
from genius_coder.sshutil import run_remote
from genius_coder.tools.base import Tool, ToolContext, ToolError, obj_schema
from genius_coder.tools.files import resolve_path


def fill_recipe(name: str, params: dict) -> str:
    spec = RECIPES.get(name)
    if spec is None:
        known = "、".join(RECIPES)
        raise ToolError(f"未知配方 {name}。可选：{known}")
    script = spec["script"]
    for key in spec["params"]:
        if key not in params or str(params[key]).strip() == "":
            raise ToolError(f"配方 {name} 缺少参数 {key}。")
        token = "__" + key.upper() + "__"
        script = script.replace(token, shlex.quote(str(params[key])))
    return script


def wrap_secret_script(script: str) -> str:
    return "IFS= read -r GENIUS_PG_PASSWORD\nexport GENIUS_PG_PASSWORD\n" + script


class ServerList(Tool):
    name = "server_list"
    description = "列出配置里的远程服务器。不会返回密码或密钥内容。"
    parameters = obj_schema({})

    def run(self, args: dict, ctx: ToolContext) -> dict:
        servers = []
        for server in ctx.config.servers:
            servers.append(
                {
                    "name": server.name,
                    "host": server.host,
                    "user": server.user,
                    "port": server.port,
                    "auth": server.auth,
                    "key_path": server.key_path,
                    "notes": server.notes,
                    "password_saved": bool(load_secret(ssh_account(server.name))) if server.auth == "password" else None,
                }
            )
        return {"ok": True, "servers": servers}


class SSHExec(Tool):
    name = "ssh_exec"
    description = "在库存中的服务器上执行一条远程命令。危险命令同样受安全策略约束。"
    parameters = obj_schema(
        {
            "server": {"type": "string"},
            "command": {"type": "string"},
            "timeout_sec": {"type": "integer"},
        },
        ["server", "command"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        server = _require_server(ctx, str(args.get("server") or ""))
        command = str(args.get("command") or "").strip()
        if not command:
            raise ToolError("command 不能为空。")
        timeout = int(args.get("timeout_sec") or ctx.config.safety.command_timeout_sec)
        return run_remote(server, ctx.config, command, timeout=timeout)


class SSHMonitor(Tool):
    name = "ssh_monitor"
    description = "只读查看服务器：主机名、负载、磁盘、内存、失败的 systemd 单元、Docker 容器和监听端口。"
    parameters = obj_schema({"server": {"type": "string"}}, ["server"])

    def run(self, args: dict, ctx: ToolContext) -> dict:
        server = _require_server(ctx, str(args.get("server") or ""))
        return run_remote(server, ctx.config, MONITOR_SCRIPT, timeout=60)


class SSHRecipe(Tool):
    name = "ssh_recipe"
    description = (
        "在远程服务器上执行内置配方：docker（安装 docker.io）、nginx_site、systemd_unit、postgres_docker。"
        "数据库密码用 genius-coder server secret 预先保存，不会出现在命令行里。"
    )
    parameters = obj_schema(
        {
            "server": {"type": "string"},
            "recipe": {"type": "string"},
            "params": {"type": "object", "description": "配方参数，例如 server_name、root、listen、name、exec、user、container、port"},
        },
        ["server", "recipe"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        server = _require_server(ctx, str(args.get("server") or ""))
        recipe_name = str(args.get("recipe") or "")
        spec = RECIPES.get(recipe_name)
        if spec is None:
            raise ToolError("未知配方。")
        script = fill_recipe(recipe_name, args.get("params") or {})
        stdin = None
        if spec.get("secret"):
            secret = load_secret(recipe_account(server.name, spec["secret"]))
            if not secret:
                return {
                    "ok": False,
                    "error": f"缺少密码。请运行 genius-coder server secret {server.name} {spec['secret']}",
                }
            script = wrap_secret_script(script)
            stdin = secret
        if stdin and stdin in script:
            return {"ok": False, "error": "拒绝执行：密码出现在了命令文本里。"}
        result = run_remote(server, ctx.config, script, timeout=600, stdin_data=stdin)
        result["recipe"] = recipe_name
        return result


class SSHUpload(Tool):
    name = "ssh_upload"
    description = "用 SFTP 把工作区里的文件上传到远程路径。"
    parameters = obj_schema(
        {
            "server": {"type": "string"},
            "local_path": {"type": "string"},
            "remote_path": {"type": "string"},
        },
        ["server", "local_path", "remote_path"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        server = _require_server(ctx, str(args.get("server") or ""))
        local = resolve_path(ctx, args.get("local_path"), must_exist=True)
        if local.is_dir():
            raise ToolError("当前只上传单个文件。")
        remote_path = str(args.get("remote_path") or "")
        if not remote_path or remote_path.startswith("-"):
            raise ToolError("remote_path 不合法。")
        from genius_coder.sshutil import upload

        upload(server, ctx.config, local, remote_path)
        return {"ok": True, "local_path": str(local), "remote_path": remote_path}


def _require_server(ctx: ToolContext, name: str):
    server = find_server(ctx.config, name)
    if server is None:
        raise ToolError(f"库存里没有服务器 {name}。先用 genius-coder server add 添加。")
    return server


def remote_tools() -> list[Tool]:
    return [ServerList(), SSHExec(), SSHMonitor(), SSHRecipe(), SSHUpload()]
