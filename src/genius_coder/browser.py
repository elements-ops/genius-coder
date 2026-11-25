"""Playwright browser actions. Risky submits stay behind the confirmation policy."""

from __future__ import annotations

import shutil
from pathlib import Path

RISKY_ACTIONS = {"submit", "login", "purchase", "pay"}
RISKY_WORDS = ("登录", "登陆", "购买", "支付", "下单", "提交", "login", "sign in", "pay", "purchase", "buy", "submit", "checkout")


def is_risky(action: str, text: str = "") -> bool:
    if action in RISKY_ACTIONS:
        return True
    blob = f"{action} {text}".lower()
    return any(word.lower() in blob for word in RISKY_WORDS)


def install_command(browser: str = "chromium", python: str = "python") -> list[str]:
    if browser not in {"chromium", "msedge"}:
        raise ValueError("浏览器只能是 chromium 或 msedge。")
    target = "chromium" if browser == "chromium" else "msedge"
    return [python, "-m", "playwright", "install", target]


class PlaywrightDriver:
    """Real browser. Tests inject a fake driver instead of constructing this."""

    def __init__(self, browser: str = "chromium", headless: bool = True):
        from playwright.sync_api import sync_playwright

        self.network: list[dict] = []
        self._playwright = sync_playwright().start()
        launcher = self._playwright.chromium
        channel = "msedge" if browser == "msedge" else None
        self._browser = launcher.launch(headless=headless, channel=channel)
        self._page = self._browser.new_page()
        self._page.on(
            "response",
            lambda response: self.network.append(
                {"method": response.request.method, "url": response.url, "status": response.status}
            ),
        )

    def open(self, url: str) -> dict:
        self._page.goto(url, wait_until="domcontentloaded", timeout=30000)
        return {"url": self._page.url, "title": self._page.title(), "text": self._page.inner_text("body")[:8000]}

    def fill(self, selector: str, value: str) -> None:
        self._page.fill(selector, value)

    def click(self, selector: str) -> None:
        self._page.click(selector)

    def screenshot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._page.screenshot(path=str(path))

    def close(self) -> None:
        self._browser.close()
        self._playwright.stop()


def playwright_installed() -> bool:
    return shutil.which("playwright") is not None or _module_exists()


def _module_exists() -> bool:
    try:
        import playwright  # noqa: F401
    except ImportError:
        return False
    return True
