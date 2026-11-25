import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from genius_coder.agent.loop import run_agent
from genius_coder.config import AppConfig, load_config
from genius_coder.i18n import catalogs, t
from genius_coder.localmodels import (
    SECURITY_FILE,
    coding_model,
    detect_hardware,
    install_argv,
    parse_progress,
    recommend,
    run_setup,
    security_modelfile,
    task_kind,
)
from genius_coder.providers.base import LLMResponse, ToolCall
from genius_coder.routing import build_router
from genius_coder.runtime import make_context
from genius_coder.tools import default_registry
from genius_coder.web.app import create_app


GB = 1024 ** 3


def _sources(nvidia: str, ram_gb=32, disk_gb=200):
    return {
        "nvidia": nvidia,
        "wmi": "",
        "dxdiag": "",
        "ram_bytes": int(ram_gb * GB),
        "disk_free_bytes": int(disk_gb * GB),
    }


def test_vram_picks_coding_model():
    assert coding_model(8) == "qwen2.5-coder:7b"
    assert coding_model(10) == "qwen2.5-coder:7b"
    assert coding_model(12) == "qwen2.5-coder:14b"
    assert coding_model(16) == "qwen2.5-coder:14b"
    assert coding_model(20) == "qwen2.5-coder:14b"
    assert coding_model(24) == "qwen2.5-coder:32b"
    small = recommend(detect_hardware(_sources("RTX 4060, 8192")))
    assert small["items"][0]["model"] == "qwen2.5-coder:7b"
    mid = recommend(detect_hardware(_sources("RTX 3060, 12288")))
    assert mid["items"][0]["model"] == "qwen2.5-coder:14b"
    assert any(item["model"] == "deepseek-coder-v2:16b" for item in mid["items"])
    assert any(item["model"] == "deepseek-r1:14b" and item["optional"] for item in mid["items"])
    big = recommend(detect_hardware(_sources("RTX 4090, 24576")))
    assert big["items"][0]["model"] == "qwen2.5-coder:32b"
    assert any(item["model"] == "deepseek-r1:32b" for item in big["items"])


def test_gpu_fallback_and_progress():
    wmi = detect_hardware({"nvidia": "", "wmi": "Name=NVIDIA\nAdapterRAM=8589934592\n", "dxdiag": "", "ram_bytes": 16 * GB, "disk_free_bytes": 80 * GB})
    assert wmi["source"] == "wmi"
    assert wmi["vram_gb"] == 8
    dx = detect_hardware({"nvidia": "", "wmi": "", "dxdiag": "Card name: Arc\nDedicated Memory: 16384 MB\n", "ram_bytes": 16 * GB, "disk_free_bytes": 80 * GB})
    assert dx["source"] == "dxdiag"
    assert dx["vram_gb"] == 16
    assert dx["ram_gb"] == 16
    progress = parse_progress('{"status":"downloading","total":200,"completed":50}')
    assert progress["percent"] == 25
    assert "Ollama.Ollama" in install_argv("nt")
    assert install_argv("posix") is None
    assert f"FROM ./{SECURITY_FILE}" in security_modelfile()


def test_setup_requires_confirmation_and_uses_mocks(tmp_path):
    calls = []

    def run(argv, on_line, cwd=None):
        calls.append(argv)
        if argv[:2] == ["ollama", "pull"]:
            on_line('{"status":"pulling","total":10,"completed":10}')
        return 0

    config = AppConfig()
    refused = run_setup(config, confirmed=False, sources=_sources("RTX, 8192"), runners={"run": run, "which": lambda name: None, "platform": "nt"}, save=False)
    assert refused["ok"] is False
    assert calls == []
    done = run_setup(
        config,
        confirmed=True,
        sources=_sources("RTX, 8192"),
        runners={"run": run, "which": lambda name: None, "platform": "nt"},
        save=True,
    )
    assert done["ok"] is True
    assert calls[0][3] == "Ollama.Ollama"
    assert ["ollama", "pull", "qwen2.5-coder:7b"] in calls
    assert ["ollama", "pull", "deepseek-coder-v2:16b"] in calls
    saved = load_config()
    assert saved.provider.base_url.startswith("http://127.0.0.1:11434")
    assert saved.local.coding_model == "qwen2.5-coder:7b"
    assert saved.local.enabled is True
    assert saved.local.pentest_model == ""


