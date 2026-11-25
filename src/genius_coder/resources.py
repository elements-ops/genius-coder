"""Packaged logo files. The .ico is the icon without the wordmark."""

from __future__ import annotations

import sys
from pathlib import Path

ASSET_NAMES = frozenset({"logo-full.png", "logo-icon.png", "logo.ico"})


def asset_dir() -> Path:
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS"))
        for candidate in (root / "genius_coder" / "assets", root / "assets"):
            if candidate.is_dir():
                return candidate
        return root / "genius_coder" / "assets"
    return Path(__file__).resolve().parent / "assets"


def asset_path(name: str) -> Path:
    if name not in ASSET_NAMES:
        raise KeyError(name)
    return asset_dir() / name
