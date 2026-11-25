"""Filesystem, search, shell, and process tools."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from genius_coder.textutil import clip
from genius_coder.tools.base import Tool, ToolContext, ToolError, obj_schema

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".genius-coder"}


def resolve_path(ctx: ToolContext, raw: str | None, *, must_exist: bool = False) -> Path:
    if not raw or raw == ".":
        path = ctx.workspace
    else:
        candidate = Path(raw).expanduser()
        path = candidate if candidate.is_absolute() else ctx.workspace / candidate
    path = path.resolve()
    if ctx.config.safety.file_scope == "workspace":
        try:
            path.relative_to(ctx.workspace.resolve())
        except ValueError as exc:
            raise ToolError("路径超出工作区。把 safety.file_scope 改成 machine 才会允许访问外部路径。") from exc
    if must_exist and not path.exists():
        raise ToolError(f"路径不存在：{path}")
    return path


def _reject_git_dir(path: Path, workspace: Path) -> None:
    try:
        relative = path.resolve().relative_to(workspace.resolve())
    except ValueError:
        return
    if relative.parts and relative.parts[0] == ".git":
        raise ToolError("拒绝直接改写 .git 目录。请使用 git 工具。")


def run_process(argv: list[str], cwd: Path, timeout: int, stdin: str | None = None) -> dict:
    try:
        completed = subprocess.run(
            argv,
            cwd=str(cwd),
            input=stdin,
            capture_output=True,
            timeout=timeout,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout, _ = clip((exc.stdout or "") if isinstance(exc.stdout, str) else "", 4000)
        return {"ok": False, "timed_out": True, "exit_code": None, "stdout": stdout, "stderr": "命令超时。"}
    except FileNotFoundError:
        return {"ok": False, "error": f"找不到可执行文件：{argv[0]}"}
    stdout, out_cut = clip(completed.stdout or "", 30000)
    stderr, err_cut = clip(completed.stderr or "", 8000)
    return {
        "ok": completed.returncode == 0,
        "exit_code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": out_cut or err_cut,
    }


def bash_executable() -> str:
    """Pick a bash that can actually run a command.

    CreateProcess searches System32 before PATH, so a bare ``bash`` on Windows
    is the WSL launcher. That stub exits non-zero when no distribution is installed.
    """
    if os.name != "nt":
        return "bash"
    roots = [
        os.environ.get("ProgramW6432"),
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        r"C:\Program Files",
        r"C:\Program Files (x86)",
    ]
    seen: set[str] = set()
    for root in roots:
        if not root or root in seen:
            continue
        seen.add(root)
        for parts in (("Git", "bin", "bash.exe"), ("Git", "usr", "bin", "bash.exe")):
            candidate = os.path.join(root, *parts)
            if os.path.isfile(candidate):
                return candidate
    return "bash"


def shell_argv(shell: str, command: str) -> list[str]:
    if shell == "powershell":
        wrapped = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; " + command
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", wrapped]
    if shell == "cmd":
        return ["cmd", "/d", "/s", "/c", command]
    return [bash_executable(), "-lc", command]


def default_shell() -> str:
    return "powershell" if os.name == "nt" else "bash"


class ListDir(Tool):
    name = "list_dir"
    description = "列出目录。默认工作区根目录。用于在改代码前看清结构。"
    parameters = obj_schema(
        {
            "path": {"type": "string", "description": "相对工作区的目录，默认 ."},
            "max_entries": {"type": "integer", "description": "最多列出多少项，默认 200"},
        }
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        path = resolve_path(ctx, args.get("path") or ".", must_exist=True)
        if not path.is_dir():
            raise ToolError("该路径不是目录。")
        limit = int(args.get("max_entries") or 200)
        entries = []
        for child in sorted(path.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower())):
            kind = "dir" if child.is_dir() else "file"
            entries.append({"name": child.name, "type": kind})
            if len(entries) >= limit:
                break
        return {"ok": True, "path": str(path), "entries": entries, "truncated": len(list(path.iterdir())) > len(entries)}


class ReadFile(Tool):
    name = "read_file"
    description = "读取文本文件。用 start_line 和 max_lines 分段读大文件。不要用它读取密钥文件。"
    parameters = obj_schema(
        {
            "path": {"type": "string", "description": "文件路径"},
            "start_line": {"type": "integer", "description": "从 1 开始的行号，默认 1"},
            "max_lines": {"type": "integer", "description": "最多读取行数，默认 400"},
        },
        ["path"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        path = resolve_path(ctx, args.get("path"), must_exist=True)
        if path.is_dir():
            raise ToolError("这是目录，请用 list_dir。")
        if path.stat().st_size > 1_000_000:
            raise ToolError("文件超过 1MB，请缩小范围或换专用工具。")
        data = path.read_bytes()
        if b"\0" in data[:1024]:
            raise ToolError("这像是二进制文件。分析请用 re_tool，且只能分析你有权分析的软件。")
        text = data.decode("utf-8", errors="replace")
        lines = text.splitlines()
        start = max(1, int(args.get("start_line") or 1))
        count = max(1, int(args.get("max_lines") or 400))
        chunk = lines[start - 1 : start - 1 + count]
        return {
            "ok": True,
            "path": str(path),
            "start_line": start,
            "end_line": start - 1 + len(chunk),
            "total_lines": len(lines),
            "content": "\n".join(chunk),
            "truncated": start - 1 + len(chunk) < len(lines),
        }


class WriteFile(Tool):
    name = "write_file"
    description = "新建或覆盖文本文件。父目录不存在时会创建。不要写入密钥。"
    parameters = obj_schema(
        {
            "path": {"type": "string", "description": "文件路径"},
            "content": {"type": "string", "description": "完整文件内容"},
        },
        ["path", "content"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        path = resolve_path(ctx, args.get("path"))
        _reject_git_dir(path, ctx.workspace)
        if "content" not in args:
            raise ToolError("缺少 content。")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(args.get("content")), encoding="utf-8")
        return {"ok": True, "path": str(path), "bytes": path.stat().st_size}


class EditFile(Tool):
    name = "edit_file"
    description = "把文件中的 old 精确替换为 new。默认只替换一次；多处相同必须 replace_all=true。"
    parameters = obj_schema(
        {
            "path": {"type": "string"},
            "old": {"type": "string", "description": "要替换的原文，必须完全一致"},
            "new": {"type": "string", "description": "替换后的文本"},
            "replace_all": {"type": "boolean", "description": "为 true 时替换全部匹配"},
        },
        ["path", "old", "new"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        path = resolve_path(ctx, args.get("path"), must_exist=True)
        _reject_git_dir(path, ctx.workspace)
        old = str(args.get("old") or "")
        new = str(args.get("new") if args.get("new") is not None else "")
        if not old:
            raise ToolError("old 不能为空。")
        text = path.read_text(encoding="utf-8")
        count = text.count(old)
        if count == 0:
            return {"ok": False, "error": "没有找到要替换的原文。"}
        if count > 1 and not args.get("replace_all"):
            return {"ok": False, "error": f"找到 {count} 处匹配。请缩小 old，或设置 replace_all。"}
        updated = text.replace(old, new) if args.get("replace_all") else text.replace(old, new, 1)
        path.write_text(updated, encoding="utf-8")
        return {"ok": True, "path": str(path), "replacements": count if args.get("replace_all") else 1}


class SearchText(Tool):
    name = "search_text"
    description = "在工作区文本文件中搜索字符串。会跳过 .git、依赖目录和二进制文件。"
    parameters = obj_schema(
        {
            "query": {"type": "string"},
            "path": {"type": "string", "description": "起始目录，默认工作区"},
            "limit": {"type": "integer", "description": "最多返回多少条，默认 40"},
        },
        ["query"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        query = str(args.get("query") or "")
        if not query:
            raise ToolError("query 不能为空。")
        root = resolve_path(ctx, args.get("path") or ".", must_exist=True)
        limit = int(args.get("limit") or 40)
        hits: list[dict] = []
        files = [root] if root.is_file() else _walk(root)
        needle = query.lower()
        for file in files:
            if len(hits) >= limit:
                break
            try:
                if file.stat().st_size > 1_000_000:
                    continue
                data = file.read_bytes()
            except OSError:
                continue
            if b"\0" in data[:1024]:
                continue
            text = data.decode("utf-8", errors="replace")
            for number, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower():
                    snippet, _ = clip(line.strip(), 240)
                    try:
                        rel = str(file.resolve().relative_to(ctx.workspace.resolve()))
                    except ValueError:
                        rel = str(file)
                    hits.append({"path": rel, "line": number, "text": snippet})
                    if len(hits) >= limit:
                        break
        return {"ok": True, "query": query, "hits": hits}


class RunCommand(Tool):
    name = "run_command"
    description = (
        "在本机执行一条命令。Windows 默认 PowerShell，其他系统默认 bash。"
        "也可指定 shell 为 powershell、cmd 或 bash。危险命令会被安全策略拦住。"
    )
    parameters = obj_schema(
        {
            "command": {"type": "string", "description": "要执行的命令文本"},
            "shell": {"type": "string", "description": "powershell、cmd、bash，或留空自动选择"},
            "timeout_sec": {"type": "integer", "description": "超时秒数，默认取配置"},
        },
        ["command"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        command = str(args.get("command") or "").strip()
        if not command:
            raise ToolError("command 不能为空。")
        shell = str(args.get("shell") or default_shell()).lower()
        if shell not in {"powershell", "cmd", "bash"}:
            raise ToolError("shell 只能是 powershell、cmd 或 bash。")
        timeout = int(args.get("timeout_sec") or ctx.config.safety.command_timeout_sec)
        argv = shell_argv(shell, command)
        runner = (ctx.runners or {}).get("process", run_process)
        result = runner(argv, ctx.workspace, timeout)
        result["shell"] = shell
        return result


class ListProcesses(Tool):
    name = "list_processes"
    description = "列出本机占用内存较高的进程。命令行里的密钥会被隐藏。"
    parameters = obj_schema({"limit": {"type": "integer", "description": "默认 30"}})

    def run(self, args: dict, ctx: ToolContext) -> dict:
        limit = int(args.get("limit") or 30)
        try:
            import psutil
        except ImportError:
            return {"ok": False, "error": "未安装 psutil。"}
        rows = []
        for proc in psutil.process_iter(["pid", "name", "memory_info"]):
            info = proc.info
            rss = 0
            memory = info.get("memory_info")
            if memory is not None:
                rss = int(getattr(memory, "rss", 0) or 0)
            rows.append({"pid": info.get("pid"), "name": info.get("name"), "rss": rss})
        rows.sort(key=lambda item: item["rss"], reverse=True)
        return {"ok": True, "processes": rows[:limit]}


def _walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in _SKIP_DIRS and not name.startswith(".git")]
        for filename in filenames:
            yield Path(dirpath) / filename


def filesystem_tools() -> list[Tool]:
    return [ListDir(), ReadFile(), WriteFile(), EditFile(), SearchText(), RunCommand(), ListProcesses()]
