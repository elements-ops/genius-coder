from datetime import datetime, timedelta, timezone
from pathlib import Path

from genius_coder.agent.loop import run_agent
from genius_coder.config import AppConfig, SandboxConfig, UpdateConfig, WatchConfig
from genius_coder.memory.maintain import merge, preview, undo
from genius_coder.memory.store import open_store
from genius_coder.paths import global_memory_dir
from genius_coder.providers.base import LLMResponse, ToolCall
from genius_coder.routing import compute_cost, pick_role
from genius_coder.runtime import make_context
from genius_coder.sandbox import build_wsb, prepare_execution
from genius_coder.tasks import load_task
from genius_coder.tools import default_registry
from genius_coder.updates import check_update, download_verified, is_newer, sha256_file, verify_sha256
from genius_coder.watch import assess, notify, parse_metrics, run_checks


def test_sandbox_refuses_reverse_without_a_backend(tmp_path: Path):
    config = SandboxConfig()
    refused = prepare_execution(config, ["r2", str(tmp_path / "a.bin")], tmp_path, system="Linux", has_docker=False, has_wsb=False, for_reverse=True)
    assert refused["mode"] == "refuse"
    docker = prepare_execution(config, ["r2", str(tmp_path / "a.bin")], tmp_path, system="Linux", has_docker=True, has_wsb=False, for_reverse=True)
    assert docker["argv"][:4] == ["docker", "run", "--rm", "--network"]
    assert "none" in docker["argv"]
    wsb = build_wsb(host_folder=tmp_path, command=r"C:\work\.genius-coder\genius-sandbox.cmd")
    assert "<Networking>Disable</Networking>" in wsb
    assert "<MappedFolder>" in wsb
    assert "LogonCommand" in wsb


def test_plan_can_pause_and_resume(tmp_path: Path):
    class Scripted:
        def __init__(self):
            self.n = 0
            self.model = "cheap"

        def complete(self, messages, tools):
            self.n += 1
            if self.n == 1:
                return LLMResponse(text='{"steps":[{"title":"看目录","detail":"列出文件","difficulty":"simple"}]}')
            if self.n == 2:
                return LLMResponse(text="", tool_calls=[ToolCall(id="c1", name="list_dir", arguments={"path": "."})])
            return LLMResponse(text="做完了", tool_calls=[])

    config = AppConfig()
    config.planning.enabled = True
    ctx = make_context(config, tmp_path)
    provider = Scripted()
    paused = run_agent("看看目录", config=config, ctx=ctx, provider=provider, registry=default_registry(), approver=lambda *args: False)
    assert paused.stop_reason == "plan_rejected"
    task_id = "task_" + paused.session_id.removeprefix("ses_")
    saved = load_task(task_id)
    assert saved["status"] == "paused"
    assert saved["plan"][0]["title"] == "看目录"
    continued = run_agent("", config=config, ctx=ctx, provider=provider, registry=default_registry(), resume_from=task_id)
    assert continued.text == "做完了"
    assert load_task(task_id)["status"] == "done"


def test_routing_cost_and_role():
    routing = AppConfig().routing
    assert pick_role("simple", False) == "cheap"
    assert pick_role("hard", False) == "strong"
    assert pick_role("simple", True) == "strong"
    assert compute_cost(routing, "cheap", 1_000_000, 0) == routing.cheap_price.input_per_mtok


def test_watch_alerts_and_webhook():
    metrics = parse_metrics("disk_percent=95\nmem_percent=10\nfailed_units=2\n")
    alerts = assess(metrics, 3, WatchConfig(disk_percent=90, memory_percent=90, cert_days=14))
    assert any("磁盘" in item for item in alerts)
    assert any("失败" in item for item in alerts)
    assert any("证书" in item for item in alerts)
    seen = {}

    def poster(url, payload):
        seen["url"] = url
        seen["text"] = payload["text"]

    notify("天才程序员", "磁盘告警", "https://example.test/hook", poster=poster)
    assert seen["url"].endswith("/hook")
    from genius_coder.config import ServerConfig

    report = run_checks(
        [ServerConfig(name="lab", host="10.0.0.8")],
        WatchConfig(),
        probe=lambda server: "disk_percent=10\nmem_percent=20\nfailed_units=0\n",
        cert_expiry=lambda host, port: datetime.now(timezone.utc) + timedelta(days=3),
        notify=lambda *args, **kwargs: None,
    )
    assert report["results"][0]["cert_days"] <= 3
    assert report["alerts"]


