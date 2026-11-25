"""Command risk classes. This is a text policy, not a sandbox."""

from __future__ import annotations

import re
from enum import Enum
from pathlib import Path


class Risk(str, Enum):
    SAFE = "safe"
    DANGEROUS = "dangerous"
    HARD_DENY = "hard_deny"


_HARD: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bformat-volume\b"), "risk.label.format_volume"),
    (re.compile(r"\bformat\s+[a-z]:"), "risk.label.format_drive"),
    (re.compile(r"\bclear-disk\b"), "risk.label.clear_disk"),
    (re.compile(r"\bdiskpart\b"), "risk.label.diskpart"),
    (re.compile(r"\bcipher\s+/w\b"), "risk.label.cipher"),
    (re.compile(r"\bmkfs(\.\w+)?\b"), "risk.label.mkfs"),
    (re.compile(r"\bdd\b[^\n]*\bof=/dev/"), "risk.label.dd"),
    (re.compile(r"\b(shutdown\s+/[sr]|stop-computer|restart-computer)\b"), "risk.label.shutdown_force"),
    (re.compile(r"\brm\s+-[a-z]*rf\s+/(?:\s|$|[)'\"])"), "risk.label.rm_root"),
    (re.compile(r"\brm\s+-[a-z]*rf\s+~(?:\s|$)"), "risk.label.rm_home"),
    (re.compile(r"remove-item\b[^\n]*-recurse[^\n]*([a-z]:\\|\\\\|['\"]c:\\)", re.I), "risk.label.remove_system"),
    (re.compile(r"\bdel\s+/[a-z]*s[a-z]*[^\n]*[a-z]:\\", re.I), "risk.label.del_drive"),
]

_DANGEROUS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\brm\s+-[a-z]*r"), "risk.label.rm_recursive"),
    (re.compile(r"remove-item\b[^\n]*-recurse"), "risk.label.rm_recursive"),
    (re.compile(r"\bdel\s+/[sqf]"), "risk.label.del_batch"),
    (re.compile(r"\bgit\s+push\b"), "risk.label.git_push"),
    (re.compile(r"\bgit\s+reset\s+--hard\b"), "risk.label.git_reset"),
    (re.compile(r"\bgit\s+clean\b"), "risk.label.git_clean"),
    (re.compile(r"\bdocker\s+system\s+prune\b"), "risk.label.docker_prune"),
    (re.compile(r"\bdocker\s+(rm|rmi|volume\s+rm)\b"), "risk.label.docker_rm"),
    (re.compile(r"\bdrop\s+(database|table|schema)\b"), "risk.label.drop"),
    (re.compile(r"\breg\s+delete\b"), "risk.label.reg_delete"),
    (re.compile(r"\bsc\s+delete\b"), "risk.label.sc_delete"),
    (re.compile(r"\bnet\s+user\b"), "risk.label.net_user"),
    (re.compile(r"\b(winget|choco|scoop)\s+uninstall\b"), "risk.label.uninstall"),
    (re.compile(r"iwr\b[^\n]*\|\s*iex\b"), "risk.label.download_exec"),
    (re.compile(r"invoke-webrequest\b[^\n]*\|\s*invoke-expression\b"), "risk.label.download_exec"),
    (re.compile(r"\b(curl|wget)\b[^\n]*\|\s*(ba)?sh\b"), "risk.label.download_exec"),
    (re.compile(r"\binvoke-expression\b"), "risk.label.iex"),
    (re.compile(r"\bchmod\s+-R\s+777\b"), "risk.label.chmod"),
    (re.compile(r"\bset-executionpolicy\b[^\n]*unrestricted"), "risk.label.execpolicy"),
    (re.compile(r"\bbcdedit\b"), "risk.label.bcdedit"),
    (re.compile(r"\bshutdown\b"), "risk.label.shutdown"),
    (re.compile(r"\bsystemctl\s+(stop|disable|mask|restart)\b"), "risk.label.systemctl"),
    (re.compile(r"\b(userdel|useradd|passwd)\b"), "risk.label.user_change"),
]


