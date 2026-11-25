"""Desktop window. Windows uses the Edge WebView2 host inside a native frame."""

from __future__ import annotations

import inspect
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

from genius_coder.branding import AUTHOR
from genius_coder.i18n import subscribe, t
from genius_coder.resources import asset_path

_ui: dict = {"window": None, "tray": None}


def pick_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def window_kwargs(url: str) -> dict:
    kwargs = {
        "title": t("window.title"),
        "url": url,
        "width": 1120,
        "height": 780,
        "min_size": (900, 620),
        "background_color": "#070B24",
        "text_select": True,
    }
    try:
        import webview
    except ImportError:
        return kwargs
    if "icon" in inspect.signature(webview.create_window).parameters:
        icon = asset_path("logo.ico")
        if icon.is_file():
            kwargs["icon"] = str(icon)
    return kwargs


def launch() -> None:
    """Open the Chinese desktop window. Falls back to a browser if WebView2 is missing."""
    _set_windows_app_id()
    port = pick_port()
    server = _start_server(port)
    url = f"http://127.0.0.1:{port}/"
    try:
        import webview
    except ImportError:
        _fallback(url, server, missing="pywebview")
        return
    window = webview.create_window(**window_kwargs(url))
    _ui["window"] = window
    tray = _start_tray(window)
    if tray is not None:
        window.events.closing += _hide_instead_of_close(window)
    try:
        webview.start()
    finally:
        if tray is not None:
            tray.stop()
        server.should_exit = True


def _hide_instead_of_close(window):
    def on_closing():
        window.hide()
        return False

    return on_closing


def _tray_menu(pystray, window):
    def show(_icon, _item):
        window.show()

    def quit_app(icon, _item):
        icon.stop()
        window.destroy()

    return pystray.Menu(
        pystray.MenuItem(t("tray.show"), show, default=True),
        pystray.MenuItem(t("tray.quit"), quit_app),
    )


def _refresh_shell(language: str) -> None:
    title = t("window.title", language)
    window = _ui.get("window")
    if window is not None and hasattr(window, "set_title"):
        try:
            window.set_title(title)
        except Exception:
            pass
    tray = _ui.get("tray")
    if tray is None:
        return
    tray.title = t("tray.tooltip", language, author=AUTHOR)
    try:
        import pystray

        tray.menu = _tray_menu(pystray, window)
        tray.update_menu()
    except Exception:
        return


def _start_tray(window):
    try:
        import pystray
        from PIL import Image
    except ImportError:
        return None
    icon_file = asset_path("logo-icon.png")
    if not icon_file.is_file():
        return None
    image = Image.open(icon_file).resize((64, 64))

    menu = _tray_menu(pystray, window)
    tray = pystray.Icon("GeniusCoder", image, t("tray.tooltip", author=AUTHOR), menu)
    _ui["tray"] = tray

    def on_alert(title: str, body: str) -> None:
        try:
            tray.notify(body, title)
        except Exception:
            return

    from genius_coder.watch import add_listener

    add_listener(on_alert)
    threading.Thread(target=tray.run, name="genius-coder-tray", daemon=True).start()
    return tray


def configure_server_logging() -> None:
    """Write uvicorn logs to a file. The windowed exe has no console."""
    import logging

    from genius_coder.stdio_guard import log_dir

    folder = log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(folder / "server.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    if not any(getattr(item, "_genius_coder", False) for item in root.handlers):
        handler._genius_coder = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)


def build_server(app, host: str, port: int, log_level: str = "warning"):
    import uvicorn

    configure_server_logging()
    # log_config=None skips uvicorn's default formatter, which calls sys.stdout.isatty().
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level=log_level,
        log_config=None,
        use_colors=False,
    )
    return uvicorn.Server(config)


def self_test() -> None:
    """Boot the local server and return. Used by the Windows release smoke test."""
    port = pick_port()
    server = _start_server(port)
    server.should_exit = True


def _start_server(port: int):
    from genius_coder.web.app import create_app

    server = build_server(create_app(), "127.0.0.1", port, "warning")
    threading.Thread(target=server.run, name="genius-coder-http", daemon=True).start()
    deadline = time.time() + 20
    health = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(health, timeout=0.4) as response:
                if response.status == 200:
                    return server
        except Exception:
            time.sleep(0.05)
    raise RuntimeError(t("desktop.server"))


def _fallback(url: str, server, *, missing: str) -> None:
    text = t("desktop.missing", name=missing)
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, t("window.title"), 0)
    else:
        print(text)
    webbrowser.open(url)
    try:
        input(t("desktop.enter"))
    except EOFError:
        threading.Event().wait()
    server.should_exit = True


def _set_windows_app_id() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ShanZeYeXiu.GeniusCoder")
    except Exception:
        return


subscribe(_refresh_shell)


if __name__ == "__main__":
    sys.exit(launch())
