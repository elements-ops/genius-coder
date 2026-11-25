"""Locale lookup. Missing keys fall back to Simplified Chinese."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LOCALES = ("zh-CN", "en-US")
DEFAULT = "zh-CN"
_listeners: list = []
_loading = False


def locale_dir() -> Path:
    return Path(__file__).resolve().parent / "locales"


@lru_cache(maxsize=1)
def catalogs() -> dict[str, dict[str, str]]:
    loaded: dict[str, dict[str, str]] = {}
    for name in LOCALES:
        loaded[name] = json.loads((locale_dir() / f"{name}.json").read_text(encoding="utf-8"))
    return loaded


def normalize(language: str | None) -> str:
    raw = (language or "").strip().replace("_", "-").lower()
    if raw in {"en", "en-us", "english"}:
        return "en-US"
    if raw in {"zh", "zh-cn", "zh-hans", "cn", "chinese"}:
        return "zh-CN"
    return DEFAULT


def coerce_language(value: str) -> str:
    raw = (value or "").strip().replace("_", "-").lower()
    if raw in {"zh", "zh-cn", "zh-hans"}:
        return "zh-CN"
    if raw in {"en", "en-us"}:
        return "en-US"
    raise ValueError(t("err.language"))


def current_language() -> str:
    global _loading
    if _loading:
        return DEFAULT
    _loading = True
    try:
        from genius_coder.config import load_config

        return normalize(getattr(load_config(), "language", DEFAULT))
    except Exception:
        return DEFAULT
    finally:
        _loading = False


def t(key: str, language: str | None = None, **kwargs) -> str:
    lang = normalize(language) if language else current_language()
    tables = catalogs()
    text = tables.get(lang, {}).get(key)
    if text is None:
        text = tables.get(DEFAULT, {}).get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def subscribe(callback) -> None:
    _listeners.append(callback)


def notify(language: str) -> None:
    for callback in list(_listeners):
        try:
            callback(language)
        except Exception:
            continue
