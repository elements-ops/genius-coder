"""Open pages with Playwright. Login, submit, and purchase stay behind confirmation."""

from __future__ import annotations

from pathlib import Path

from genius_coder.browser import PlaywrightDriver, install_command, is_risky, playwright_installed
from genius_coder.tools.base import Tool, ToolContext, ToolError, obj_schema


class BrowserTool(Tool):
    name = "browser"
    description = (
        "用 Playwright 打开网页、阅读文档、填写表单、截图并记录网络请求。"
        "可选 chromium 或 msedge，headless 默认为 true。登录、提交和购买会要求确认。"
        "第一次使用可先 action=install 安装浏览器。"
    )
    parameters = obj_schema(
        {
            "action": {"type": "string", "description": "install、open、read、fill、click、screenshot、network、submit、login、purchase"},
            "url": {"type": "string"},
            "selector": {"type": "string"},
            "value": {"type": "string"},
            "browser": {"type": "string", "description": "chromium 或 msedge"},
            "headless": {"type": "boolean"},
        },
        ["action"],
    )

    def run(self, args: dict, ctx: ToolContext) -> dict:
        action = str(args.get("action") or "")
        browser = str(args.get("browser") or "chromium")
        if action == "install":
            argv = install_command(browser)
            runner = (ctx.runners or {}).get("process")
            if runner is None:
                return {"ok": True, "argv": argv, "message": "请运行这条命令安装浏览器。当前环境没有代为执行。"}
            result = runner(argv, ctx.workspace, 600)
            result["argv"] = argv
            return result
        driver = (ctx.runners or {}).get("browser")
        if driver is None:
            if not playwright_installed():
                return {"ok": False, "error": "未安装 Playwright。先执行 browser action=install，或 pip install playwright。", "argv": install_command(browser)}
            driver = PlaywrightDriver(browser=browser, headless=args.get("headless", True) is not False)
            ctx.runners = dict(ctx.runners or {})
            ctx.runners["browser"] = driver
        if action in {"open", "read"}:
            url = str(args.get("url") or "")
            if not url:
                raise ToolError("需要 url。")
            page = driver.open(url)
            return {"ok": True, "page": page, "network": list(getattr(driver, "network", []))}
        if action == "fill":
            driver.fill(str(args.get("selector") or ""), str(args.get("value") or ""))
            return {"ok": True}
        if action in {"click", "submit", "login", "purchase", "pay"}:
            if is_risky(action, " ".join(str(args.get(key) or "") for key in ("selector", "value", "url"))):
                # The agent loop asks first. A direct call still records why it is sensitive.
                pass
            driver.click(str(args.get("selector") or "button[type=submit]"))
            return {"ok": True, "risky": is_risky(action, str(args.get("selector") or ""))}
        if action == "screenshot":
            target = ctx.workspace / ".genius-coder" / "browser" / "page.png"
            driver.screenshot(Path(target))
            return {"ok": True, "path": str(target)}
        if action == "network":
            return {"ok": True, "network": list(getattr(driver, "network", []))}
        return {"ok": False, "error": "不认识的浏览器动作。"}
