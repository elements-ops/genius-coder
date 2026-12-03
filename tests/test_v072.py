"""0.7.2 streaming errors, Grok models, chat fallback, and the new conversation UI."""

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from genius_coder.agent.loop import run_agent
from genius_coder.catalogs import PRESETS
from genius_coder.config import AppConfig
from genius_coder.providers.anthropic import AnthropicProvider
from genius_coder.providers.base import LLMResponse, ProviderError
from genius_coder.providers.gemini import GeminiProvider
from genius_coder.providers.httphelp import read_response_body
from genius_coder.providers.openai_compat import OpenAICompatProvider
from genius_coder.runtime import make_context
from genius_coder.tools import default_registry
from genius_coder.web.app import create_app

ROOT = Path(__file__).resolve().parents[1]


def _sse(text: str) -> str:
    return "\n".join(
        [
            json.dumps({"choices": [{"delta": {"content": text}}]}, ensure_ascii=False).join(["data: ", ""]),
            "data: [DONE]",
            "",
        ]
    )


def test_grok_streams_chat_completions_with_bearer():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content.decode())
        return httpx.Response(200, text=_sse("你好"))

    provider = OpenAICompatProvider(
        base_url=PRESETS["grok"]["base_url"],
        api_key="xai-test-key-1234567890",
        model="grok-4",
        transport=httpx.MockTransport(handler),
    )
    events = list(provider.stream([{"role": "user", "content": "hi"}], []))
    assert seen["url"] == "https://api.x.ai/v1/chat/completions"
    assert seen["auth"] == "Bearer xai-test-key-1234567890"
    assert seen["body"]["stream"] is True
    assert seen["body"]["model"] == "grok-4"
    assert [item[1] for item in events if item[0] == "token"] == ["你好"]
    assert events[-1][1].text == "你好"


def test_stream_errors_are_read_before_the_body(monkeypatch):
    cases = [
        (401, "Incorrect API key", "密钥无效"),
        (404, "model grok-9 not found", "不存在"),
        (429, "rate limit reached", "限流"),
    ]
    for status, message, hint in cases:
        def handler(request: httpx.Request, status=status, message=message) -> httpx.Response:
            return httpx.Response(status, json={"error": {"message": message, "type": "error"}})

        provider = OpenAICompatProvider(
            base_url="https://api.x.ai/v1",
            api_key="xai-secret-key-abcdef123456",
            model="grok-missing",
            transport=httpx.MockTransport(handler),
        )
        try:
            list(provider.stream([{"role": "user", "content": "hi"}], []))
        except ProviderError as exc:
            text = str(exc)
            assert str(status) in text
            assert hint in text
            assert message in text
            assert exc.status_code == status
            assert "without having called" not in text
            assert "xai-secret" not in text
        else:
            raise AssertionError(f"HTTP {status} 应该失败")


