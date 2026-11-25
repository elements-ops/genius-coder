import json
from pathlib import Path

import pytest

from genius_coder.branding import APP_ID, APP_NAME_EN, APP_NAME_ZH, AUTHOR, WINDOW_TITLE, about_text
from genius_coder.config import AppConfig, ConfigError, apply_preset, load_config, save_config
from genius_coder.paths import config_path

ROOT = Path(__file__).resolve().parents[1]


def test_branding_constants():
    text = about_text()
    assert APP_NAME_ZH == "天才程序员"
    assert APP_NAME_EN == "GeniusCoder"
    assert APP_ID == "genius-coder"
    assert AUTHOR == "山泽野修"
    assert "天才程序员" in WINDOW_TITLE
    assert "GeniusCoder" in WINDOW_TITLE
    assert "山泽野修" in text
    assert "genius-coder" in text


def test_repo_identity_files():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    installer = (ROOT / "install.ps1").read_text(encoding="utf-8")
    assert readme.startswith("# 天才程序员")
    assert "山泽野修" in readme
    assert "GeniusCoder" in readme
    assert "Copyright (c) 2026 山泽野修" in license_text
    assert 'name = "genius-coder"' in project
    assert "山泽野修" in project
    assert "天才程序员" in installer
    assert "山泽野修" in installer


def test_config_roundtrip_and_preset():
    config = AppConfig()
    apply_preset(config, "ollama")
    path = save_config(config)
    loaded = load_config()
    assert loaded.provider.preset == "ollama"
    assert loaded.provider.api_key_optional is True
    assert path == config_path()
    raw = path.read_text(encoding="utf-8")
    assert '"api_key"' not in raw
    assert "sk-" not in raw


def test_config_rejects_embedded_secret():
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"provider": {"api_key": "sk-should-not-live-here"}}), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config()
