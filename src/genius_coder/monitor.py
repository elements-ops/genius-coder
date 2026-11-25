"""SSH samples, history, threshold alerts, and confirmed remediation playbooks."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from genius_coder.config import AppConfig, MonitorConfig
from genius_coder.i18n import t
from genius_coder.paths import ensure_home, home
from genius_coder.safety.policy import Risk, classify_command
from genius_coder.watch import notify as watch_notify
from genius_coder.watch import parse_metrics

MONITOR_SCRIPT = r"""set +e
python3 - << 'PY' || python - << 'PY'
import os, shutil
disk = shutil.disk_usage("/")
print("disk_percent=%d" % (disk.used * 100 / max(disk.total, 1)))
mem = open("/proc/meminfo").read()
total = int(next(line.split()[1] for line in mem.splitlines() if line.startswith("MemTotal")))
avail = int(next(line.split()[1] for line in mem.splitlines() if line.startswith("MemAvailable")))
print("mem_percent=%d" % ((total - avail) * 100 / max(total, 1)))
try:
    idle = float(open("/proc/stat").readline().split()[4])
    print("cpu_percent=%d" % max(0, min(100, 100 - idle / 100)))
except Exception:
    print("cpu_percent=0")
PY
read load1 _ < /proc/loadavg
echo "load1=${load1:-0}"
echo "uptime_sec=$(cut -d. -f1 /proc/uptime)"
failed=$(systemctl --failed --no-legend --no-pager 2>/dev/null | grep -c . || true)
echo "failed_units=${failed:-0}"
systemctl is-active ssh 2>/dev/null | awk '{print "service:ssh="$1}'
"""

PLAYBOOKS = {
    "restart_service": "systemctl restart {service}",
    "clean_logs": "journalctl --vacuum-time=7d",
    "clean_disk": "find /var/tmp -type f -mtime +7 -delete",
}


def parse_sample(text: str) -> dict:
    metrics = parse_metrics(text)
    sample = {
        "cpu_percent": _number(text, "cpu_percent"),
        "mem_percent": metrics.get("mem_percent"),
        "disk_percent": metrics.get("disk_percent"),
        "load1": _number(text, "load1", float),
        "uptime_sec": _number(text, "uptime_sec"),
        "failed_units": metrics.get("failed_units"),
        "services": _services(text),
    }
    return sample


def assess_sample(sample: dict, config: MonitorConfig) -> list[str]:
    alerts = []
    if _over(sample.get("cpu_percent"), config.cpu_percent):
        alerts.append(t("monitor.cpu", used=sample["cpu_percent"], limit=config.cpu_percent))
    if _over(sample.get("mem_percent"), config.memory_percent):
        alerts.append(t("monitor.mem", used=sample["mem_percent"], limit=config.memory_percent))
    if _over(sample.get("disk_percent"), config.disk_percent):
        alerts.append(t("monitor.disk", used=sample["disk_percent"], limit=config.disk_percent))
    if sample.get("load1") is not None and float(sample["load1"]) >= float(config.load_limit):
        alerts.append(t("monitor.load", used=sample["load1"], limit=config.load_limit))
    if sample.get("failed_units"):
        alerts.append(t("monitor.failed", count=sample["failed_units"]))
    return alerts


def due(last_at: datetime | None, interval_minutes: int, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if last_at is None:
        return True
    return now - last_at >= timedelta(minutes=interval_minutes)


def probe_server(server, config: AppConfig) -> str:
    from genius_coder.sshutil import run_remote

    result = run_remote(server, config, MONITOR_SCRIPT, timeout=40)
    return str(result.get("stdout") or "")


def collect(server_name: str, text: str, config: MonitorConfig) -> dict:
    sample = parse_sample(text)
    alerts = assess_sample(sample, config)
    row = {"server": server_name, "ts": datetime.now(timezone.utc).isoformat(), **sample, "alerts": alerts}
    _insert(row)
    return row


def history(server_name: str | None = None, limit: int = 48) -> list[dict]:
    connection = _connect()
    if server_name:
        rows = connection.execute(
            "SELECT payload FROM samples WHERE server = ? ORDER BY id DESC LIMIT ?",
            (server_name, limit),
        ).fetchall()
    else:
        rows = connection.execute("SELECT payload FROM samples ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    connection.close()
    return [json.loads(row["payload"]) for row in reversed(rows)]


def deliver(config: AppConfig, alerts: list[str], *, channel_poster=None) -> None:
    if not alerts:
        return
    body = "\n".join(alerts)
    watch_notify(t("monitor.alert_title"), body, config.watch.webhook_url)
    if channel_poster is None:
        return
    for name in ("telegram", "qq", "wecom"):
        if getattr(config.channels, f"{name}_allow"):
            channel_poster(name, body)


def playbook_plan(name: str, *, service: str, config: AppConfig) -> dict:
    template = PLAYBOOKS.get(name)
    if template is None:
        raise ValueError(t("monitor.unknown_playbook"))
    if name == "restart_service" and not service:
        raise ValueError(t("monitor.need_service"))
    command = template.format(service=service or "ssh")
    risk, reason = classify_command(command)
    confirm = remediation_needs_confirm(config, risk)
    return {"name": name, "command": command, "risk": risk.value, "reason": reason, "needs_confirm": confirm}


def remediation_needs_confirm(config: AppConfig, risk: Risk) -> bool:
    if risk == Risk.HARD_DENY:
        return True
    if config.monitor.auto_remediate and config.safety.mode == "auto":
        return False
    return True


def _over(value, limit) -> bool:
    return value is not None and float(value) >= float(limit)


def _number(text: str, key: str, caster=int):
    import re

    match = re.search(rf"{key}=([0-9.]+)", text or "")
    if not match:
        return None
    try:
        return caster(match.group(1))
    except ValueError:
        return None


def _services(text: str) -> dict:
    found = {}
    for line in (text or "").splitlines():
        if line.startswith("service:") and "=" in line:
            name, status = line.split("=", 1)
            found[name.removeprefix("service:")] = status.strip()
    return found


def _connect() -> sqlite3.Connection:
    ensure_home()
    connection = sqlite3.connect(home() / "monitor.sqlite")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            server TEXT NOT NULL,
            payload TEXT NOT NULL
        )
        """
    )
    return connection


def _insert(row: dict) -> None:
    connection = _connect()
    connection.execute("INSERT INTO samples (server, payload) VALUES (?, ?)", (row["server"], json.dumps(row, ensure_ascii=False)))
    connection.commit()
    connection.close()
