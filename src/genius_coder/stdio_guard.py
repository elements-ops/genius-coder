"""Keep a windowed process able to log when the console handles are missing."""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path


def log_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "GeniusCoder" / "logs"
    return Path.home() / ".genius-coder" / "logs"


def ensure_stdio() -> None:
    """Windowed PyInstaller builds leave stdout and stderr as None."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        folder = log_dir()
        folder.mkdir(parents=True, exist_ok=True)
        handle = open(folder / "stdio.log", "a", encoding="utf-8", errors="replace")
    except OSError:
        handle = open(os.devnull, "w", encoding="utf-8", errors="replace")
    if sys.stdout is None:
        sys.stdout = handle
    if sys.stderr is None:
        sys.stderr = handle


def report_crash(exc: BaseException) -> None:
    text = "".join(traceback.format_exception(exc))
    log_path = None
    try:
        folder = log_dir()
        folder.mkdir(parents=True, exist_ok=True)
        log_path = folder / "crash.log"
        log_path.write_text(text, encoding="utf-8")
    except OSError:
        log_path = None
    message = "天才程序员启动失败。\n\n" + str(exc)
    if log_path is not None:
        message += f"\n\n日志已写入：\n{log_path}"
    if os.name == "nt" and "--self-test" not in sys.argv:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "天才程序员", 0x10)
        return
    if sys.stderr is not None:
        sys.stderr.write(message + "\n" + text)
