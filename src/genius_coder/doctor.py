"""Environment checks shown by `genius-coder doctor` and the web console."""

from __future__ import annotations

import platform
import shutil
import sqlite3
import sys

from genius_coder.config import load_config
from genius_coder.i18n import t
from genius_coder.paths import home
from genius_coder.providers.registry import resolve_api_key
from genius_coder.secrets import backend_name


def doctor_report() -> list[dict]:
    checks: list[dict] = []
    py_ok = sys.version_info >= (3, 11)
    checks.append({"name": "Python", "ok": py_ok, "detail": platform.python_version()})
    checks.append({"name": t("doctor.os"), "ok": True, "detail": platform.platform()})
    try:
        home().mkdir(parents=True, exist_ok=True)
        probe = home() / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        writable = True
        detail = str(home())
    except OSError as exc:
        writable = False
        detail = str(exc)
    checks.append({"name": t("doctor.data"), "ok": writable, "detail": detail})
    fts = False
    try:
        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        connection.close()
        fts = True
    except sqlite3.OperationalError:
        fts = False
    checks.append({"name": "SQLite FTS5", "ok": True, "detail": t("doctor.fts_ok") if fts else t("doctor.fts_bad")})
    try:
        config = load_config()
        key_ok = bool(resolve_api_key(config.provider))
        checks.append(
            {
                "name": t("doctor.key"),
                "ok": key_ok or config.provider.api_key_optional,
                "detail": f"{config.provider.preset} / {config.provider.model} / {t('doctor.ready') if key_ok else t('doctor.missing')}",
            }
        )
    except Exception as exc:  # noqa: BLE001
        checks.append({"name": t("doctor.config"), "ok": False, "detail": str(exc)})
    backend = backend_name()
    checks.append(
        {
            "name": t("doctor.secrets"),
            "ok": True,
            "detail": t("doctor.keyring") if backend.startswith("keyring") else t("doctor.file"),
        }
    )
    for program, label in (("git", "Git"), ("gh", "GitHub CLI"), ("ssh", "OpenSSH")):
        found = shutil.which(program)
        checks.append({"name": label, "ok": bool(found), "detail": found or t("doctor.not_path")})
    return checks
