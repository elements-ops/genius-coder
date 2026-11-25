"""Secret storage. Windows uses Credential Manager via keyring; tests use a file."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

from genius_coder.branding import SECRET_SERVICE
from genius_coder.paths import ensure_home, secrets_path


def prefer_file_store() -> bool:
    return os.environ.get("GENIUS_CODER_SECRET_STORE", "").lower() == "file"


def env_name_for(account: str) -> str:
    suffix = re.sub(r"[^A-Za-z0-9]", "_", account).upper()
    return f"GENIUS_CODER_SECRET_{suffix}"


def backend_name() -> str:
    if prefer_file_store():
        return "file"
    try:
        import keyring

        return "keyring:" + type(keyring.get_keyring()).__name__
    except Exception:
        return "file"


def store_secret(account: str, secret: str) -> str:
    if not account or not secret:
        raise ValueError("密钥和账户名都不能为空。")
    if prefer_file_store():
        _write_file(account, secret)
        return "file"
    try:
        import keyring

        keyring.set_password(SECRET_SERVICE, account, secret)
        return "keyring"
    except Exception:
        _write_file(account, secret)
        return "file"


def load_secret(account: str) -> str | None:
    from_env = os.environ.get(env_name_for(account))
    if from_env:
        return from_env
    if not prefer_file_store():
        try:
            import keyring

            value = keyring.get_password(SECRET_SERVICE, account)
            if value:
                return value
        except Exception:
            pass
    return _read_file().get(account)


def delete_secret(account: str) -> None:
    if not prefer_file_store():
        try:
            import keyring

            keyring.delete_password(SECRET_SERVICE, account)
        except Exception:
            pass
    data = _read_file()
    if account in data:
        data.pop(account, None)
        _dump_file(data)


def _read_file() -> dict[str, str]:
    path = secrets_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items()}


def _write_file(account: str, secret: str) -> None:
    data = _read_file()
    data[account] = secret
    _dump_file(data)


def _dump_file(data: dict[str, str]) -> None:
    ensure_home()
    path = secrets_path()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def provider_account(preset: str) -> str:
    return f"provider:{preset}"


def ssh_account(name: str) -> str:
    return f"ssh:{name}"


def recipe_account(server: str, secret_name: str) -> str:
    return f"recipe:{server}:{secret_name}"
