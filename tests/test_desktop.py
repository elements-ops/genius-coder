from pathlib import Path

from PIL import Image

from genius_coder.desktop import window_kwargs
from genius_coder.resources import asset_path

ROOT = Path(__file__).resolve().parents[1]


def test_logo_files_and_icon_crop():
    full = asset_path("logo-full.png")
    icon = asset_path("logo-icon.png")
    ico = asset_path("logo.ico")
    assert full.is_file() and icon.is_file() and ico.is_file()
    full_image = Image.open(full)
    icon_image = Image.open(icon)
    assert full_image.size[0] == full_image.size[1]
    assert icon_image.size[0] == icon_image.size[1]
    assert icon_image.size[0] < full_image.size[0]
    # The wordmark is white and lives only on the full logo.
    assert _white_fraction(icon_image) < 0.02
    assert _white_fraction(full_image) > 0.02
    ico_image = Image.open(ico)
    assert ico_image.format == "ICO"
    assert {(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)} <= set(ico_image.info["sizes"])
    assert (ROOT / "assets" / "logo-full.jpg").is_file()


def test_window_uses_the_product_title_and_dark_background():
    kwargs = window_kwargs("http://127.0.0.1:9/")
    assert kwargs["title"] == "天才程序员 · GeniusCoder"
    assert kwargs["background_color"] == "#070B24"
    css = (ROOT / "src" / "genius_coder" / "web" / "static" / "style.css").read_text(encoding="utf-8")
    html = (ROOT / "src" / "genius_coder" / "web" / "static" / "index.html").read_text(encoding="utf-8")
    assert "color-scheme: dark" in css
    assert "#070b24" in css
    assert "logo-full.png" in html
    assert 'id="splash"' in html
    iss = (ROOT / "packaging" / "genius-coder.iss").read_text(encoding="utf-8")
    assert "山泽野修" in iss
    assert "天才程序员" in iss
    script = (ROOT / "scripts" / "build_windows.ps1").read_text(encoding="utf-8")
    assert "GeniusCoder.exe" in script
    assert "不附带" in script


def test_windowed_stdio_and_uvicorn_skip_default_formatter(monkeypatch, tmp_path):
    import sys

    from uvicorn.logging import DefaultFormatter

    from genius_coder.desktop import build_server
    from genius_coder.stdio_guard import ensure_stdio

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout = None
    try:
        DefaultFormatter()
        raise AssertionError("默认格式化器应在 stdout 为 None 时失败")
    except AttributeError:
        pass
    finally:
        sys.stdout = old_out
    sys.stdout = None
    sys.stderr = None
    try:
        ensure_stdio()
        assert sys.stdout is not None and sys.stdout.isatty() is False
        assert sys.stderr is not None and sys.stderr.isatty() is False
        server = build_server(lambda: None, "127.0.0.1", 9, "warning")
        assert server.config.log_config is None
        assert server.config.use_colors is False
    finally:
        sys.stdout, sys.stderr = old_out, old_err


def _white_fraction(image: Image.Image) -> float:
    rgb = image.convert("RGB")
    white = sum(1 for r, g, b in rgb.get_flattened_data() if r > 235 and g > 235 and b > 235)
    return white / (rgb.size[0] * rgb.size[1])
