"""One-click deploy of a local project over SSH. Apply and rollback stay behind confirmation."""

from __future__ import annotations

import json
import re
import tarfile
from datetime import datetime, timezone
from pathlib import Path

from genius_coder.paths import ensure_home, home
from genius_coder.safety.policy import Risk, classify_command

_NAME = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
_DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SKIP = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".genius-coder",
}
_PORT = re.compile(r"['\"]?(\d{2,5})\s*:\s*(\d{2,5})")


def detect_stack(workspace: Path) -> str | None:
    root = Path(workspace)
    names = {path.name for path in root.iterdir()} if root.is_dir() else set()
    if names & {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"} or "Dockerfile" in names:
        return "docker"
    if "package.json" in names:
        return "node"
    if names & {"requirements.txt", "pyproject.toml", "Pipfile"}:
        return "python"
    if "index.html" in names or (root / "public" / "index.html").is_file() or (root / "dist" / "index.html").is_file():
        return "static"
    return None


def _validate(app_name: str, domain: str, email: str, port: int | None) -> None:
    if not _NAME.fullmatch(app_name or ""):
        raise ValueError("应用名只能是小写字母、数字和连字符。")
    if domain and not _DOMAIN.fullmatch(domain.lower()):
        raise ValueError("域名格式不正确。")
    if email and not _EMAIL.fullmatch(email):
        raise ValueError("邮箱格式不正确。")
    if port is not None and not 1 <= int(port) <= 65535:
        raise ValueError("端口必须在 1 到 65535 之间。")


def _compose_file(workspace: Path) -> str:
    for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        if (workspace / name).is_file():
            return name
    return "docker-compose.yml"


def _published_port(workspace: Path, default: int) -> int:
    for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
        path = workspace / name
        if not path.is_file():
            continue
        match = _PORT.search(path.read_text(encoding="utf-8", errors="replace"))
        if match:
            return int(match.group(1))
    return default


def _default_port(stack: str, workspace: Path, port: int | None) -> int | None:
    if port is not None:
        return int(port)
    if stack == "node":
        return 3000
    if stack == "python":
        return 8000
    if stack == "docker":
        return _published_port(workspace, 8080)
    return None


def app_root(app_name: str) -> str:
    return f"/var/lib/genius-coder/apps/{app_name}"


def _nginx(app_name: str, stack: str, domain: str, port: int | None) -> str:
    server_name = domain or "_"
    if stack == "static":
        location = f"        root {app_root(app_name)}/current;\n        index index.html;"
    else:
        location = (
            f"        proxy_pass http://127.0.0.1:{port};\n"
            "        proxy_set_header Host $host;\n"
            "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
            "        proxy_set_header X-Forwarded-Proto $scheme;"
        )
    return (
        "server {\n"
        "    listen 80;\n"
        f"    server_name {server_name};\n"
        "    location / {\n"
        f"{location}\n"
        "    }\n"
        "}\n"
    )


def _unit(app_name: str, stack: str, port: int | None) -> str:
    root = f"{app_root(app_name)}/current"
    if stack == "node":
        start = "/usr/bin/npm start"
        env = f"Environment=PORT={port}\n"
    elif stack == "python":
        start = f"{root}/.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port {port}"
        env = ""
    else:
        return ""
    return (
        "[Unit]\n"
        f"Description=GeniusCoder {app_name}\n"
        "After=network.target\n\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={root}\n"
        f"{env}"
        f"ExecStart={start}\n"
        "Restart=on-failure\n\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n"
    )


def _certbot(domain: str, email: str) -> str:
    if not domain:
        return ""
    if email:
        return f"certbot --nginx -d {domain} --non-interactive --agree-tos --email {email}"
    return f"certbot --nginx -d {domain} --non-interactive --agree-tos --register-unsafely-without-email"


def build_plan(
    workspace: Path,
    *,
    app_name: str,
    server: str,
    domain: str = "",
    email: str = "",
    port: int | None = None,
    release_id: str | None = None,
) -> dict:
    _validate(app_name, domain, email, port)
    stack = detect_stack(workspace)
    if stack is None:
        return {"ok": False, "error": "无法识别项目类型。需要 Docker、Node、Python 或静态页面。", "needs_confirm": False}
    chosen = _default_port(stack, workspace, port)
    release = release_id or datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    if not re.fullmatch(r"\d{14}", release):
        raise ValueError("发布编号必须是 14 位时间戳。")
    root = app_root(app_name)
    nginx = _nginx(app_name, stack, domain.lower() if domain else "", chosen)
    unit = _unit(app_name, stack, chosen)
    steps = _steps(app_name, stack, workspace, release, nginx, unit, domain.lower() if domain else "", email, chosen)
    risks = []
    for step in steps:
        command = step.get("command") or ""
        if not command:
            continue
        risk, reason = classify_command(command)
        risks.append({"id": step["id"], "risk": risk.value, "reason": reason})
    blocked = next((item for item in risks if item["risk"] == Risk.HARD_DENY.value), None)
    return {
        "ok": blocked is None,
        "needs_confirm": blocked is None,
        "applied": False,
        "stack": stack,
        "app": app_name,
        "server": server,
        "domain": domain.lower() if domain else "",
        "release_id": release,
        "remote_root": root,
        "nginx": nginx,
        "unit": unit,
        "steps": steps,
        "risks": risks,
        "error": blocked["reason"] if blocked else "",
    }


def _steps(app_name: str, stack: str, workspace: Path, release: str, nginx: str, unit: str, domain: str, email: str, port: int | None) -> list[dict]:
    root = app_root(app_name)
    archive = f"/tmp/genius-coder-{app_name}-{release}.tar.gz"
    rel = f"{root}/releases/{release}"
    prepare = "\n".join(
        [
            "set -euo pipefail",
            f"mkdir -p {root}/releases",
            f'rel="{rel}"',
            f'if [ -L "{root}/current" ]; then ln -sfn "$(readlink -f "{root}/current")" "{root}/previous"; fi',
            f'mkdir -p "$rel"',
            f'tar -xzf {archive} -C "$rel"',
            f'ln -sfn "$rel" "{root}/current"',
        ]
    )
    steps = [
        {"id": "upload", "title": "上传项目压缩包", "command": ""},
        {"id": "extract", "title": "解压并切换 current", "command": prepare},
    ]
    if stack == "node":
        steps.append(
            {
                "id": "install",
                "title": "安装 Node 依赖",
                "command": f'cd "{root}/current" && if [ -f package-lock.json ]; then npm ci --omit=dev; else npm install --omit=dev; fi',
            }
        )
    elif stack == "python":
        steps.append(
            {
                "id": "install",
                "title": "创建虚拟环境并安装依赖",
                "command": (
                    f'cd "{root}/current" && python3 -m venv .venv && '
                    'if [ -f requirements.txt ]; then .venv/bin/pip install -r requirements.txt; '
                    "elif [ -f pyproject.toml ]; then .venv/bin/pip install .; fi"
                ),
            }
        )
    elif stack == "docker":
        compose = _compose_file(workspace)
        steps.append(
            {
                "id": "compose",
                "title": "启动 docker compose",
                "command": f'cd "{root}/current" && docker compose -f {compose} up -d',
            }
        )
    if unit:
        service = f"/etc/systemd/system/genius-{app_name}.service"
        steps.append(
            {
                "id": "systemd",
                "title": "写入并启动 systemd 服务",
                "command": f"cat > {service} <<'GENIUS_EOF'\n{unit}GENIUS_EOF\nsystemctl daemon-reload && systemctl enable --now genius-{app_name}",
            }
        )
    site = f"/etc/nginx/sites-available/genius-{app_name}"
    steps.append(
        {
            "id": "nginx",
            "title": "写入 Nginx 反向代理并重载",
            "command": (
                "if [ -d /etc/nginx/sites-available ]; then "
                f"cat > {site} <<'GENIUS_EOF'\n{nginx}GENIUS_EOF\n"
                f"ln -sfn {site} /etc/nginx/sites-enabled/genius-{app_name}; "
                "else "
                f"cat > /etc/nginx/conf.d/genius-{app_name}.conf <<'GENIUS_EOF'\n{nginx}GENIUS_EOF\n"
                "fi\n"
                "nginx -t && systemctl reload nginx"
            ),
        }
    )
    cert = _certbot(domain, email)
    if cert:
        steps.append({"id": "https", "title": "申请 Let's Encrypt 证书", "command": cert})
    return steps


def guard_commands(commands: list[str]) -> dict | None:
    for command in commands:
        if not command:
            continue
        risk, reason = classify_command(command)
        if risk == Risk.HARD_DENY:
            return {"ok": False, "error": reason, "risk": risk.value, "command": command, "applied": False}
    return None


def make_archive(workspace: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)

    def _keep(info: tarfile.TarInfo):
        parts = Path(info.name).parts
        if any(part in _SKIP for part in parts):
            return None
        return info

    with tarfile.open(destination, "w:gz") as archive:
        archive.add(workspace, arcname=".", filter=_keep)
    return destination


def _state_path() -> Path:
    return home() / "deploys.json"


def _load_state() -> dict:
    path = _state_path()
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _store_release(server: str, app_name: str, stack: str, release_id: str) -> dict:
    ensure_home()
    data = _load_state()
    key = f"{server}:{app_name}"
    previous = (data.get(key) or {}).get("current")
    if previous == release_id:
        previous = (data.get(key) or {}).get("previous")
    record = {
        "server": server,
        "app": app_name,
        "stack": stack,
        "current": release_id,
        "previous": previous,
        "remote_root": app_root(app_name),
    }
    data[key] = record
    _state_path().write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return record


def release_state(server: str, app_name: str) -> dict | None:
    return _load_state().get(f"{server}:{app_name}")


def apply_plan(
    workspace: Path,
    *,
    app_name: str,
    server: str,
    domain: str = "",
    email: str = "",
    port: int | None = None,
    confirmed: bool = False,
    release_id: str | None = None,
    remote=None,
    uploader=None,
) -> dict:
    plan = build_plan(workspace, app_name=app_name, server=server, domain=domain, email=email, port=port, release_id=release_id)
    if not plan.get("ok"):
        return plan
    blocked = guard_commands([step.get("command") or "" for step in plan["steps"]])
    if blocked:
        return {**plan, **blocked, "ok": False, "needs_confirm": False}
    if not confirmed:
        return plan
    if remote is None or uploader is None:
        return {**plan, "ok": False, "error": "没有可用的 SSH 连接。", "applied": False}
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        archive = make_archive(workspace, Path(tmp) / "app.tar.gz")
        remote_archive = f"/tmp/genius-coder-{app_name}-{plan['release_id']}.tar.gz"
        uploader(archive, remote_archive)
    for step in plan["steps"]:
        command = step.get("command") or ""
        if not command:
            continue
        result = remote(command)
        step["result"] = {"ok": bool(result.get("ok")), "exit_code": result.get("exit_code"), "stderr": result.get("stderr") or ""}
        if not result.get("ok"):
            return {**plan, "ok": False, "applied": False, "error": f"{step['title']} 失败。", "failed_step": step["id"]}
    record = _store_release(server, app_name, plan["stack"], plan["release_id"])
    plan["applied"] = True
    plan["needs_confirm"] = False
    plan["state"] = record
    return plan


def rollback_plan(server: str, app_name: str) -> dict:
    _validate(app_name, "", "", None)
    state = release_state(server, app_name)
    if not state or not state.get("previous"):
        return {"ok": False, "error": "没有可以回滚的上一版。", "needs_confirm": False, "applied": False}
    root = state["remote_root"]
    previous = f"{root}/releases/{state['previous']}"
    stack = state["stack"]
    restart = "nginx -t && systemctl reload nginx"
    if stack in {"node", "python"}:
        restart = f"systemctl restart genius-{app_name}"
    elif stack == "docker":
        restart = f'cd "{root}/current" && docker compose up -d'
    command = f'ln -sfn "{previous}" "{root}/current" && ln -sfn "{root}/releases/{state["current"]}" "{root}/previous" && {restart}'
    blocked = guard_commands([command])
    if blocked:
        return blocked
    risk, reason = classify_command(command)
    return {
        "ok": True,
        "needs_confirm": True,
        "applied": False,
        "server": server,
        "app": app_name,
        "stack": stack,
        "release_id": state["previous"],
        "command": command,
        "risk": risk.value,
        "reason": reason,
    }


def apply_rollback(server: str, app_name: str, *, confirmed: bool = False, remote=None) -> dict:
    plan = rollback_plan(server, app_name)
    if not plan.get("ok"):
        return plan
    if not confirmed:
        return plan
    if remote is None:
        return {**plan, "ok": False, "error": "没有可用的 SSH 连接。"}
    result = remote(plan["command"])
    if not result.get("ok"):
        return {**plan, "ok": False, "applied": False, "error": "回滚命令失败。", "stderr": result.get("stderr") or ""}
    state = release_state(server, app_name) or {}
    record = _store_release(server, app_name, state.get("stack") or "", plan["release_id"])
    plan["applied"] = True
    plan["needs_confirm"] = False
    plan["state"] = record
    return plan