def test_update_checksum_blocks_a_bad_download(tmp_path: Path):
    assert AppConfig().update.github_repo == "elements-ops/genius-coder"
    assert is_newer("0.9.0", "0.3.0")
    assert not is_newer("0.3.0", "0.3.0")
    payload = b"genius-coder"
    target = tmp_path / "GeniusCoder.exe"
    target.write_bytes(payload)
    digest = sha256_file(target)
    assert verify_sha256(target, digest)
    bad = download_verified("http://example.test/a.exe", "0" * 64, tmp_path / "bad.exe", getter=lambda url: type("R", (), {"content": b"nope"})())
    assert bad["ok"] is False
    assert not (tmp_path / "bad.exe").exists()

    class Response:
        def json(self):
            return {"version": "9.0.0", "url": "http://example.test/a.exe", "sha256": "abc", "notes": "测试"}

    found = check_update(UpdateConfig(manifest_url="http://example.test/manifest.json"), getter=lambda url: Response(), local="0.3.0")
    assert found["newer"] is True
    assert found["can_download"] is False
    digest = "ab" * 32
    release = {
        "tag_name": "v0.9.0",
        "body": "",
        "assets": [
            {"name": "GeniusCoder-Setup.exe", "browser_download_url": "http://example.test/setup.exe"},
            {"name": "GeniusCoder.exe", "browser_download_url": "http://example.test/GeniusCoder.exe"},
            {"name": "GeniusCoder.exe.sha256", "browser_download_url": "http://example.test/GeniusCoder.exe.sha256"},
        ],
    }

    def getter(url: str):
        if url.endswith("/releases/latest"):
            return type("Release", (), {"json": lambda self: release})()
        return type("Checksum", (), {"text": f"{digest}  GeniusCoder.exe\n"})()

    published = check_update(UpdateConfig(github_repo="acme/genius-coder"), getter=getter, local="0.4.0")
    assert published["url"].endswith("/GeniusCoder.exe")
    assert published["sha256"] == digest
    assert published["can_download"] is True
    from genius_coder.updates import write_release_manifest

    exe = tmp_path / "dist"
    exe.mkdir()
    (exe / "GeniusCoder.exe").write_bytes(b"exe")
    (exe / "GeniusCoder-Setup.exe").write_bytes(b"setup")
    manifest = write_release_manifest(exe, version="0.4.0", url="http://example.test/GeniusCoder.exe", notes="测试")
    assert manifest["sha256"]
    assert (exe / "manifest.json").is_file()
    assert (exe / "GeniusCoder.exe.sha256").read_text(encoding="ascii").startswith(manifest["sha256"])
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "windows-release.yml").read_text(encoding="utf-8")
    assert "windows-latest" in text
    assert "GeniusCoder.exe" in text
    assert "manifest.json" in text
    assert "pytest" in text


def test_memory_merge_and_undo():
    store = open_store(global_memory_dir(), "global")
    left = store.add("构建约定", "这个仓库使用 pytest 做测试。", "测试")
    right = store.add("构建说明", "这个仓库使用 pytest 做测试。", "测试")
    report = preview(store, threshold=0.5, stale_days=1, now=datetime.now(timezone.utc) + timedelta(days=30))
    assert report["duplicates"]
    assert report["stale"]
    merged = merge(store, left.id, right.id)
    assert store.get(right.id) is None
    assert "合并自" in store.get(left.id).body
    undo(store, merged["backup"])
    assert store.get(right.id) is not None


def test_maintain_api_roundtrip():
    from fastapi.testclient import TestClient

    from genius_coder.web.app import create_app

    client = TestClient(create_app())
    saved = client.put("/api/config", json={"planning_enabled": True, "sandbox_backend": "docker", "routing_enabled": True})
    body = saved.json()
    assert body["planning"]["enabled"] is True
    assert body["sandbox"]["backend"] == "docker"
    assert body["routing"]["enabled"] is True
    assert client.get("/api/memory/maintain").status_code == 200
    assert client.get("/api/checkpoints").status_code == 200
    page = client.get("/").text
    assert "维护" in page
