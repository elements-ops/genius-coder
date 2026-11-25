"""Paramiko session helpers. Host keys are checked unless the user runs trust."""

from __future__ import annotations

from pathlib import Path

from genius_coder.config import AppConfig, ServerConfig
from genius_coder.paths import known_hosts_path
from genius_coder.safety.redact import redact_text
from genius_coder.secrets import load_secret, ssh_account
from genius_coder.textutil import clip


class SSHError(Exception):
    pass


def _password_for(server: ServerConfig) -> str | None:
    if server.auth != "password":
        return None
    return load_secret(ssh_account(server.name))


def connect(server: ServerConfig, config: AppConfig, *, strict: bool | None = None):
    try:
        import paramiko
    except ImportError as exc:
        raise SSHError("未安装 paramiko，无法使用 SSH。") from exc
    strict = config.safety.ssh_strict_host_key if strict is None else strict
    client = paramiko.SSHClient()
    host_file = known_hosts_path()
    if host_file.exists():
        client.load_host_keys(str(host_file))
    if strict:
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    else:
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    password = _password_for(server)
    if server.auth == "password" and not password:
        raise SSHError(f"未保存 {server.name} 的密码。请运行 genius-coder server password {server.name}")
    key_path = str(Path(server.key_path or "~/.ssh/id_ed25519").expanduser())
    kwargs = {
        "hostname": server.host,
        "port": server.port,
        "username": server.user,
        "timeout": 20,
        "banner_timeout": 20,
        "auth_timeout": 20,
        "look_for_keys": False,
        "allow_agent": False,
    }
    if server.auth == "key":
        kwargs["key_filename"] = key_path
    else:
        kwargs["password"] = password
    try:
        client.connect(**kwargs)
    except paramiko.BadHostKeyException as exc:
        raise SSHError("主机密钥与 known_hosts 不一致，已拒绝连接。") from exc
    except Exception as exc:  # noqa: BLE001 — paramiko raises several types
        message = redact_text(str(exc))
        lowered = message.lower()
        if "known_hosts" in lowered or "not found" in lowered or "host key" in lowered:
            raise SSHError(f"主机密钥未知或不受信任。请先运行 genius-coder server trust {server.name}") from exc
        raise SSHError(f"SSH 连接失败：{message}") from exc
    return client


def run_remote(
    server: ServerConfig,
    config: AppConfig,
    command: str,
    *,
    timeout: int,
    stdin_data: str | None = None,
) -> dict:
    client = connect(server, config)
    try:
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        if stdin_data is not None:
            payload = stdin_data if stdin_data.endswith("\n") else stdin_data + "\n"
            stdin.write(payload)
            stdin.flush()
            stdin.channel.shutdown_write()
        exit_code = stdout.channel.recv_exit_status()
        out, out_cut = clip(stdout.read().decode("utf-8", errors="replace"), 30000)
        err, err_cut = clip(stderr.read().decode("utf-8", errors="replace"), 8000)
        return {
            "ok": exit_code == 0,
            "exit_code": exit_code,
            "stdout": out,
            "stderr": err,
            "truncated": out_cut or err_cut,
            "server": server.name,
        }
    finally:
        client.close()


def trust_server(server: ServerConfig, config: AppConfig) -> str:
    client = connect(server, config, strict=False)
    try:
        host_file = known_hosts_path()
        host_file.parent.mkdir(parents=True, exist_ok=True)
        client.save_host_keys(str(host_file))
    finally:
        client.close()
    return str(known_hosts_path())


def upload(server: ServerConfig, config: AppConfig, local: Path, remote_path: str) -> None:
    client = connect(server, config)
    try:
        sftp = client.open_sftp()
        try:
            sftp.put(str(local), remote_path)
        finally:
            sftp.close()
    finally:
        client.close()