def classify_command(command: str) -> tuple[Risk, str]:
    from genius_coder.i18n import t

    text = command or ""
    lowered = text.lower()
    for pattern, reason in _HARD:
        if pattern.search(lowered):
            return Risk.HARD_DENY, t("risk.hard", reason=t(reason))
    for pattern, reason in _DANGEROUS:
        if pattern.search(lowered):
            return Risk.DANGEROUS, t("risk.dangerous", reason=t(reason))
    return Risk.SAFE, ""


def needs_confirmation(risk: Risk, mode: str, hard_deny_requires_confirm: bool = True) -> bool:
    if risk == Risk.SAFE:
        return False
    if risk == Risk.DANGEROUS:
        return mode != "auto"
    if risk == Risk.HARD_DENY:
        return True if hard_deny_requires_confirm else mode != "auto"
    return True


def _outside_workspace(path_value: str | None, workspace: Path) -> bool:
    if not path_value:
        return False
    raw = Path(path_value).expanduser()
    if not raw.is_absolute():
        return False
    try:
        raw.resolve().relative_to(workspace.resolve())
        return False
    except ValueError:
        return True


def _command_blob(name: str, args: dict) -> str:
    """Only fields that are actually executed. Free-text notes must not trip the policy."""
    args = args or {}
    if name in {"run_command", "ssh_exec", "sandbox_run"}:
        return str(args.get("command") or "")
    if name == "debug_tool":
        parts = [str(args.get("action") or ""), str(args.get("target") or "")]
        parts.extend(str(item) for item in (args.get("commands") or []))
        return " ".join(parts)
    if name == "dev_tool":
        parts = [str(args.get("tool") or "")]
        parts.extend(str(item) for item in (args.get("args") or []))
        return " ".join(parts)
    if name == "plugin":
        return str((args or {}).get("command") or "")
    if name == "git":
        action = str(args.get("action") or "")
        extra = " --force" if args.get("force") else ""
        return f"git {action}{extra}"
    return ""


def classify_tool(
    name: str,
    args: dict,
    *,
    workspace: Path,
    file_scope: str,
) -> tuple[Risk, str]:
    args = args or {}
    command_risk, command_reason = classify_command(_command_blob(name, args))

    if name == "re_tool" and args.get("action") not in {None, "detect"}:
        from genius_coder.i18n import t

        tool_risk, tool_reason = Risk.DANGEROUS, t("risk.re")
    elif name == "debug_tool" and (args or {}).get("action") not in {None, "detect"}:
        from genius_coder.i18n import t

        tool_risk, tool_reason = Risk.DANGEROUS, t("risk.debug")
    elif name in {"toolchain_install", "ssh_recipe", "ssh_upload", "sandbox_run"}:
        from genius_coder.i18n import t

        tool_risk, tool_reason = Risk.DANGEROUS, t("risk.install")
    elif name == "browser":
        from genius_coder.browser import is_risky

        blob = " ".join(str(args.get(key) or "") for key in ("action", "url", "selector", "value", "text"))
        if is_risky(str(args.get("action") or ""), blob):
            from genius_coder.i18n import t

            tool_risk, tool_reason = Risk.DANGEROUS, t("risk.browser")
        else:
            tool_risk, tool_reason = Risk.SAFE, ""
    elif name == "git" and args.get("action") in {"push", "reset", "clean", "checkout"}:
        from genius_coder.i18n import t

        tool_risk, tool_reason = Risk.DANGEROUS, t("risk.git")
    elif name in {"write_file", "edit_file"} and file_scope == "machine":
        target = args.get("path")
        if _outside_workspace(str(target) if target else None, workspace):
            from genius_coder.i18n import t

            tool_risk, tool_reason = Risk.DANGEROUS, t("risk.outside")
        else:
            tool_risk, tool_reason = Risk.SAFE, ""
    else:
        tool_risk, tool_reason = Risk.SAFE, ""

    rank = {Risk.SAFE: 0, Risk.DANGEROUS: 1, Risk.HARD_DENY: 2}
    if rank[command_risk] >= rank[tool_risk] and command_risk != Risk.SAFE:
        return command_risk, command_reason
    if tool_risk != Risk.SAFE:
        return tool_risk, tool_reason
    return Risk.SAFE, ""
