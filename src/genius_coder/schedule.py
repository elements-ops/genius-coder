"""Cron-like jobs that run while the app is open, with optional Windows Task Scheduler registration."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from genius_coder.config import AppConfig, find_server
from genius_coder.encodingutil import decode_output
from genius_coder.i18n import t
from genius_coder.paths import ensure_home, home
from genius_coder.safety.policy import Risk, classify_command
from genius_coder.watch import notify as watch_notify

_KINDS = {"backup", "audit", "prompt"}
_FIELD = re.compile(r"^(\*|\*/\d+|\d+(?:-\d+)?)(?:/\d+)?(?:,(?:\*|\*/\d+|\d+(?:-\d+)?)(?:/\d+)?)*$")
_REMOTE_PATH = re.compile(r"^/[A-Za-z0-9_./-]{1,180}$")


def jobs_path() -> Path:
    return home() / "schedules.json"


def history_path() -> Path:
    return home() / "schedule-history.jsonl"


def inbox_path() -> Path:
    return home() / "schedule-inbox.json"


def load_jobs() -> list[dict]:
    path = jobs_path()
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("jobs") or [])


def save_jobs(jobs: list[dict]) -> None:
    ensure_home()
    jobs_path().write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _field_match(field: str, value: int, low: int, high: int) -> bool:
    if not _FIELD.fullmatch(field):
        return False
    for part in field.split(","):
        step = 1
        body = part
        if "/" in part:
            body, step_text = part.split("/", 1)
            step = int(step_text)
            if step <= 0:
                return False
        if body == "*":
            start, end = low, high
        elif "-" in body:
            start_text, end_text = body.split("-", 1)
            start, end = int(start_text), int(end_text)
        else:
            start = end = int(body)
        if start <= value <= end and (value - start) % step == 0:
            return True
    return False


def parse_cron(expression: str) -> list[str]:
    fields = (expression or "").split()
    if len(fields) != 5 or any(not _FIELD.fullmatch(field) for field in fields):
        raise ValueError("cron 需要 5 段：分 时 日 月 周。")
    return fields


def cron_matches(expression: str, when: datetime) -> bool:
    minute, hour, day, month, dow = parse_cron(expression)
    py_dow = when.weekday()
    cron_dow = (py_dow + 1) % 7
    dow_ok = _field_match(dow, cron_dow, 0, 7) or (cron_dow == 0 and _field_match(dow, 7, 0, 7))
    return (
        _field_match(minute, when.minute, 0, 59)
        and _field_match(hour, when.hour, 0, 23)
        and _field_match(day, when.day, 1, 31)
        and _field_match(month, when.month, 1, 12)
        and dow_ok
    )


def _stamp(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def is_due(job: dict, when: datetime) -> bool:
    if not job.get("enabled", True):
        return False
    if not cron_matches(str(job.get("cron") or ""), when):
        return False
    last = _stamp(job.get("last_run"))
    if last is None:
        return True
    return last.replace(second=0, microsecond=0) != when.replace(second=0, microsecond=0)


def add_job(
    *,
    name: str,
    kind: str,
    cron: str,
    server: str = "",
    remote_path: str = "/var/lib/genius-coder",
    workspace: str = "",
    prompt: str = "",
    channels: list[str] | None = None,
) -> dict:
    if kind not in _KINDS:
        raise ValueError("任务类型只能是 backup、audit 或 prompt。")
    if not name.strip():
        raise ValueError("任务名称不能为空。")
    parse_cron(cron)
    if kind == "backup":
        if not _REMOTE_PATH.fullmatch(remote_path) or ".." in remote_path:
            raise ValueError("备份路径必须是不含 .. 的绝对路径。")
    if kind == "prompt" and not prompt.strip():
        raise ValueError("自定义任务需要提示词。")
    job = {
        "id": "job_" + uuid.uuid4().hex[:12],
        "name": name.strip(),
        "kind": kind,
        "cron": cron,
        "enabled": True,
        "server": server,
        "remote_path": remote_path,
        "workspace": workspace,
        "prompt": prompt,
        "channels": channels or ["gui", "tray"],
        "last_run": None,
    }
    jobs = load_jobs()
    jobs.append(job)
    save_jobs(jobs)
    return job


def remove_job(job_id: str) -> bool:
    jobs = load_jobs()
    kept = [job for job in jobs if job["id"] != job_id]
    save_jobs(kept)
    return len(kept) != len(jobs)


def _backup_command(job: dict, when: datetime) -> str:
    path = job.get("remote_path") or "/var/lib/genius-coder"
    if not _REMOTE_PATH.fullmatch(path) or ".." in path:
        raise ValueError("备份路径无效。")
    stamp = when.strftime("%Y%m%d%H%M%S")
    safe_name = re.sub(r"[^a-z0-9-]", "-", job["name"].lower()) or "backup"
    return (
        "mkdir -p /var/backups/genius-coder && "
        f"tar -C {path} -czf /var/backups/genius-coder/{safe_name}-{stamp}.tar.gz ."
    )


def _run_process(argv: list[str], cwd: Path) -> dict:
    import subprocess

    try:
        completed = subprocess.run(argv, cwd=str(cwd), capture_output=True, timeout=180, check=False)
    except FileNotFoundError:
        return {"ok": False, "exit_code": None, "stdout": "", "stderr": f"找不到 {argv[0]}"}
    stdout = decode_output(completed.stdout)
    stderr = decode_output(completed.stderr)
    return {
        "ok": completed.returncode in {0, 1},
        "exit_code": completed.returncode,
        "stdout": stdout[-8000:],
        "stderr": stderr[-4000:],
    }


def _audit(workspace: Path, process) -> dict:
    checks = []
    missing = []
    root = Path(workspace)
    candidates = [
        ("pip-audit", ["pip-audit", "--progress-spinner", "off", "--format", "json"]),
        ("npm", ["npm", "audit", "--json"]),
        ("osv-scanner", ["osv-scanner", "--format", "json", "."]),
    ]
    for name, argv in candidates:
        import shutil

        if shutil.which(argv[0]) is None and not (root / "node_modules" / ".bin" / argv[0]).exists():
            missing.append(name)
            continue
        result = process(argv, root)
        checks.append({"tool": name, "exit_code": result.get("exit_code"), "stdout": (result.get("stdout") or "")[-4000:]})
    summary = "、".join(item["tool"] for item in checks) or "没有已安装的扫描器"
    if missing:
        summary += "；未安装 " + "、".join(missing)
    return {"ok": True, "summary": summary, "checks": checks, "missing": missing}


def run_job(job: dict, config: AppConfig, *, when: datetime | None = None, remote=None, process=None, prompter=None) -> dict:
    moment = when or datetime.now(timezone.utc)
    outcome = {"id": job["id"], "name": job["name"], "kind": job["kind"], "ts": moment.isoformat(), "ok": False, "summary": ""}
    try:
        if job["kind"] == "backup":
            command = _backup_command(job, moment)
            risk, reason = classify_command(command)
            if risk == Risk.HARD_DENY:
                outcome["summary"] = reason
                outcome["ok"] = False
            elif remote is None:
                outcome["summary"] = "没有 SSH 执行器。"
            else:
                server = find_server(config, job.get("server") or "")
                if server is None:
                    outcome["summary"] = "没有找到要备份的服务器。"
                else:
                    result = remote(server, command)
                    outcome["ok"] = bool(result.get("ok"))
                    outcome["summary"] = "备份完成。" if outcome["ok"] else (result.get("stderr") or "备份失败。")
        elif job["kind"] == "audit":
            root = Path(job.get("workspace") or ".").expanduser()
            scanned = _audit(root, process or _run_process)
            outcome.update(scanned)
        elif job["kind"] == "prompt":
            if prompter is None:
                outcome["summary"] = "没有配置模型，自定义提示没有执行。"
            else:
                text = str(prompter(job.get("prompt") or ""))
                outcome["ok"] = True
                outcome["summary"] = text[:2000]
        else:
            outcome["summary"] = "未知任务类型。"
    except Exception as exc:  # noqa: BLE001 — record the job error instead of killing the loop
        outcome["summary"] = str(exc)
    _append_history(outcome)
    _mark_ran(job["id"], moment)
    return outcome


def _append_history(row: dict) -> None:
    ensure_home()
    with history_path().open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _mark_ran(job_id: str, when: datetime) -> None:
    jobs = load_jobs()
    for job in jobs:
        if job["id"] == job_id:
            job["last_run"] = when.isoformat()
    save_jobs(jobs)


def history(limit: int = 40) -> list[dict]:
    path = history_path()
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows[-limit:]


def inbox(limit: int = 20) -> list[dict]:
    path = inbox_path()
    if not path.is_file():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))
    return rows[-limit:]


def _push_inbox(row: dict) -> None:
    ensure_home()
    rows = inbox(50)
    rows.append({"name": row.get("name"), "summary": row.get("summary"), "ts": row.get("ts"), "ok": row.get("ok")})
    inbox_path().write_text(json.dumps(rows[-50:], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def deliver(config: AppConfig, job: dict, outcome: dict, *, poster=None) -> None:
    channels = set(job.get("channels") or [])
    title = t("schedule.alert_title", name=job.get("name") or "")
    body = outcome.get("summary") or ""
    if "gui" in channels:
        _push_inbox(outcome)
    if "tray" in channels:
        watch_notify(title, body, config.watch.webhook_url)
    if poster is None:
        return
    for name in ("telegram", "qq", "wecom"):
        if name in channels and getattr(config.channels, f"{name}_allow"):
            poster(name, f"{title}\n{body}")


def tick(config: AppConfig, *, when: datetime | None = None, remote=None, process=None, prompter=None, poster=None) -> list[dict]:
    moment = when or datetime.now(timezone.utc)
    done = []
    for job in load_jobs():
        if not is_due(job, moment):
            continue
        outcome = run_job(job, config, when=moment, remote=remote, process=process, prompter=prompter)
        deliver(config, job, outcome, poster=poster)
        done.append(outcome)
    return done


def windows_task_argv() -> list[str]:
    return [
        "schtasks",
        "/Create",
        "/TN",
        r"GeniusCoder\scheduler",
        "/SC",
        "MINUTE",
        "/MO",
        "1",
        "/TR",
        "genius-coder schedule tick",
        "/F",
    ]


def register_windows_task(*, confirmed: bool = False, runner=None) -> dict:
    argv = windows_task_argv()
    if os.name != "nt":
        return {"ok": False, "needs_confirm": True, "applied": False, "argv": argv, "error": "Windows 任务计划程序只在 Windows 上注册。应用打开时仍会按 cron 执行。"}
    if not confirmed:
        return {"ok": True, "needs_confirm": True, "applied": False, "argv": argv}
    if runner is None:
        import subprocess

        completed = subprocess.run(argv, capture_output=True, check=False)
        ok = completed.returncode == 0
        return {
            "ok": ok,
            "applied": ok,
            "argv": argv,
            "stdout": decode_output(completed.stdout),
            "stderr": decode_output(completed.stderr),
        }
    result = runner(argv)
    return {"ok": bool(result.get("ok")), "applied": bool(result.get("ok")), "argv": argv, **result}
