"""Product identity. Keep every user-facing surface in sync with these constants."""

from __future__ import annotations

APP_NAME_ZH = "天才程序员"
APP_NAME_EN = "GeniusCoder"
APP_ID = "genius-coder"
AUTHOR = "山泽野修"
VERSION = "0.7.0"
TAGLINE = "运行在你自己电脑上的编程向 AI 代理"
WINDOW_TITLE = f"{APP_NAME_ZH} · {APP_NAME_EN}"
SECRET_SERVICE = "GeniusCoder"
COPYRIGHT = f"Copyright (c) 2026 {AUTHOR}"


def about_lines() -> list[str]:
    return [
        f"{APP_NAME_ZH}  {APP_NAME_EN}  v{VERSION}",
        f"命令  {APP_ID}",
        f"作者  {AUTHOR}",
        TAGLINE,
        COPYRIGHT,
    ]


def about_text() -> str:
    return "\n".join(about_lines())


def about_dict() -> dict[str, str]:
    return {
        "name_zh": APP_NAME_ZH,
        "name_en": APP_NAME_EN,
        "id": APP_ID,
        "author": AUTHOR,
        "version": VERSION,
        "tagline": TAGLINE,
        "window_title": WINDOW_TITLE,
        "copyright": COPYRIGHT,
    }
