"""Inventory health: disk, memory, failed services, and TLS expiry."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import httpx

from genius_coder.config import ServerConfig, WatchConfig
from genius_coder.paths import ensure_home, home

METRICS_SCRIPT = r"""set +e
python3 - << 'PY' || python - << 'PY'
import os, shutil
disk = shutil.disk_usage("/")
print("disk_percent=%d" % (disk.used * 100 / disk.total))
mem = open("/proc/meminfo").read()
total = int(next(line.split()[1] for line in mem.splitlines() if line.startswith("MemTotal")))
avail = int(next(line.split()[1] for line in mem.splitlines() if line.startswith("MemAvailable")))
print("mem_percent=%d" % ((total - avail) * 100 / total))
PY
failed=$(systemctl --failed --no-legend --no-pager 2>/dev/null | grep -c . || true)
echo "failed_units=${failed:-0}"
"""


def parse_metrics(text: str) -> dict:
    values = {}
    for key in ("disk_percent", "mem_percent", "failed_units"):
        match = re.search(rf"{key}=(\d+)", text or "")
        values[key] = int(match.group(1)) if match else None
    return values


def assess(metrics: dict, cert_days: int | None, config: WatchConfig) -> list[str]:
    from genius_coder.i18n import t

    alerts = []
    disk = metrics.get("disk_percent")
    memory = metrics.get("mem_percent")
    failed = metrics.get("failed_units")
    if disk is not None and disk >= config.disk_percent:
        alerts.append(t("watch.disk", used=disk, limit=config.disk_percent))
    if memory is not None and memory >= config.memory_percent:
        alerts.append(t("watch.memory", used=memory, limit=config.memory_percent))
    if failed:
        alerts.append(t("watch.failed", count=failed))
    if cert_days is not None and cert_days < config.cert_days:
        if cert_days < 0:
            alerts.append(t("watch.cert_expired"))
        else:
            alerts.append(t("watch.cert_soon", days=cert_days))
    return alerts


def days_until(expiry: datetime, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return (expiry - now).days


def check_server(server: ServerConfig, config: WatchConfig, *, probe, cert_expiry) -> dict:
    try:
        text = probe(server)
        metrics = parse_metrics(text)
        error = ""
    except Exception as exc:  # noqa: BLE001
        metrics = {}
        error = str(exc)
    host = server.tls_host or server.host
    try:
        expiry = cert_expiry(host, server.tls_port)
        remaining = days_until(expiry) if expiry else None
    except Exception as exc:  # noqa: BLE001
        expiry = None
        remaining = None
        error = (error + " " + str(exc)).strip()
    alerts = assess(metrics, remaining, config)
    if error and not metrics:
        from genius_coder.i18n import t

        alerts.append(t("watch.probe_failed", error=error))
    return {
        "server": server.name,
        "host": server.host,
        "metrics": metrics,
        "cert_days": remaining,
        "alerts": alerts,
        "ok": not alerts,
    }


def run_checks(servers: list[ServerConfig], config: WatchConfig, *, probe, cert_expiry, notify) -> dict:
    results = [check_server(server, config, probe=probe, cert_expiry=cert_expiry) for server in servers]
    alerts = [f"{row['server']}：{item}" for row in results for item in row["alerts"]]
    report = {"results": results, "alerts": alerts}
    _store(report)
    if alerts:
        notify("天才程序员 · 服务器告警", "\n".join(alerts), config.webhook_url)
    return report


_listeners: list = []


def add_listener(callback) -> None:
    _listeners.append(callback)


def notify(title: str, body: str, webhook_url: str = "", poster=None) -> None:
    ensure_home()
    record = {"title": title, "body": body, "webhook": bool(webhook_url)}
    path = home() / "alerts.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    if webhook_url:
        send = poster or _post
        send(webhook_url, {"title": title, "text": body})
    for callback in list(_listeners):
        try:
            callback(title, body)
        except Exception:
            continue


def _post(url: str, payload: dict) -> None:
    httpx.post(url, json=payload, timeout=15)


def _store(report: dict) -> None:
    ensure_home()
    (home() / "watch-latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ssh_probe(server, config) -> str:
    from genius_coder.sshutil import run_remote

    result = run_remote(server, config, METRICS_SCRIPT, timeout=40)
    return str(result.get("stdout") or "")


def fetch_cert_expiry(host: str, port: int):
    import socket
    import ssl

    context = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=8) as sock:
        with context.wrap_socket(sock, server_hostname=host) as wrapped:
            cert = wrapped.getpeercert()
    if not cert or "notAfter" not in cert:
        return None
    return datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)


def latest_report() -> dict:
    path = home() / "watch-latest.json"
    if not path.is_file():
        return {"results": [], "alerts": []}
    return json.loads(path.read_text(encoding="utf-8"))
