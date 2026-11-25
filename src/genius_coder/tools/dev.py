"""Git, GitHub, compilers, package managers, and reverse-engineering CLIs."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from genius_coder.catalogs import DEV_TOOLS, RE_TOOLS, TOOLCHAIN
from genius_coder.secrets import load_secret
from genius_coder.tools.base import Tool, ToolContext, ToolError, obj_schema
from genius_coder.tools.files import resolve_path, run_process

_GIT_ACTIONS = {"status", "diff", "log", "add", "commit", "checkout", "branch", "show", "push", "reset", "clean"}


def build_git_commands(workspace: Path, args: dict) -> list[list[str]]:
    action = str(args.get("action") or "")
    if action not in _GIT_ACTIONS:
        raise ToolError("不支持的 git 操作。")
    base = ["git", "-C", str(workspace)]
    if action == "status":
        return [base + ["status", "--short", "--branch"]]
    if action == "diff":
        cmd = base + ["diff"]
        if args.get("staged"):
            cmd.append("--staged")
        if args.get("ref"):
            _reject_flag(str(args["ref"]))
            cmd.append(str(args["ref"]))
        return [cmd]
    if action == "log":
        limit = int(args.get("limit") or 15)
        return [base + ["log", f"-n{limit}", "--oneline", "--decorate"]]
    if action == "show":
        ref = str(args.get("ref") or "HEAD")
        _reject_flag(ref)
        return [base + ["show", "--stat", ref]]
    if action == "branch":
        return [base + ["branch", "--verbose"]]
    if action == "add":
        paths = [str(item) for item in (args.get("paths") or [])]
        if not paths:
            raise ToolError("git add 需要 paths。")
        for path in paths:
            _reject_flag(path)
        return [base + ["add", "--", *paths]]
    if action == "commit":
        message = str(args.get("message") or "").strip()
        if not message:
            raise ToolError("commit 需要 message。")
        commands = []
        paths = [str(item) for item in (args.get("paths") or [])]
        if paths:
            for path in paths:
                _reject_flag(path)
            commands.append(base + ["add", "--", *paths])
        commands.append(base + ["commit", "-m", message])
        return commands
    if action == "checkout":
        ref = str(args.get("ref") or "").strip()
        _reject_flag(ref)
        if not ref:
            raise ToolError("checkout 需要 ref。")
        return [base + ["checkout", ref]]
    if action == "push":
        remote = str(args.get("remote") or "origin")
        _reject_flag(remote)
        cmd = base + ["push", remote]
        if args.get("branch"):
            branch = str(args["branch"])
            _reject_flag(branch)
            cmd.append(branch)
        if args.get("force"):
            cmd.append("--force-with-lease")
        return [cmd]
    if action == "reset":
        ref = str(args.get("ref") or "HEAD")
        _reject_flag(ref)
        return [base + ["reset", "--hard", ref]]
    if action == "clean":
        return [base + ["clean", "-fd"]]
    raise ToolError("未实现的 git 操作。")


def _reject_flag(value: str) -> None:
    if not value or value.startswith("-") or "\n" in value or "\x00" in value:
        raise ToolError(f"拒绝不安全的参数：{value!r}")


def build_github_argv(args: dict) -> list[str]:
    action = str(args.get("action") or "")
    repo = args.get("repo")
    if action == "repo_view":
        cmd = ["gh", "repo", "view"]
        if repo:
            cmd.append(str(repo))
        return cmd + ["--json", "name,description,url,defaultBranchRef"]
    if action == "issue_list":
        cmd = ["gh", "issue", "list", "--limit", str(int(args.get("limit") or 20))]
        if repo:
            cmd += ["--repo", str(repo)]
        return cmd
    if action == "issue_create":
        title = str(args.get("title") or "").strip()
        if not title:
            raise ToolError("创建 issue 需要 title。")
        cmd = ["gh", "issue", "create", "--title", title, "--body", str(args.get("body") or "")]
        if repo:
            cmd += ["--repo", str(repo)]
        return cmd
    if action == "pr_list":
        cmd = ["gh", "pr", "list", "--limit", str(int(args.get("limit") or 20))]
        if repo:
            cmd += ["--repo", str(repo)]
        return cmd
    if action == "pr_view":
        number = str(args.get("number") or "").strip()
        if not number or number.startswith("-"):
            raise ToolError("pr_view 需要 number。")
        cmd = ["gh", "pr", "view", number]
        if repo:
            cmd += ["--repo", str(repo)]
        return cmd
    if action == "pr_create":
        title = str(args.get("title") or "").strip()
        if not title:
            raise ToolError("创建 pull request 需要 title。")
        cmd = [
            "gh",
            "pr",
            "create",
            "--title",
            title,
            "--body",
            str(args.get("body") or ""),
            "--base",
            str(args.get("base") or "main"),
            "--head",
            str(args.get("head") or "HEAD"),
        ]
        if repo:
            cmd += ["--repo", str(repo)]
        return cmd
    raise ToolError("不支持的 GitHub 操作。可用 repo_view、issue_list、issue_create、pr_list、pr_view、pr_create。")


def github_api_request(args: dict) -> tuple[str, str, dict | None]:
    """Return method, url, json body for the REST fallback."""
    action = str(args.get("action") or "")
    repo = str(args.get("repo") or "")
    if repo.count("/") != 1:
        raise ToolError("不用 gh 时，repo 需要写成 owner/name。")
    root = "https://api.github.com"
    if action == "repo_view":
        return "GET", f"{root}/repos/{repo}", None
    if action == "issue_list":
        return "GET", f"{root}/repos/{repo}/issues?state=open&per_page={int(args.get('limit') or 20)}", None
    if action == "issue_create":
        title = str(args.get("title") or "").strip()
        if not title:
            raise ToolError("创建 issue 需要 title。")
        return "POST", f"{root}/repos/{repo}/issues", {"title": title, "body": str(args.get("body") or "")}
    if action == "pr_list":
        return "GET", f"{root}/repos/{repo}/pulls?state=open&per_page={int(args.get('limit') or 20)}", None
    if action == "pr_view":
        return "GET", f"{root}/repos/{repo}/pulls/{args.get('number')}", None
    if action == "pr_create":
        return (
            "POST",
            f"{root}/repos/{repo}/pulls",
            {
                "title": str(args.get("title") or ""),
                "body": str(args.get("body") or ""),
                "base": str(args.get("base") or "main"),
                "head": str(args.get("head") or ""),
            },
        )
    raise ToolError("该 GitHub 操作没有 REST 回退。")


def _which(names: list[str]) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def scan_toolchain(which=shutil.which) -> list[dict]:
    rows = []
    for item in TOOLCHAIN:
        found = None
        for name in item["names"]:
            path = which(name)
            if path:
                found = path
                break
        rows.append(
            {
                "id": item["id"],
                "label": item["label"],
                "installed": bool(found),
                "path": found,
            }
        )
    return rows


def choose_installer(preference: str, which=shutil.which, system: str | None = None) -> str | None:
    system = system or __import__("platform").system()
    if preference != "auto":
        return preference if which(preference) else None
    for name in ("winget", "scoop", "choco"):
        if which(name):
            return name
    if system != "Windows":
        return None
    return None


def install_argv(manager: str, package_id: str) -> list[str]:
    item = next((row for row in TOOLCHAIN if row["id"] == package_id), None)
    if item is None:
        known = "、".join(row["id"] for row in TOOLCHAIN)
        raise ToolError(f"未知工具链 {package_id}。可选：{known}")
    package = item.get(manager)
    if not package:
        raise ToolError(f"{item['label']} 没有 {manager} 包名。")
    if manager == "winget":
        return ["winget", "install", "-e", "--id", package, "--accept-package-agreements", "--accept-source-agreements"]
    if manager == "scoop":
        return ["scoop", "install", package]
    if manager == "choco":
        return ["choco", "install", package, "-y"]
    raise ToolError(f"未知安装器 {manager}。")


def scan_re_tools(which=shutil.which) -> list[dict]:
    rows = []
    for key, item in RE_TOOLS.items():
        found = None
        for name in item["names"]:
            path = which(name)
            if path:
                found = path
                break
        rows.append({"id": key, "label": item["label"], "installed": bool(found), "path": found, "headless": item["headless"]})
    return rows


_IDA_ENUM_SCRIPT = """import idautils
import idc

