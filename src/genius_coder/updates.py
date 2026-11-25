"""Update checks. A file is applied only after its checksum matches."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import httpx

from genius_coder.branding import VERSION
from genius_coder.config import UpdateConfig

_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def release_version(requested: str) -> str:
    """On a tag build, the manifest version is the tag, not a stale branding constant."""
    ref = os.environ.get("GITHUB_REF") or ""
    name = os.environ.get("GITHUB_REF_NAME") or ""
    if ref.startswith("refs/tags/") and name.startswith("v"):
        tag = name[1:]
        if re.fullmatch(r"\d+\.\d+\.\d+", tag):
            return tag
    return requested


def parse_version(value: str) -> tuple[int, int, int]:
    match = _VERSION.search(value or "")
    if not match:
        raise ValueError(f"无法识别版本号：{value}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def is_newer(remote: str, local: str = VERSION) -> bool:
    return parse_version(remote) > parse_version(local)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, expected: str) -> bool:
    wanted = expected.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", wanted):
        return False
    return sha256_file(path) == wanted


def _asset_name(item: dict) -> str:
    return str(item.get("name") or "")


def _pick_exe(assets: list[dict]) -> dict | None:
    exact = next((item for item in assets if _asset_name(item) == "GeniusCoder.exe"), None)
    if exact:
        return exact
    return next(
        (
            item
            for item in assets
            if _asset_name(item).lower().endswith(".exe") and "setup" not in _asset_name(item).lower()
        ),
        None,
    )


def _pick_checksum(assets: list[dict]) -> dict | None:
    exact = next((item for item in assets if _asset_name(item) == "GeniusCoder.exe.sha256"), None)
    if exact:
        return exact
    return next((item for item in assets if _asset_name(item).lower().endswith(".sha256")), None)


def manifest_from_release(data: dict) -> dict | None:
    """Read a GitHub-like release. Download stays blocked until a sha256 exists."""
    tag = str(data.get("tag_name") or data.get("version") or "")
    version = tag.lstrip("v")
    assets = data.get("assets") or []
    exe = _pick_exe(assets)
    checksum = _pick_checksum(assets)
    body = str(data.get("body") or "")
    digest = ""
    inline = re.search(r"\b([0-9a-fA-F]{64})\b", body)
    if inline:
        digest = inline.group(1).lower()
    return {
        "version": version,
        "url": (exe or {}).get("browser_download_url") or data.get("url") or "",
        "sha256": digest,
        "checksum_url": (checksum or {}).get("browser_download_url") or "",
        "notes": body[:500],
    }


def _response_text(response) -> str:
    if hasattr(response, "text"):
        return response.text
    if isinstance(response, str):
        return response
    if isinstance(response, (bytes, bytearray)):
        return response.decode("utf-8", errors="replace")
    return ""


def check_update(config: UpdateConfig, *, getter, local: str = VERSION) -> dict:
    if config.manifest_url:
        response = getter(config.manifest_url)
        data = response.json() if hasattr(response, "json") else response
    elif config.github_repo:
        url = f"https://api.github.com/repos/{config.github_repo}/releases/latest"
        response = getter(url)
        data = manifest_from_release(response.json() if hasattr(response, "json") else response)
    else:
        return {"ok": False, "error": "还没有配置更新地址。在设置里填写 manifest_url 或 github_repo。"}
    if not data or not data.get("version"):
        return {"ok": False, "error": "更新清单里没有版本号。"}
    if data.get("checksum_url") and not re.fullmatch(r"[0-9a-fA-F]{64}", str(data.get("sha256") or "")):
        extra = getter(data["checksum_url"])
        match = re.search(r"\b([0-9a-fA-F]{64})\b", _response_text(extra))
        if match:
            data["sha256"] = match.group(1).lower()
    newer = is_newer(str(data["version"]), local)
    return {
        "ok": True,
        "current": local,
        "version": data.get("version"),
        "newer": newer,
        "url": data.get("url") or "",
        "sha256": data.get("sha256") or "",
        "notes": data.get("notes") or "",
        "can_download": bool(newer and data.get("url") and re.fullmatch(r"[0-9a-fA-F]{64}", str(data.get("sha256") or ""))),
    }


def download_verified(url: str, expected: str, destination: Path, *, getter) -> dict:
    response = getter(url)
    content = response.content if hasattr(response, "content") else response
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    if not verify_sha256(destination, expected):
        destination.unlink(missing_ok=True)
        return {"ok": False, "error": "校验和不匹配，已删除下载文件。"}
    return {"ok": True, "path": str(destination), "sha256": expected}


def http_get(url: str):
    return httpx.get(url, timeout=30, follow_redirects=True)


def write_checksum(path: Path) -> str:
    digest = sha256_file(path)
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return digest


def write_release_manifest(
    dist: Path,
    *,
    version: str,
    url: str = "",
    installer_url: str = "",
    notes: str = "",
) -> dict:
    exe = dist / "GeniusCoder.exe"
    if not exe.is_file():
        raise FileNotFoundError(exe)
    payload = {
        "version": version,
        "url": url,
        "sha256": write_checksum(exe),
        "notes": notes or f"天才程序员 {version}",
    }
    installer = dist / "GeniusCoder-Setup.exe"
    if installer.is_file():
        payload["installer_url"] = installer_url
        payload["installer_sha256"] = write_checksum(installer)
    (dist / "manifest.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
