import time

from fastapi.testclient import TestClient

from genius_coder.providers.base import LLMResponse, ToolCall
from genius_coder.web.app import create_app


class Scripted:
    def __init__(self):
        self.n = 0

    def complete(self, messages, tools):
        self.n += 1
        if self.n == 1:
            return LLMResponse(
                text="",
                tool_calls=[ToolCall(id="c1", name="run_command", arguments={"command": "rm -rf /"})],
            )
        return LLMResponse(text="已经停住，没有执行。", tool_calls=[])


def test_web_identity_and_memory(tmp_path):
    app = create_app(provider_factory=lambda config: Scripted())
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200
    assert "天才程序员" in page.text
    assert "山泽野修" in page.text
    assert "GeniusCoder" in page.text
    assert 'id="splash"' in page.text
    icon = client.get("/assets/logo-icon.png")
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/")
    full = client.get("/assets/logo-full.png")
    assert full.status_code == 200
    meta = client.get("/api/meta").json()
    assert meta["author"] == "山泽野修"
    assert meta["name_zh"] == "天才程序员"
    assert meta["id"] == "genius-coder"
    health = client.get("/api/health").json()
    assert health["window_title"] == "天才程序员 · GeniusCoder"
    created = client.post("/api/memories", json={"title": "偏好", "body": "请用简体中文回复。", "tags": "语言"}).json()
    listed = client.get("/api/memories", params={"q": "简体"}).json()
    assert any(item["id"] == created["id"] for item in listed["memories"])
    deleted = client.delete(f"/api/memories/{created['id']}")
    assert deleted.status_code == 200
    providers = client.get("/api/providers").json()["providers"]
    ids = {item["id"] for item in providers}
    assert {"deepseek", "qwen", "moonshot", "zhipu", "grok", "anthropic", "gemini", "ollama", "lmstudio", "openrouter"} <= ids
    saved = client.put(
        "/api/config",
        json={"preset": "qwen", "model": "qwen-plus", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "safety_mode": "auto"},
    )
    assert saved.status_code == 200
    assert saved.json()["provider"]["preset"] == "qwen"
    assert saved.json()["safety"]["mode"] == "auto"
    key = client.post("/api/config/key", json={"api_key": "sk-" + "f" * 24, "preset": "qwen"})
    assert key.status_code == 200
    shown = client.get("/api/config").json()
    assert "sk-" not in str(shown)
    server = client.post("/api/servers", json={"name": "lab", "host": "10.0.0.8", "user": "ubuntu", "auth": "key"})
    assert server.status_code == 200
    assert client.get("/api/servers").json()["servers"][0]["name"] == "lab"
    assert client.get("/api/toolchain").status_code == 200
    assert client.get("/api/doctor").status_code == 200
    assert client.get("/api/audit").status_code == 200


def test_web_task_asks_before_hard_deny(tmp_path, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError(f"危险命令被执行了: {args}")

    monkeypatch.setattr("genius_coder.tools.files.subprocess.run", explode)
    app = create_app(provider_factory=lambda config: Scripted())
    client = TestClient(app)
    created = client.post("/api/tasks", json={"prompt": "不要动根目录", "workspace": str(tmp_path), "mode": "auto"})
    assert created.status_code == 200
    task_id = created.json()["id"]
    snap = {}
    for _ in range(50):
        snap = client.get(f"/api/tasks/{task_id}").json()
        if snap["status"] == "awaiting_approval":
            break
        time.sleep(0.05)
    assert snap["status"] == "awaiting_approval"
    decision = client.post(f"/api/tasks/{task_id}/decision", json={"approved": False})
    assert decision.status_code == 200
    for _ in range(50):
        snap = client.get(f"/api/tasks/{task_id}").json()
        if snap["status"] in {"done", "error"}:
            break
        time.sleep(0.05)
    assert snap["status"] == "done"
    assert "停住" in snap["result"]
