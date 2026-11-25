"""Debugger command builders. They do not run unless a local debugger exists and the user authorized it."""

from __future__ import annotations

import shutil
from pathlib import Path


def cdb_argv(target: str, commands: list[str], log_path: str) -> list[str]:
    script = "; ".join(command.strip() for command in commands if command.strip())
    if not script.endswith("q"):
        script = script + "; q" if script else "q"
    return ["cdb", "-logo", log_path, "-c", script, target]


def x64dbg_script(commands: list[str]) -> str:
    allowed = {"bp", "bc", "run", "sti", "sto", "r", "db", "log"}
    lines = []
    for command in commands:
        word = command.strip().split(" ", 1)[0].lower()
        if word not in allowed:
            raise ValueError(f"不支持的 x64dbg 命令：{word}")
        lines.append(command.strip())
    return "\n".join(lines) + ("\n" if lines else "")


def x64dbg_argv(executable: str, target: str, script_path: str) -> list[str]:
    return [executable, "-c", script_path, target]


def debugger_available(name: str, which=shutil.which) -> str | None:
    names = {
        "cdb": ["cdb"],
        "x64dbg": ["x64dbg", "x96dbg"],
    }
    for candidate in names.get(name, []):
        found = which(candidate)
        if found:
            return found
    return None


def prepare_debug(action: str, target: Path, commands: list[str], workspace: Path, *, which=shutil.which) -> dict:
    if action == "cdb":
        exe = debugger_available("cdb", which)
        log_path = workspace / ".genius-coder" / "cdb.log"
        argv = cdb_argv(str(target), commands or ["r"], str(log_path))
        if exe:
            argv[0] = exe
        return {"backend": "cdb", "argv": argv, "executable": exe, "log": str(log_path)}
    if action == "x64dbg":
        script = x64dbg_script(commands or ["r"])
        script_path = workspace / ".genius-coder" / "x64dbg.txt"
        exe = debugger_available("x64dbg", which)
        return {
            "backend": "x64dbg",
            "script": script,
            "script_path": str(script_path),
            "argv": x64dbg_argv(exe or "x64dbg", str(target), str(script_path)),
            "executable": exe,
        }
    raise ValueError("调试后端只能是 cdb 或 x64dbg。")
