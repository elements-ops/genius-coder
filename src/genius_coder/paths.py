"""Filesystem locations. GENIUS_CODER_HOME isolates tests and portable installs."""

from __future__ import annotations

import os
from pathlib import Path


def home() -> Path:
    override = os.environ.get("GENIUS_CODER_HOME")
    if override:
        path = Path(override).expanduser()
    else:
        path = Path.home() / ".genius-coder"
    return path


def ensure_home() -> Path:
    path = home()
    path.mkdir(parents=True, exist_ok=True)
    (path / "sessions").mkdir(exist_ok=True)
    (path / "audit").mkdir(exist_ok=True)
    global_memory_dir().mkdir(parents=True, exist_ok=True)
    (global_memory_dir() / "notes").mkdir(exist_ok=True)
    return path


def config_path() -> Path:
    return home() / "config.json"


def global_memory_dir() -> Path:
    return home() / "memory"


def project_memory_dir(workspace: Path) -> Path:
    return workspace / ".genius-coder" / "memory"


def audit_path() -> Path:
    return home() / "audit" / "audit.jsonl"


def known_hosts_path() -> Path:
    return home() / "known_hosts"


def secrets_path() -> Path:
    return home() / "secrets.json"


def sessions_dir() -> Path:
    return home() / "sessions"
