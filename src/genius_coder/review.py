"""Review staged changes with the configured model and local linters."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
from pathlib import Path

from genius_coder.encodingutil import decode_output

_SEVERITY = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_HOOK = """#!/bin/sh
# 天才程序员 pre-commit。作者：山泽野修
genius-coder review run --fail-on high
"""


def review_prompt(diff: str) -> str:
    return (
        "你是代码审查员。只根据下面的 diff 找出 bug、安全问题和风格问题。"
        "用 JSON 数组回答，每项包含 severity（critical、high、medium、low、info）、file、line、title、detail。"
        "不要建议关闭安全策略，不要给出可执行的危险命令。\n\nDIFF:\n"
        + diff[:20000]
    )


def staged_diff(workspace: Path, runner=None) -> str:
    argv = ["git", "diff", "--cached", "--"]
    if runner is None:
        import subprocess

        completed = subprocess.run(argv, cwd=str(workspace), capture_output=True, check=False)
        if completed.returncode != 0:
            return ""
        return decode_output(completed.stdout)
    result = runner(argv, workspace)
    return result.get("stdout") or ""


def linter_plan(workspace: Path, finder=None) -> list[tuple[str, list[str]]]:
    look = finder or shutil.which
    root = Path(workspace)
    commands: list[tuple[str, list[str]]] = []
    if look("ruff"):
        commands.append(("ruff", ["ruff", "check", "--output-format", "json", "."]))
    eslint = root / "node_modules" / ".bin" / ("eslint.cmd" if os.name == "nt" else "eslint")
    if look("eslint"):
        commands.append(("eslint", ["eslint", ".", "-f", "json"]))
    elif eslint.is_file():
        commands.append(("eslint", [str(eslint), ".", "-f", "json"]))
    if look("semgrep"):
        commands.append(("semgrep", ["semgrep", "--config", "auto", "--json", "--quiet", "."]))
    return commands


def parse_ruff(text: str) -> list[dict]:
    try:
        data = json.loads(text or "[]")
    except json.JSONDecodeError:
        return []
    findings = []
    for item in data if isinstance(data, list) else []:
        findings.append(
            {
                "severity": "medium",
                "file": str(item.get("filename") or ""),
                "line": int((item.get("location") or {}).get("row") or 0),
                "title": str((item.get("code") or "")),
                "detail": str(item.get("message") or ""),
                "source": "ruff",
            }
        )
    return findings


def parse_eslint(text: str) -> list[dict]:
    try:
        data = json.loads(text or "[]")
    except json.JSONDecodeError:
        return []
    findings = []
    for file_row in data if isinstance(data, list) else []:
        for message in file_row.get("messages") or []:
            severity = "high" if int(message.get("severity") or 1) >= 2 else "low"
            findings.append(
                {
                    "severity": severity,
                    "file": str(file_row.get("filePath") or ""),
                    "line": int(message.get("line") or 0),
                    "title": str(message.get("ruleId") or "eslint"),
                    "detail": str(message.get("message") or ""),
                    "source": "eslint",
                }
            )
    return findings


def parse_semgrep(text: str) -> list[dict]:
    try:
        data = json.loads(text or "{}")
    except json.JSONDecodeError:
        return []
    findings = []
    for item in data.get("results") or []:
        extra = item.get("extra") or {}
        raw = str(extra.get("severity") or "INFO").lower()
        if raw == "error":
            severity = "high"
        elif raw == "warning":
            severity = "medium"
        elif raw in _SEVERITY:
            severity = raw
        else:
            severity = "info"
        findings.append(
            {
                "severity": severity,
                "file": str(item.get("path") or ""),
                "line": int((item.get("start") or {}).get("line") or 0),
                "title": str(item.get("check_id") or "semgrep"),
                "detail": str(extra.get("message") or ""),
                "source": "semgrep",
            }
        )
    return findings


def parse_model_review(text: str) -> list[dict]:
    match = re.search(r"\[[\s\S]*\]", text or "")
    if not match:
        if (text or "").strip():
            return [{"severity": "info", "file": "", "line": 0, "title": "模型说明", "detail": text.strip()[:1000], "source": "model"}]
        return []
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return [{"severity": "info", "file": "", "line": 0, "title": "模型说明", "detail": text.strip()[:1000], "source": "model"}]
    findings = []
    for item in data if isinstance(data, list) else []:
        severity = str(item.get("severity") or "info").lower()
        if severity not in _SEVERITY:
            severity = "info"
        findings.append(
            {
                "severity": severity,
                "file": str(item.get("file") or ""),
                "line": int(item.get("line") or 0),
                "title": str(item.get("title") or "审查"),
                "detail": str(item.get("detail") or ""),
                "source": "model",
            }
        )
    return findings


def rank_findings(findings: list[dict]) -> list[dict]:
    return sorted(findings, key=lambda item: (_SEVERITY.get(item.get("severity") or "info", 4), item.get("file") or "", item.get("line") or 0))


def blocking(findings: list[dict], level: str) -> bool:
    limit = _SEVERITY.get(level, 1)
    return any(_SEVERITY.get(item.get("severity") or "info", 4) <= limit for item in findings)


def review(workspace: Path, *, model=None, runner=None, finder=None) -> dict:
    diff = staged_diff(workspace, runner)
    findings: list[dict] = []
    missing: list[str] = []
    present = {name for name, _argv in linter_plan(workspace, finder)}
    for name in ("ruff", "eslint", "semgrep"):
        if name not in present:
            missing.append(name)
    process = runner
    for name, argv in linter_plan(workspace, finder):
        if process is None:
            import subprocess

            completed = subprocess.run(argv, cwd=str(workspace), capture_output=True, check=False)
            text = decode_output(completed.stdout)
        else:
            text = (process(argv, workspace).get("stdout") or "")
        parser = {"ruff": parse_ruff, "eslint": parse_eslint, "semgrep": parse_semgrep}[name]
        findings.extend(parser(text))
    model_error = ""
    if model is not None and diff.strip():
        try:
            findings.extend(parse_model_review(model(diff)))
        except Exception as exc:  # noqa: BLE001 — local findings still stand when the model fails
            model_error = str(exc)
    ranked = rank_findings(findings)
    return {
        "ok": True,
        "diff": diff[:20000],
        "empty": not diff.strip(),
        "findings": ranked,
        "missing_tools": missing,
        "model_error": model_error,
    }


def hook_path(workspace: Path) -> Path:
    git_dir = workspace / ".git"
    if not git_dir.is_dir():
        raise ValueError("当前目录不是 Git 仓库，不能安装 pre-commit 钩子。")
    hooks = (git_dir / "hooks").resolve()
    hooks.mkdir(parents=True, exist_ok=True)
    path = (hooks / "pre-commit").resolve()
    if path.parent != hooks:
        raise ValueError("拒绝写出工作区外面的钩子。")
    return path


def install_hook(workspace: Path, *, confirmed: bool = False) -> dict:
    try:
        path = hook_path(workspace)
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "needs_confirm": False, "applied": False}
    if not confirmed:
        return {"ok": True, "needs_confirm": True, "applied": False, "path": str(path), "script": _HOOK}
    path.write_text(_HOOK, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return {"ok": True, "needs_confirm": False, "applied": True, "path": str(path)}