def test_other_families_stream_errors():
    def anthropic(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/messages"
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(401, json={"error": {"message": "invalid x-api-key"}})

    claude = AnthropicProvider(
        base_url="https://api.anthropic.com",
        api_key="sk-ant-test",
        model="claude-sonnet-4-5",
        transport=httpx.MockTransport(anthropic),
    )
    try:
        list(claude.stream([{"role": "user", "content": "hi"}], []))
    except ProviderError as exc:
        assert exc.status_code == 401
        assert "invalid x-api-key" in str(exc)
        assert "Anthropic" in str(exc)
    else:
        raise AssertionError("Anthropic 401")

    def gemini(request: httpx.Request) -> httpx.Response:
        assert "streamGenerateContent" in request.url.path
        return httpx.Response(429, json={"error": {"message": "quota exceeded"}})

    google = GeminiProvider(
        base_url="https://generativelanguage.googleapis.com",
        api_key="AIza-test",
        model="gemini-2.5-flash",
        transport=httpx.MockTransport(gemini),
    )
    try:
        list(google.stream([{"role": "user", "content": "hi"}], []))
    except ProviderError as exc:
        assert exc.status_code == 429
        assert "quota exceeded" in str(exc)
    else:
        raise AssertionError("Gemini 429")


def test_async_error_body_uses_aread():
    class AsyncResponse:
        def __init__(self):
            self.status_code = 404
            self.is_stream_consumed = False

        def read(self):
            raise RuntimeError("Attempted to read an asynchronous response. Use `aread()`.")

        async def aread(self):
            self.is_stream_consumed = True
            self._content = b'{"error":{"message":"no such model"}}'
            return self._content

        @property
        def text(self):
            if not self.is_stream_consumed:
                raise httpx.ResponseNotRead("Attempted to access streaming response content, without having called `read()`.")
            return self._content.decode()

    assert "no such model" in read_response_body(AsyncResponse())


def test_grok_live_model_list():
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.x.ai/v1/models"
        assert request.headers["authorization"] == "Bearer live-key"
        return httpx.Response(200, json={"object": "list", "data": [{"id": "grok-4", "owned_by": "xai"}, {"id": "grok-3"}]})

    provider = OpenAICompatProvider(
        base_url="https://api.x.ai/v1",
        api_key="live-key",
        model="grok-4",
        transport=httpx.MockTransport(handler),
    )
    assert [item["id"] for item in provider.list_models()] == ["grok-4", "grok-3"]


def test_stream_failure_falls_back_to_complete(tmp_path):
    class Flaky:
        model = "grok-4"

        def stream(self, messages, tools):
            raise RuntimeError("Attempted to access streaming response content, without having called `read()`.")

        def complete(self, messages, tools):
            return LLMResponse(text="普通回复")

    config = AppConfig()
    events = []
    result = run_agent(
        "你好",
        config=config,
        ctx=make_context(config, tmp_path),
        provider=Flaky(),
        registry=default_registry(),
        emitter=events.append,
    )
    assert result.text == "普通回复"
    assert any(event.get("type") == "notice" for event in events)


def test_http_status_does_not_fall_back(tmp_path):
    class Denied:
        model = "grok-4"

        def stream(self, messages, tools):
            raise ProviderError("模型接口返回 HTTP 401（密钥无效或未授权）：bad", status_code=401)
            yield ("token", "不会到这里")

        def complete(self, messages, tools):
            raise AssertionError("401 不应改走普通请求")

    config = AppConfig()
    try:
        run_agent("你好", config=config, ctx=make_context(config, tmp_path), provider=Denied(), registry=default_registry())
    except ProviderError as exc:
        assert exc.status_code == 401
    else:
        raise AssertionError("应该抛出 401")


def test_chat_shell_and_conversations():
    class Streamer:
        def stream(self, messages, tools):
            yield ("token", "你")
            yield ("token", "好")
            yield ("done", LLMResponse(text="你好"))

        def complete(self, messages, tools):
            raise AssertionError("不该回退")

        def list_models(self):
            return [{"id": "grok-4", "owned_by": "xai"}, {"id": "grok-3", "owned_by": "xai"}]

    app = create_app(provider_factory=lambda config: Streamer())
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200
    assert 'id="conv-list"' in page.text
    assert 'id="theme-toggle"' in page.text
    assert 'id="new-chat"' in page.text
    assert 'data-view="knowledge"' in page.text
    assert 'data-view="plugins"' in page.text
    assert 'data-view="monitor"' in page.text
    css = (ROOT / "src" / "genius_coder" / "web" / "static" / "style.css").read_text(encoding="utf-8")
    script = (ROOT / "src" / "genius_coder" / "web" / "static" / "app.js").read_text(encoding="utf-8")
    assert "Microsoft YaHei UI" in css
    assert "Segoe UI" in css
    assert "model-select" in script
    assert "shiftKey" in script
    created = client.post("/api/conversations", json={"title": ""}).json()
    renamed = client.patch(f"/api/conversations/{created['id']}", json={"title": "修复流式"})
    assert renamed.json()["title"] == "修复流式"
    listed = client.get("/api/conversations", params={"q": "流式"}).json()["conversations"]
    assert listed[0]["id"] == created["id"]
    task = client.post("/api/tasks", json={"prompt": "打个招呼", "conversation_id": created["id"], "mode": "auto"})
    assert task.status_code == 200
    task_id = task.json()["id"]
    snap = {}
    for _ in range(40):
        snap = client.get(f"/api/tasks/{task_id}").json()
        if snap["status"] in {"done", "error"}:
            break
    assert snap["status"] == "done"
    assert "你好" in snap["result"]
    stored = client.get(f"/api/conversations/{created['id']}").json()
    assert stored["messages"][0]["role"] == "user"
    assert stored["messages"][1]["content"] == "你好"
    models = client.get("/api/models").json()
    assert models["models"][0]["id"] == "grok-4"
    theme = client.put("/api/config", json={"theme": "light"})
    assert theme.json()["theme"] == "light"
    rejected = client.put("/api/config", json={"theme": "blue"})
    assert rejected.status_code == 400
    assert client.delete(f"/api/conversations/{created['id']}").status_code == 200