def test_security_import_is_optional(tmp_path):
    calls = []

    def run(argv, on_line, cwd=None):
        calls.append((argv, None if cwd is None else Path(cwd).name))
        return 0

    def download(url, dest, on_progress):
        dest.write_bytes(b"gguf")
        on_progress(4, 4)

    config = AppConfig()
    result = run_setup(
        config,
        confirmed=True,
        include_security=True,
        sources=_sources("RTX, 24576"),
        runners={"run": run, "which": lambda name: "ollama", "platform": "nt", "download": download},
        save=False,
    )
    assert result["ok"] is True
    assert any(argv[0:3] == ["ollama", "create", "whiterabbitneo"] for argv, _cwd in calls)
    assert config.local.pentest_model == "whiterabbitneo"
    from genius_coder.paths import home

    assert SECURITY_FILE in (home() / "models" / "whiterabbit" / "Modelfile").read_text(encoding="utf-8")


def test_task_routing_does_not_authorize(tmp_path):
    assert task_kind("给这个仓库补测试") == "coding"
    assert task_kind("用 ghidra 做逆向") == "reverse"
    assert task_kind("做一次渗透测试") == "pentest"
    config = AppConfig()
    config.local.enabled = True
    config.local.coding_model = "qwen2.5-coder:7b"
    config.local.reverse_model = "deepseek-coder-v2:16b"
    config.local.pentest_model = "whiterabbitneo"

    class Factory:
        def __init__(self, cfg):
            self.model = cfg.provider.model
            self.pending = [
                LLMResponse(text="", tool_calls=[ToolCall(id="r1", name="re_tool", arguments={"action": "imports", "target": "a.exe"})]),
                LLMResponse(text="已停"),
            ]

        def complete(self, messages, tools):
            return self.pending.pop(0)

    seen = []
    original = Factory

    def spy(cfg):
        provider = original(cfg)
        seen.append(provider.model)
        return provider

    result = run_agent(
        "做一次渗透测试",
        config=config,
        ctx=make_context(config, tmp_path),
        provider=Factory(config),
        registry=default_registry(),
        router=build_router(config, spy),
        approver=lambda *args: True,
    )
    assert seen[0] == "whiterabbitneo"
    assert "已拒绝" in json.dumps(result.messages, ensure_ascii=False)
    assert result.stop_reason == "done"


def test_local_page_and_languages(tmp_path):
    zh = catalogs()["zh-CN"]
    en = catalogs()["en-US"]
    assert set(zh) == set(en)
    assert all(value.strip() for value in zh.values())
    assert all(value.strip() for value in en.values())
    assert t("nav.local") == "本地模型"
    assert t("nav.local", "en-US") == "Local models"
    assert t("missing.key", "en-US") == "missing.key"
    app = create_app(provider_factory=lambda config: None)
    app.state.local_sources = _sources("RTX 3060, 12288")
    app.state.local_runners = {"which": lambda name: None}
    client = TestClient(app)
    page = client.get("/").text
    assert 'data-i18n="nav.local"' in page
    assert 'id="lang-toggle"' in page
    status = client.get("/api/local/status").json()
    assert status["plan"]["items"][0]["model"] == "qwen2.5-coder:14b"
    saved = client.put("/api/language", json={"language": "en-US"}).json()
    assert saved["language"] == "en-US"
    assert load_config().language == "en-US"
    assert t("local.title") == "Local models"
    root = Path(__file__).resolve().parents[1] / "src" / "genius_coder"
    used = set()
    for path in list(root.rglob("*.py")) + list((root / "web/static").glob("*.js")) + list((root / "web/static").glob("*.html")):
        text = path.read_text(encoding="utf-8")
        used.update(re.findall(r"""\bt\(\s*["']([A-Za-z0-9_.]+)["']""", text))
        used.update(re.findall(r'data-i18n="([A-Za-z0-9_.]+)"', text))
    missing = sorted(key for key in used if key not in zh)
    assert missing == []
