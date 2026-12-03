"""Detect this machine and prepare a local Ollama model set.

Hardware probes and downloads are injectable so tests never touch a GPU or the network.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from genius_coder.config import AppConfig, apply_preset
from genius_coder.encodingutil import decode_output
from genius_coder.i18n import t
from genius_coder.paths import ensure_home, home

OLLAMA_TAGS = "http://127.0.0.1:11434/api/tags"
OLLAMA_BASE = "http://127.0.0.1:11434/v1"
INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"
WINGET_ID = "Ollama.Ollama"
SECURITY_REPO = "bartowski/WhiteRabbitNeo_WhiteRabbitNeo-V3-7B-GGUF"
SECURITY_FILE = "WhiteRabbitNeo-V3-7B-Q4_K_M.gguf"
SECURITY_URL = f"https://huggingface.co/{SECURITY_REPO}/resolve/main/{SECURITY_FILE}"
SECURITY_NAME = "whiterabbitneo"

SIZES_GB = {
    "qwen2.5-coder:7b": 4.7,
    "qwen2.5-coder:14b": 9.0,
    "qwen2.5-coder:32b": 20.0,
    "deepseek-coder-v2:16b": 8.9,
    "deepseek-r1:14b": 9.0,
    "deepseek-r1:32b": 20.0,
    SECURITY_NAME: 4.7,
}

_REVERSE = ("逆向", "反编译", "反汇编", "脱壳", "ghidra", "radare", "ida pro", "idat", "reverse")
_PENTEST = ("渗透", "漏洞利用", "提权", "pentest", "exploit", "payload", "whiterabbit", "安全测试")


def task_kind(prompt: str) -> str:
    """Map a task to coding, reverse, or pentest. This does not grant tool permission."""
    text = (prompt or "").lower()
    if any(word in text for word in _PENTEST):
        return "pentest"
    if any(word in text for word in _REVERSE):
        return "reverse"
    return "coding"


def coding_model(vram_gb: float) -> str:
    if vram_gb >= 24:
        return "qwen2.5-coder:32b"
    if vram_gb >= 12:
        return "qwen2.5-coder:14b"
    return "qwen2.5-coder:7b"


def reasoning_model(vram_gb: float) -> str | None:
    if vram_gb >= 24:
        return "deepseek-r1:32b"
    if vram_gb >= 12:
        return "deepseek-r1:14b"
    return None


def recommend(hardware: dict) -> dict:
    vram = float(hardware.get("vram_gb") or 0)
    coding = coding_model(vram)
    reverse = "deepseek-coder-v2:16b"
    reasoning = reasoning_model(vram)
    items = [
        _item("coding", coding, optional=False, fits=vram == 0 or _fits(vram, coding)),
        _item("reverse", reverse, optional=False, fits=vram == 0 or vram >= 12),
    ]
    if reasoning:
        items.append(_item("reasoning", reasoning, optional=True, fits=True))
    items.append(_item("pentest", SECURITY_NAME, optional=True, fits=vram == 0 or vram >= 6 or float(hardware.get("ram_gb") or 0) >= 16))
    return {"vram_gb": round(vram, 2), "items": items}


def _fits(vram_gb: float, model: str) -> bool:
    need = {"qwen2.5-coder:7b": 6, "qwen2.5-coder:14b": 12, "qwen2.5-coder:32b": 24}[model]
    return vram_gb >= need


def _item(role: str, model: str, *, optional: bool, fits: bool) -> dict:
    return {
        "role": role,
        "model": model,
        "size_gb": SIZES_GB[model],
        "optional": optional,
        "fits": fits,
    }


def install_argv(platform: str | None = None) -> list[str] | None:
    system = platform or os.name
    if system == "nt":
        return [
            "winget",
            "install",
            "--id",
            WINGET_ID,
            "-e",
            "--accept-package-agreements",
            "--accept-source-agreements",
        ]
    return None


def parse_nvidia(text: str) -> list[dict]:
    gpus = []
    for line in (text or "").splitlines():
        if not line.strip() or "memory.total" in line.lower():
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 2:
            continue
        try:
            vram_mb = float(parts[-1])
        except ValueError:
            continue
        gpus.append({"name": ", ".join(parts[:-1]), "vram_mb": vram_mb, "source": "nvidia-smi"})
    return gpus


def parse_wmi(text: str) -> list[dict]:
    gpus = []
    name = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("node,"):
            continue
        if "," in line and "adapterram" not in line.lower():
            cells = [cell.strip() for cell in line.split(",")]
            numbers = [cell for cell in cells if cell.isdigit()]
            labels = [cell for cell in cells if cell and not cell.isdigit()]
            if numbers:
                gpus.append({"name": labels[-1] if labels else "GPU", "vram_mb": int(numbers[-1]) / (1024 * 1024), "source": "wmi"})
            continue
        if line.lower().startswith("name="):
            name = line.split("=", 1)[1].strip()
        elif line.lower().startswith("adapterram="):
            try:
                gpus.append({"name": name or "GPU", "vram_mb": int(line.split("=", 1)[1]) / (1024 * 1024), "source": "wmi"})
            except ValueError:
                continue
    return gpus


def parse_dxdiag(text: str) -> list[dict]:
    gpus = []
    name = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        card = re.search(r"Card name:\s*(.+)", line, re.I)
        if card:
            name = card.group(1).strip()
        memory = re.search(r"Dedicated Memory:\s*(\d+)\s*MB", line, re.I)
        if memory:
            gpus.append({"name": name or "GPU", "vram_mb": float(memory.group(1)), "source": "dxdiag"})
    return gpus


def detect_hardware(sources: dict | None = None) -> dict:
    """sources may supply probe text or byte counts. Missing keys use the live machine."""
    sources = sources or {}
    gpus: list[dict] = []
    source = "none"
    if "nvidia" in sources:
        gpus = parse_nvidia(sources.get("nvidia") or "")
    else:
        gpus = parse_nvidia(_nvidia_text())
    if gpus:
        source = "nvidia-smi"
    if not gpus:
        wmi = sources["wmi"] if "wmi" in sources else _wmi_text()
        gpus = parse_wmi(wmi or "")
        if gpus:
            source = "wmi"
    if not gpus:
        dx = sources["dxdiag"] if "dxdiag" in sources else _dxdiag_text()
        gpus = parse_dxdiag(dx or "")
        if gpus:
            source = "dxdiag"
    vram_mb = max((item["vram_mb"] for item in gpus), default=0)
    ram_bytes = sources["ram_bytes"] if "ram_bytes" in sources else _ram_bytes()
    disk_free = sources["disk_free_bytes"] if "disk_free_bytes" in sources else _disk_free_bytes()
    return {
        "gpus": gpus,
        "source": source,
        "vram_mb": round(vram_mb),
        "vram_gb": round(vram_mb / 1024, 2),
        "ram_gb": round((ram_bytes or 0) / (1024 ** 3), 2),
        "disk_free_gb": round((disk_free or 0) / (1024 ** 3), 2),
    }


def ollama_installed(which=None) -> bool:
    finder = which or shutil.which
    return bool(finder("ollama"))


def parse_progress(line: str) -> dict | None:
    try:
        payload = json.loads(line)
    except json.JSONDecodeError:
        return None
    total = int(payload.get("total") or 0)
    completed = int(payload.get("completed") or 0)
    percent = int(completed * 100 / total) if total else (100 if payload.get("status") == "success" else 0)
    return {"status": str(payload.get("status") or ""), "completed": completed, "total": total, "percent": percent}


def security_modelfile(gguf_name: str = SECURITY_FILE) -> str:
    return f"FROM ./{gguf_name}\nPARAMETER temperature 0.2\n"


def selected_models(plan: dict, *, include_reasoning: bool, include_security: bool) -> list[dict]:
    chosen = []
    for item in plan["items"]:
        if item["role"] == "reasoning" and not include_reasoning:
            continue
        if item["role"] == "pentest" and not include_security:
            continue
        chosen.append(item)
    return chosen


def configure_provider(config: AppConfig, chosen: list[dict]) -> None:
    apply_preset(config, "ollama")
    config.provider.base_url = config.local.base_url or OLLAMA_BASE
    config.local.enabled = True
    config.local.base_url = config.provider.base_url
    by_role = {item["role"]: item["model"] for item in chosen}
    config.local.coding_model = by_role.get("coding", config.local.coding_model)
    config.local.reverse_model = by_role.get("reverse", config.local.reverse_model)
    if "pentest" in by_role:
        config.local.pentest_model = by_role["pentest"]
    if config.local.coding_model:
        config.provider.model = config.local.coding_model


def run_setup(
    config: AppConfig,
    *,
    confirmed: bool,
    include_reasoning: bool = False,
    include_security: bool = False,
    sources: dict | None = None,
    runners: dict | None = None,
    progress=None,
    save=True,
) -> dict:
    if not confirmed:
        return {"ok": False, "error": t("local.need_confirm")}
    runners = runners or {}
    hardware = detect_hardware(sources)
    plan = recommend(hardware)
    chosen = selected_models(plan, include_reasoning=include_reasoning, include_security=include_security)
    needed = sum(item["size_gb"] for item in chosen)
    if hardware["disk_free_gb"] and needed > hardware["disk_free_gb"]:
        return {"ok": False, "error": t("local.disk", need=needed, free=hardware["disk_free_gb"])}
    which = runners.get("which", shutil.which)
    platform = runners.get("platform", os.name)
    if not ollama_installed(which):
        argv = install_argv(platform)
        if not argv:
            return {"ok": False, "error": t("local.install_other", url=INSTALLER_URL), "installer_url": INSTALLER_URL}
        code = _run(argv, runners, progress, model="ollama")
        if code != 0:
            return {"ok": False, "error": t("local.install_failed", url=INSTALLER_URL), "installer_url": INSTALLER_URL}
    for item in chosen:
        try:
            if item["role"] == "pentest":
                _import_security(runners, progress)
                continue
            code = _run(["ollama", "pull", item["model"]], runners, progress, model=item["model"])
        except RuntimeError as exc:
            return {"ok": False, "error": str(exc)}
        if code != 0:
            return {"ok": False, "error": t("local.pull_failed", model=item["model"])}
    configure_provider(config, chosen)
    if save:
        from genius_coder.config import save_config

        save_config(config)
    return {"ok": True, "hardware": hardware, "chosen": chosen, "base_url": config.provider.base_url}


def _import_security(runners: dict, progress) -> None:
    folder = home() / "models" / "whiterabbit"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / SECURITY_FILE
    download = runners.get("download")
    if download is None:
        _download(SECURITY_URL, target, progress)
    else:
        download(SECURITY_URL, target, lambda completed, total: _emit(progress, {"model": SECURITY_NAME, "completed": completed, "total": total, "percent": int(completed * 100 / total) if total else 0, "status": "downloading"}))
    (folder / "Modelfile").write_text(security_modelfile(), encoding="utf-8")
    code = _run(["ollama", "create", SECURITY_NAME, "-f", "Modelfile"], runners, progress, model=SECURITY_NAME, cwd=folder)
    if code != 0:
        raise RuntimeError(t("local.pull_failed", model=SECURITY_NAME))


def _run(argv: list[str], runners: dict, progress, *, model: str, cwd: Path | None = None) -> int:
    if runners.get("run"):
        return int(runners["run"](argv, lambda line: _note(progress, model, line), cwd))
    process = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert process.stdout is not None
    for line in process.stdout:
        _note(progress, model, decode_output(line))
    return int(process.wait())


def _note(progress, model: str, line: str) -> None:
    parsed = parse_progress(line) or {"status": line.strip(), "completed": 0, "total": 0, "percent": 0}
    parsed["model"] = model
    _emit(progress, parsed)


def _emit(progress, event: dict) -> None:
    if progress:
        progress(event)


def _download(url: str, target: Path, progress) -> None:
    import urllib.request

    with urllib.request.urlopen(url, timeout=60) as response:
        total = int(response.headers.get("Content-Length") or 0)
        completed = 0
        with target.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)
                completed += len(chunk)
                _emit(progress, {"model": SECURITY_NAME, "status": "downloading", "completed": completed, "total": total, "percent": int(completed * 100 / total) if total else 0})


def _nvidia_text() -> str:
    try:
        raw = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            timeout=8,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return ""
    return decode_output(raw)


def _on_windows() -> bool:
    return os.name == "nt"


def _wmi_text() -> str:
    if not _on_windows():
        return ""
    try:
        raw = subprocess.check_output(
            ["wmic", "path", "win32_VideoController", "get", "Name,AdapterRAM", "/format:list"],
            timeout=15,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return ""
    return decode_output(raw)


def _dxdiag_text() -> str:
    if not _on_windows():
        return ""
    report = Path(os.environ.get("TEMP", ".")) / "genius-coder-dxdiag.txt"
    try:
        subprocess.check_call(["dxdiag", "/t", str(report)], timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return decode_output(report.read_bytes())
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return ""


def _ram_bytes() -> int:
    try:
        import psutil

        return int(psutil.virtual_memory().total)
    except Exception:
        return 0


def _disk_free_bytes() -> int:
    try:
        return int(shutil.disk_usage(ensure_home()).free)
    except OSError:
        return 0
