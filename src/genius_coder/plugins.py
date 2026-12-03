"""Installable plugins. Loading only reads the declared entry inside the plugin directory."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from genius_coder.encodingutil import decode_output
from genius_coder.i18n import t
from genius_coder.paths import home

KNOWN_PERMISSIONS = {"read", "write_files", "run_command", "network", "ssh"}
MANIFEST = "genius-plugin.json"


def plugins_dir() -> Path:
    path = home() / "plugins"
    path.mkdir(parents=True, exist_ok=True)
    return path


def parse_manifest(payload: dict) -> dict:
    name = str(payload.get("name") or "")
    version = str(payload.get("version") or "")
    author = str(payload.get("author") or "")
    entry = str(payload.get("entry") or "")
    digest = str(payload.get("sha256") or "")
    permissions = payload.get("permissions") or []
    if not name or any(ch in name for ch in "/\\") or name.startswith("."):
        raise ValueError(t("plugin.bad_name"))
    if not version or not author or not entry or not digest:
        raise ValueError(t("plugin.manifest"))
    if not isinstance(permissions, list) or any(item not in KNOWN_PERMISSIONS for item in permissions):
        raise ValueError(t("plugin.permissions"))
    relative = Path(entry)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(t("plugin.entry"))
    return {
        "name": name,
        "version": version,
        "author": author,
        "permissions": list(permissions),
        "entry": entry.replace("\\", "/"),
        "sha256": digest.lower(),
    }


def verify_entry(root: Path, manifest: dict) -> None:
    entry = (root / manifest["entry"]).resolve()
    if not entry.is_relative_to(root.resolve()) or not entry.is_file():
        raise ValueError(t("plugin.outside"))
    digest = hashlib.sha256(entry.read_bytes()).hexdigest()
    if digest != manifest["sha256"]:
        raise ValueError(t("plugin.sha"))


def list_plugins() -> list[dict]:
    rows = []
    for path in sorted(plugins_dir().iterdir() if plugins_dir().is_dir() else []):
        record = _read_record(path)
        if record:
            rows.append(record)
    return rows


def load_enabled() -> list[dict]:
    loaded = []
    for row in list_plugins():
        if not row.get("enabled"):
            continue
        root = plugins_dir() / row["name"]
        entry = (root / row["entry"]).resolve()
        if not entry.is_relative_to(root.resolve()):
            continue
        loaded.append({**row, "text": entry.read_text(encoding="utf-8", errors="replace")[:8000]})
    return loaded


def install_tree(source: Path, *, confirmed: bool, expected_sha256: str = "") -> dict:
    manifest = parse_manifest(json.loads((source / MANIFEST).read_text(encoding="utf-8")))
    if expected_sha256 and expected_sha256.lower() != manifest["sha256"]:
        raise ValueError(t("plugin.index_sha"))
    verify_entry(source, manifest)
    target = plugins_dir() / manifest["name"]
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    record = {**manifest, "enabled": bool(confirmed), "source": "local"}
    _write_record(target, record)
    record["needs_confirm"] = not confirmed
    return record


def install_git(url: str, *, confirmed: bool, runner=None, expected_sha256: str = "") -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "plugin"
        _clone(url, dest, runner)
        record = install_tree(dest, confirmed=confirmed, expected_sha256=expected_sha256)
    record["source"] = url
    _write_record(plugins_dir() / record["name"], record)
    return record


def install_from_index(index: dict, name: str, *, confirmed: bool, runner=None) -> dict:
    match = next((item for item in index.get("plugins") or [] if item.get("name") == name), None)
    if match is None:
        raise ValueError(t("plugin.index_missing", name=name))
    return install_git(str(match["git"]), confirmed=confirmed, runner=runner, expected_sha256=str(match.get("sha256") or ""))


def set_enabled(name: str, enabled: bool) -> dict:
    path = plugins_dir() / name
    record = _read_record(path)
    if record is None:
        raise FileNotFoundError(name)
    record["enabled"] = enabled
    _write_record(path, record)
    return record


def uninstall(name: str) -> bool:
    path = plugins_dir() / name
    if not path.is_dir():
        return False
    shutil.rmtree(path)
    return True


def _clone(url: str, dest: Path, runner) -> None:
    argv = ["git", "clone", "--depth", "1", url, str(dest)]
    if runner is not None:
        runner(argv, dest)
        return
    completed = subprocess.run(argv, check=False, capture_output=True)
    if completed.returncode != 0:
        raise subprocess.CalledProcessError(
            completed.returncode,
            argv,
            decode_output(completed.stdout),
            decode_output(completed.stderr),
        )


def _read_record(path: Path) -> dict | None:
    state = path / "state.json"
    manifest_path = path / MANIFEST
    if not state.is_file() or not manifest_path.is_file():
        return None
    record = json.loads(state.read_text(encoding="utf-8"))
    record["installed"] = True
    return record


def _write_record(path: Path, record: dict) -> None:
    path.mkdir(parents=True, exist_ok=True)
    stored = {key: record[key] for key in ("name", "version", "author", "permissions", "entry", "sha256", "enabled", "source") if key in record}
    (path / "state.json").write_text(json.dumps(stored, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
