import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from genius_coder.config import AppConfig
from genius_coder.knowledge import refresh
from genius_coder.monitor import (
    assess_sample,
    collect,
    deliver,
    due,
    history,
    parse_sample,
    playbook_plan,
    remediation_needs_confirm,
)
from genius_coder.plugins import install_from_index, install_git, list_plugins, load_enabled, parse_manifest, set_enabled, uninstall
from genius_coder.runtime import make_context
from genius_coder.safety.policy import Risk
from genius_coder.tools.plugin_tool import PluginTool


SAMPLE = """cpu_percent=95
mem_percent=40
disk_percent=91
load1=9.5
uptime_sec=3600
failed_units=2
service:ssh=active
"""


def _plugin_tree(root: Path, text: str = "只读说明", permissions=None) -> str:
    entry = root / "SKILL.md"
    entry.write_text(text, encoding="utf-8")
    digest = hashlib.sha256(entry.read_bytes()).hexdigest()
    manifest = {
        "name": "hello-plugin",
        "version": "1.2.0",
        "author": "山泽野修",
        "permissions": permissions or ["read"],
        "entry": "SKILL.md",
        "sha256": digest,
    }
    (root / "genius-plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return digest


def test_plugin_install_verifies_sha_and_permissions(tmp_path: Path):
    source = tmp_path / "src"
    source.mkdir()
    digest = _plugin_tree(source)
    staged = install_git("https://example.test/hello.git", confirmed=False, runner=lambda argv, dest: __import__("shutil").copytree(source, dest))
    assert staged["needs_confirm"] is True
    assert staged["enabled"] is False
    assert staged["sha256"] == digest
    assert load_enabled() == []
    enabled = set_enabled("hello-plugin", True)
    assert enabled["enabled"] is True
    loaded = load_enabled()
    assert loaded[0]["text"] == "只读说明"
    ctx = make_context(AppConfig(), tmp_path)
    assert PluginTool().run({"name": "hello-plugin", "action": "read"}, ctx)["ok"] is True
    refused = PluginTool().run({"name": "hello-plugin", "action": "run", "command": "echo hi"}, ctx)
    assert refused["ok"] is False
    assert uninstall("hello-plugin") is True
    assert list_plugins() == []


def test_bad_sha_and_escape_are_refused(tmp_path: Path):
    try:
        parse_manifest({"name": "../x", "version": "1", "author": "a", "permissions": ["read"], "entry": "SKILL.md", "sha256": "abc"})
        raise AssertionError("应当拒绝越界的名字")
    except ValueError:
        pass
    try:
        parse_manifest({"name": "ok", "version": "1", "author": "a", "permissions": ["read"], "entry": "../secret", "sha256": "abc"})
        raise AssertionError("应当拒绝越界入口")
    except ValueError:
        pass
    source = tmp_path / "bad"
    source.mkdir()
    _plugin_tree(source)
    payload = json.loads((source / "genius-plugin.json").read_text())
    payload["sha256"] = "0" * 64
    (source / "genius-plugin.json").write_text(json.dumps(payload), encoding="utf-8")
    try:
        install_git("https://example.test/bad.git", confirmed=True, runner=lambda argv, dest: __import__("shutil").copytree(source, dest))
        raise AssertionError("摘要不符时不该安装")
    except ValueError as exc:
        assert "sha256" in str(exc)


def test_index_install_and_run_permission(tmp_path: Path):
    source = tmp_path / "idx"
    source.mkdir()
    digest = _plugin_tree(source, "可执行", ["read", "run_command"])
    calls = []

    def runner(argv, dest):
        calls.append(argv[0])
        __import__("shutil").copytree(source, dest)

    record = install_from_index(
        {"plugins": [{"name": "hello-plugin", "git": "https://example.test/hello.git", "sha256": digest}]},
        "hello-plugin",
        confirmed=True,
        runner=runner,
    )
    assert record["enabled"] is True
    ctx = make_context(AppConfig(), tmp_path)
    ctx.runners = {"process": lambda argv, workspace, timeout: {"ok": True, "argv": argv}}
    result = PluginTool().run({"name": "hello-plugin", "action": "run", "command": "echo hi"}, ctx)
    assert result["ok"] is True
    assert result["argv"][0] == "echo"


def test_monitor_history_alerts_and_playbooks():
    sample = parse_sample(SAMPLE)
    assert sample["services"]["ssh"] == "active"
    assert sample["uptime_sec"] == 3600
    alerts = assess_sample(sample, AppConfig().monitor)
    assert any("CPU" in item for item in alerts)
    assert any("磁盘" in item for item in alerts)
    row = collect("lab", SAMPLE, AppConfig().monitor)
    assert history("lab")[-1]["server"] == "lab"
    assert row["alerts"]
    seen = []
    config = AppConfig()
    config.channels.telegram_allow = ["1"]
    deliver(config, ["lab: 磁盘"], channel_poster=lambda name, body: seen.append((name, body)))
    assert seen == [("telegram", "lab: 磁盘")]
    plan = playbook_plan("restart_service", service="nginx", config=config)
    assert plan["needs_confirm"] is True
    assert "nginx" in plan["command"]
    config.monitor.auto_remediate = True
    config.safety.mode = "auto"
    assert playbook_plan("clean_logs", service="", config=config)["needs_confirm"] is False
    assert remediation_needs_confirm(config, Risk.HARD_DENY) is True
    now = datetime.now(timezone.utc)
    assert due(None, 5, now) is True
    assert due(now, 5, now) is False
    assert due(now - timedelta(minutes=6), 5, now) is True


def test_index_skips_pytest_cache(tmp_path: Path):
    (tmp_path / "app.py").write_text("def keep():\n    return 1\n", encoding="utf-8")
    cache = tmp_path / ".pytest_cache"
    cache.mkdir()
    (cache / "junk.py").write_text("def skip_me():\n    return 0\n", encoding="utf-8")
    refresh(tmp_path)
    from genius_coder.knowledge import search

    assert search(tmp_path, "keep")
    assert search(tmp_path, "skip_me") == []
