from pathlib import Path

from genius_coder.agent.loop import run_agent
from genius_coder.browser import install_command, is_risky
from genius_coder.config import AppConfig
from genius_coder.knowledge import refresh, search
from genius_coder.providers.base import LLMResponse, ToolCall
from genius_coder.routing import CostLedger, budget_decision, summarize_costs
from genius_coder.runtime import make_context
from genius_coder.safety.policy import Risk, classify_tool
from genius_coder.tools import default_registry
from genius_coder.tools.browser_tool import BrowserTool
from genius_coder.web.app import create_app
from fastapi.testclient import TestClient


SAMPLE = '''
from fastapi import FastAPI

app = FastAPI()

@app.get("/health")
def healthcheck():
    """服务是否还活着。"""
    return {"ok": True}
'''


class Scripted:
    def __init__(self, text="做完了。"):
        self.calls = 0
        self.seen = []
        self.text = text

    def complete(self, messages, tools):
        self.calls += 1
        self.seen.append(messages)
        return LLMResponse(text=self.text, tool_calls=[])


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "README.md").write_text("# 示例\n\n这是仓库说明的第一段。\n\n第二段不进摘要。\n", encoding="utf-8")
    (root / "app.py").write_text(SAMPLE, encoding="utf-8")
    (root / "web.js").write_text("import { health } from './app.py'\nexport function renderBoard() { return health }\n", encoding="utf-8")
    return root


def test_index_is_incremental_and_searchable(tmp_path: Path):
    root = _repo(tmp_path)
    first = refresh(root)
    assert first["indexed"] == 3
    second = refresh(root)
    assert second["indexed"] == 0
    assert second["skipped"] == 3
    symbols = search(root, "healthcheck")
    assert symbols[0]["path"] == "app.py"
    assert symbols[0]["kind"] == "def"
    routes = search(root, "/health")
    assert any(hit["kind"] == "api" and "GET /health" in hit["symbol"] for hit in routes)
    assert any("还活着" in hit["summary"] for hit in routes)
    readme = search(root, "第一段")
    assert readme[0]["path"] == "README.md"
    assert "第一段" in readme[0]["summary"]
    imports = search(root, "renderBoard")
    assert imports[0]["path"] == "web.js"
    (root / "app.py").write_text(SAMPLE + "\ndef added_later():\n    return 1\n", encoding="utf-8")
    third = refresh(root)
    assert third["indexed"] == 1
    assert search(root, "added_later")


def test_agent_retrieves_indexed_symbol(tmp_path: Path):
    root = _repo(tmp_path)
    refresh(root)
    provider = Scripted()
    config = AppConfig()
    run_agent("healthcheck 在哪", config=config, ctx=make_context(config, root), provider=provider, registry=default_registry())
    blob = "\n".join(message["content"] for message in provider.seen[0] if message["role"] == "system")
    assert "app.py" in blob
    assert "healthcheck" in blob


def test_browser_install_and_confirm(tmp_path: Path):
    assert install_command("msedge") == ["python", "-m", "playwright", "install", "msedge"]
    assert is_risky("login", "")
    assert is_risky("click", "去购买")
    assert not is_risky("open", "https://example.test/docs")
    risk, _reason = classify_tool("browser", {"action": "purchase", "selector": "#pay"}, workspace=tmp_path, file_scope="workspace")
    assert risk == Risk.DANGEROUS
    opened = []

    class Fake:
        network = [{"method": "GET", "url": "https://docs.example.test", "status": 200}]

        def open(self, url):
            opened.append(url)
            return {"url": url, "title": "文档", "text": "安装说明"}

        def click(self, selector):
            opened.append(selector)

    config = AppConfig()
    ctx = make_context(config, tmp_path)
    ctx.runners = {"browser": Fake()}
    page = BrowserTool().run({"action": "open", "url": "https://docs.example.test"}, ctx)
    assert page["page"]["title"] == "文档"
    assert page["network"][0]["status"] == 200
    asked = []
    run_agent(
        "帮我登录",
        config=config,
        ctx=ctx,
        provider=ScriptedSequence(
            [
                LLMResponse(text="", tool_calls=[ToolCall(id="b1", name="browser", arguments={"action": "login", "selector": "#login"})]),
                LLMResponse(text="已停下。", tool_calls=[]),
            ]
        ),
        approver=lambda name, args, risk, reason: asked.append(name) or False,
        registry=default_registry(),
        mode="auto",
    )
    assert asked == ["browser"]
    assert "#login" not in opened


class ScriptedSequence:
    def __init__(self, responses):
        self.responses = list(responses)

    def complete(self, messages, tools):
        return self.responses.pop(0)


def test_budget_warns_and_stops(tmp_path: Path):
    config = AppConfig()
    config.budget.monthly_limit = 1
    config.budget.warn_ratio = 0.8
    config.budget.hard_stop = True
    ledger = CostLedger(config.routing)
    ledger.add(role="cheap", model="small", input_tokens=1, output_tokens=1, estimated=True, provider="deepseek")
    summary = summarize_costs()
    assert summary["by_model"][0]["name"] == "small"
    assert summary["by_provider"][0]["name"] == "deepseek"
    assert summary["by_role"][0]["name"] == "cheap"
    assert summary["by_day"]
    decision = budget_decision(config, summary)
    assert decision["blocked"] is False
    ledger.add(role="strong", model="large", input_tokens=2_000_000, output_tokens=0, estimated=False, provider="openai")
    blocked = budget_decision(config)
    assert blocked["blocked"] is True
    assert blocked["warning"]
    provider = Scripted()
    events = []
    result = run_agent("继续写", config=config, ctx=make_context(config, tmp_path), provider=provider, registry=default_registry(), emitter=events.append)
    assert provider.calls == 0
    assert result.stop_reason == "budget"
    assert any(event["type"] == "budget" for event in events)
    unlimited = AppConfig()
    assert unlimited.budget.monthly_limit == 0
    assert budget_decision(unlimited)["blocked"] is False
    again = Scripted()
    done = run_agent("再写一句", config=unlimited, ctx=make_context(unlimited, tmp_path), provider=again, registry=default_registry())
    assert again.calls == 1
    assert done.stop_reason == "done"


def test_cost_page_api(tmp_path: Path):
    root = _repo(tmp_path)
    app = create_app(provider_factory=lambda config: Scripted())
    client = TestClient(app)
    page = client.get("/")
    assert "知识库" in page.text
    assert "费用" in page.text
    rebuilt = client.post(f"/api/knowledge/rebuild?workspace={root}&full=false")
    assert rebuilt.status_code == 200
    assert rebuilt.json()["indexed"] == 3
    found = client.get("/api/knowledge/search", params={"q": "healthcheck", "workspace": str(root)})
    assert found.json()["hits"][0]["symbol"] == "healthcheck"
    saved = client.put("/api/budget", json={"monthly_limit": 12.5, "warn_ratio": 0.5, "hard_stop": True})
    assert saved.status_code == 200
    summary = client.get("/api/costs/summary").json()
    assert summary["limit"] == 12.5
    assert summary["blocked"] is False