print("file", idc.get_input_file_path())
for ea in idautils.Functions():
    print(hex(ea), idc.get_func_name(ea))
idc.qexit(0)
"""


def build_re_argv(action: str, target: Path, workspace: Path, script: str | None, which=shutil.which) -> list[str]:
    if action == "radare2":
        exe = which("r2")
        if not exe:
            raise ToolError("未找到 radare2（r2）。")
        return [exe, "-q", "-e", "scr.color=0", "-e", "io.cache=true", "-c", "aaa; iI; afl", str(target)]
    if action == "rizin":
        exe = which("rizin")
        if not exe:
            raise ToolError("未找到 rizin。")
        return [exe, "-q", "-e", "scr.color=0", "-c", "aaa; iI; afl", str(target)]
    if action == "ilspy":
        exe = which("ilspycmd")
        if not exe:
            raise ToolError("未找到 ilspycmd。")
        out = workspace / ".genius-coder" / "decompiled" / target.stem
        out.mkdir(parents=True, exist_ok=True)
        return [exe, str(target), "-o", str(out)]
    if action == "ghidra":
        exe = which("analyzeHeadless") or which("analyzeHeadless.bat")
        if not exe:
            raise ToolError("未找到 Ghidra 的 analyzeHeadless。")
        project = workspace / ".genius-coder" / "ghidra"
        project.mkdir(parents=True, exist_ok=True)
        return [exe, str(project), "genius-coder", "-import", str(target), "-readOnly"]
    if action == "ida":
        exe = which("idat64") or which("idat")
        if not exe:
            raise ToolError("未找到 IDA 的 idat64 或 idat。")
        script_path = Path(script).expanduser() if script else workspace / ".genius-coder" / "ida_list_funcs.py"
        if script is None:
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text(_IDA_ENUM_SCRIPT, encoding="utf-8")
        if not script_path.is_file():
            raise ToolError("IDA 脚本不存在。")
        log = workspace / ".genius-coder" / "ida.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        return [exe, "-A", f"-S{script_path}", f"-L{log}", str(target)]
    raise ToolError("不支持的逆向动作。可用 detect、radare2、rizin、ilspy、ghidra、ida、x64dbg、dnspy。")


class GitTool(Tool):
    name = "git"
    description = "在工作区执行 git：status、diff、log、show、branch、add、commit、checkout、push、reset、clean。push 和会丢改动的操作需要确认。"
    parameters = obj_schema(
        {
            "action": {"type": "string", "description": "status/diff/log/show/branch/add/commit/checkout/push/reset/clean"},
            "paths": {"type": "array", "items": {"type": "string"}, "description": "add 或 commit 的路径"},
            "message": {"type": "string"},
            "ref": {"type": "string"},
            "remote": {"type": "string"},
            "branch": {"type": "string"},
            "staged": {"type": "boolean"},
            "limit": {"type": "integer"},
            "force": {"type": "boolean", "description": "push 时使用 --force-with-lease，而不是 --force"},
        },
        ["action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        commands = build_git_commands(ctx.workspace, args)
        outputs = []
        runner = (ctx.runners or {}).get("process", run_process)
        for argv in commands:
            result = runner(argv, ctx.workspace, ctx.config.safety.command_timeout_sec)
            outputs.append(result)
            if not result.get("ok", True):
                return {"ok": False, "steps": outputs}
        return {"ok": True, "steps": outputs}


class GitHubTool(Tool):
    name = "github"
    description = "通过 gh 或 GitHub API 查看仓库、issue 和 pull request。令牌用 GH_TOKEN、GITHUB_TOKEN 或凭据 github:token，不会写入日志。"
    parameters = obj_schema(
        {
            "action": {"type": "string"},
            "repo": {"type": "string", "description": "owner/name，可留空让 gh 使用当前仓库"},
            "title": {"type": "string"},
            "body": {"type": "string"},
            "number": {"type": "string"},
            "base": {"type": "string"},
            "head": {"type": "string"},
            "limit": {"type": "integer"},
        },
        ["action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        if shutil.which("gh"):
            argv = build_github_argv(args)
            runner = (ctx.runners or {}).get("process", run_process)
            result = runner(argv, ctx.workspace, ctx.config.safety.command_timeout_sec)
            result["via"] = "gh"
            return result
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or load_secret("github:token")
        if not token:
            return {"ok": False, "error": "没有找到 gh，也没有 GitHub 令牌。安装 GitHub CLI，或设置 GH_TOKEN。"}
        method, url, body = github_api_request(args)
        try:
            import httpx
        except ImportError:
            return {"ok": False, "error": "未安装 httpx。"}
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "genius-coder",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        with httpx.Client(timeout=60) as client:
            response = client.request(method, url, headers=headers, json=body)
        text = response.text[:20000]
        return {"ok": response.status_code < 400, "status": response.status_code, "via": "api", "body": text}


class DevTool(Tool):
    name = "dev_tool"
    description = "调用已安装的开发工具（code、python、node、npm、cargo、go、dotnet、编译器、调试器等）。参数是数组，不会经过 shell。"
    parameters = obj_schema(
        {
            "tool": {"type": "string", "description": "工具 id，例如 python、npm、cargo、dotnet、code"},
            "args": {"type": "array", "items": {"type": "string"}},
            "timeout_sec": {"type": "integer"},
        },
        ["tool"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        tool_id = str(args.get("tool") or "")
        spec = DEV_TOOLS.get(tool_id)
        if spec is None:
            known = "、".join(sorted(DEV_TOOLS))
            raise ToolError(f"不在允许的开发工具列表里。可选：{known}")
        exe = _which(spec["names"])
        if not exe:
            return {"ok": False, "error": f"未找到 {spec['label']}。可以先用 toolchain_scan / toolchain_install。"}
        argv = [exe, *[str(item) for item in (args.get("args") or [])]]
        timeout = int(args.get("timeout_sec") or ctx.config.safety.command_timeout_sec)
        runner = (ctx.runners or {}).get("process", run_process)
        result = runner(argv, ctx.workspace, timeout)
        result["tool"] = tool_id
        result["executable"] = exe
        return result


class ToolchainScan(Tool):
    name = "toolchain_scan"
    description = "检查 Python、Node、Git、JDK、.NET、Rust、Go、VS Code、编译器等是否已在 PATH 中。"
    parameters = obj_schema({})

    def run(self, args: dict, ctx: ToolContext) -> dict:
        return {"ok": True, "tools": scan_toolchain(), "re_tools": scan_re_tools()}


class ToolchainInstall(Tool):
    name = "toolchain_install"
    description = "在 Windows 上用 winget、scoop 或 choco 安装缺失的工具链。安装前会按安全策略确认。"
    parameters = obj_schema(
        {
            "package": {"type": "string", "description": "python、node、git、gh、jdk、dotnet、rust、go、vscode、vsbuildtools、cmake、ripgrep"},
            "manager": {"type": "string", "description": "auto、winget、scoop 或 choco"},
        },
        ["package"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        import platform

        if platform.system() != "Windows" and os.environ.get("GENIUS_CODER_ALLOW_INSTALL") != "1":
            return {"ok": False, "error": "自动安装只在 Windows 上执行，使用 winget、scoop 或 choco。"}
        manager = str(args.get("manager") or ctx.config.toolchain_installer or "auto")
        chosen = choose_installer(manager)
        if not chosen:
            return {"ok": False, "error": "没有找到 winget、scoop 或 choco。请先安装其中一个。"}
        argv = install_argv(chosen, str(args.get("package")))
        runner = (ctx.runners or {}).get("process", run_process)
        result = runner(argv, ctx.workspace, max(ctx.config.safety.command_timeout_sec, 600))
        result["manager"] = chosen
        result["argv"] = argv
        return result


class ReverseTool(Tool):
    name = "re_tool"
    description = (
        "调用本机已安装的逆向工具：radare2、rizin、Ghidra headless、ilspycmd、IDA idat、以及检测 x64dbg/dnSpy。"
        "只能分析你拥有合法权利的软件。必须 authorized=true，并用 rights_basis 说明依据（自有代码、雇主授权、开源许可等）。"
    )
    parameters = obj_schema(
        {
            "action": {"type": "string", "description": "detect、radare2、rizin、ilspy、ghidra、ida、x64dbg、dnspy"},
            "target": {"type": "string", "description": "要分析的文件"},
            "authorized": {"type": "boolean"},
            "rights_basis": {"type": "string", "description": "你为何有权分析它"},
            "script": {"type": "string", "description": "可选的 IDAPython 脚本路径"},
            "launch": {"type": "boolean", "description": "仅对 x64dbg/dnSpy：是否真的启动图形界面"},
        },
        ["action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        action = str(args.get("action") or "")
        if action == "detect":
            return {"ok": True, "tools": scan_re_tools()}
        if not args.get("authorized"):
            return {"ok": False, "error": "已拒绝。把 authorized 设为 true，并填写 rights_basis，确认你有权分析该软件。"}
        basis = str(args.get("rights_basis") or "").strip()
        if len(basis) < 4:
            return {"ok": False, "error": "请用 rights_basis 简述权利依据，例如自有代码、雇主授权或开源许可。"}
        if action in {"x64dbg", "dnspy"}:
            rows = {row["id"]: row for row in scan_re_tools()}
            row = rows.get(action)
            if not row or not row["installed"]:
                return {"ok": False, "error": f"未检测到 {action}。它主要是图形界面，本代理不会伪造调试会话。"}
            if not args.get("launch"):
                return {
                    "ok": True,
                    "launched": False,
                    "path": row["path"],
                    "message": "已检测到图形界面工具。当前不会自动操作它。若你确实要打开，把 launch 设为 true。",
                }
            target = resolve_path(ctx, args.get("target"), must_exist=True)
            runner = (ctx.runners or {}).get("process", run_process)
            return runner([row["path"], str(target)], ctx.workspace, 30)
        target = resolve_path(ctx, args.get("target"), must_exist=True)
        argv = build_re_argv(action, target, ctx.workspace, args.get("script"))
        from genius_coder.sandbox import prepare_execution

        decision = prepare_execution(
            ctx.config.sandbox,
            argv,
            ctx.workspace,
            for_reverse=True,
        )
        if decision["mode"] == "refuse":
            return {"ok": False, "error": decision["message"], "action": action}
        runner = (ctx.runners or {}).get("process", run_process)
        if decision["mode"] == "windows-sandbox":
            folder = ctx.workspace / ".genius-coder"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "genius-sandbox.cmd").write_text(decision["script"], encoding="utf-8")
            wsb_path = folder / "analysis.wsb"
            wsb_path.write_text(decision["wsb"], encoding="utf-8")
            if not decision.get("launch"):
                return {"ok": False, "error": "没有 Windows 沙盒可执行文件。", "wsb": str(wsb_path)}
            result = runner([*decision["launch"], str(wsb_path)], ctx.workspace, max(ctx.config.safety.command_timeout_sec, 180))
            result["sandbox"] = "windows-sandbox"
            result["wsb"] = str(wsb_path)
            return result
        result = runner(decision["argv"], ctx.workspace, max(ctx.config.safety.command_timeout_sec, 180))
        result["sandbox"] = decision["mode"]
        result["action"] = action
        result["rights_basis"] = basis
        return result


def dev_tools() -> list[Tool]:
    return [GitTool(), GitHubTool(), DevTool(), ToolchainScan(), ToolchainInstall(), ReverseTool()]
