import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from genius_coder.config import AppConfig, ServerConfig
from genius_coder.deploy import apply_plan, apply_rollback, build_plan, detect_stack, guard_commands
from genius_coder.review import (
    blocking,
    install_hook,
    parse_eslint,
    parse_model_review,
    parse_ruff,
    parse_semgrep,
    rank_findings,
    review,
)
from genius_coder.safety.policy import Risk, classify_command
from genius_coder.schedule import add_job, history, is_due, load_jobs, register_windows_task, run_job, tick
from genius_coder.updates import release_version
from genius_coder.web.app import create_app


WHEN = datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)


def _project(root: Path, kind: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    if kind == "node":
        (root / "package.json").write_text('{"name":"web","scripts":{"start":"node server.js"}}\n', encoding="utf-8")
    elif kind == "python":
        (root / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
        (root / "app.py").write_text("app = None\n", encoding="utf-8")
    elif kind == "docker":
        (root / "docker-compose.yml").write_text("services:\n  web:\n    image: nginx\n    ports:\n      - \"8080:80\"\n", encoding="utf-8")
    else:
        (root / "index.html").write_text("<h1>你好</h1>\n", encoding="utf-8")
    return root


def test_detect_stacks(tmp_path: Path):
    assert detect_stack(_project(tmp_path / "node", "node")) == "node"
    assert detect_stack(_project(tmp_path / "py", "python")) == "python"
    assert detect_stack(_project(tmp_path / "docker", "docker")) == "docker"
    assert detect_stack(_project(tmp_path / "static", "static")) == "static"
    assert detect_stack(tmp_path) is None


def test_deploy_preview_is_dry_run_and_confirms_before_ssh(tmp_path: Path):
    project = _project(tmp_path / "app", "node")
    plan = build_plan(project, app_name="web", server="lab", domain="app.example.com", email="ops@example.com", release_id="20261125030000")
    assert plan["ok"] is True
    assert plan["needs_confirm"] is True
    assert plan["applied"] is False
    assert plan["stack"] == "node"
    assert "certbot --nginx -d app.example.com" in plan["steps"][-1]["command"]
    assert "ExecStart=/usr/bin/npm start" in plan["unit"]
    assert any(step["id"] == "systemd" for step in plan["steps"])
    assert "proxy_pass http://127.0.0.1:3000" in plan["nginx"]
    blocked = guard_commands(["rm -rf /"])
    assert blocked["ok"] is False
    assert blocked["risk"] == Risk.HARD_DENY.value
    calls = []
    preview = apply_plan(project, app_name="web", server="lab", confirmed=False, release_id="20261125030000", remote=lambda command: calls.append(command), uploader=lambda *args: calls.append(args))
    assert preview["applied"] is False
    assert calls == []


def test_deploy_apply_and_rollback(tmp_path: Path):
    project = _project(tmp_path / "app", "static")
    calls = []

    def remote(command: str) -> dict:
        calls.append(command)
        return {"ok": True, "exit_code": 0, "stderr": ""}

    def uploader(local: Path, remote_path: str) -> None:
        calls.append(remote_path)
        assert local.is_file()

    first = apply_plan(project, app_name="site", server="lab", confirmed=True, release_id="20261125030000", remote=remote, uploader=uploader)
    assert first["applied"] is True
    second = apply_plan(project, app_name="site", server="lab", confirmed=True, release_id="20261125040000", remote=remote, uploader=uploader)
    assert second["state"]["previous"] == "20261125030000"
    refused = apply_rollback("lab", "site", confirmed=False, remote=remote)
    assert refused["needs_confirm"] is True
    assert refused["applied"] is False
    before = len(calls)
    rolled = apply_rollback("lab", "site", confirmed=True, remote=remote)
    assert rolled["applied"] is True
    assert len(calls) == before + 1
    assert "20261125030000" in calls[-1]
    risk, _reason = classify_command(calls[-1])
    assert risk != Risk.HARD_DENY


def test_schedule_backup_prompt_and_history():
    backup = add_job(name="nightly", kind="backup", cron="0 3 * * *", server="lab")
    assert is_due(backup, WHEN)
    assert not is_due(backup, WHEN.replace(minute=5))
    seen = []

    def remote(server, command: str) -> dict:
        seen.append((server.name, command))
        return {"ok": True, "stderr": ""}

    config = AppConfig(servers=[ServerConfig(name="lab", host="10.0.0.8", user="ubuntu")])
    outcome = run_job(backup, config, when=WHEN, remote=remote)
    assert outcome["ok"] is True
    assert seen[0][0] == "lab"
    assert "tar -C /var/lib/genius-coder" in seen[0][1]
    assert classify_command(seen[0][1])[0] != Risk.HARD_DENY
    assert history()[-1]["name"] == "nightly"
    assert not is_due(load_jobs()[0], WHEN)
    prompt = add_job(name="ask", kind="prompt", cron="* * * * *", prompt="总结昨天的告警")
    text = run_job(prompt, config, when=WHEN, prompter=lambda value: "已完成：" + value)
    assert "总结昨天的告警" in text["summary"]
    ran = tick(config, when=WHEN.replace(minute=1), remote=remote, prompter=lambda value: value)
    assert any(item["name"] == "ask" for item in ran)
    registered = register_windows_task(confirmed=False)
    assert registered["applied"] is False
    assert "schtasks" in registered["argv"]


def test_review_ranks_findings_and_hook_waits(tmp_path: Path):
    ruff = parse_ruff(json.dumps([{"filename": "a.py", "message": "unused", "code": "F401", "location": {"row": 3}}]))
    eslint = parse_eslint(json.dumps([{"filePath": "a.js", "messages": [{"severity": 2, "line": 1, "ruleId": "no-eval", "message": "eval"}]}]))
    semgrep = parse_semgrep(json.dumps({"results": [{"path": "a.py", "check_id": "python.lang.security", "start": {"line": 2}, "extra": {"severity": "ERROR", "message": "危险"}}]}))
    model = parse_model_review('说明\n```json\n[{"severity":"critical","file":"a.py","line":9,"title":"注入","detail":"拼接了命令"}]\n```')
    ranked = rank_findings(ruff + eslint + semgrep + model)
    assert ranked[0]["severity"] == "critical"
    assert ranked[0]["source"] == "model"
    assert blocking(ranked, "high") is True
    assert blocking(ruff, "high") is False
    project = tmp_path / "repo"
    project.mkdir()
    (project / ".git").mkdir()
    pending = install_hook(project, confirmed=False)
    assert pending["needs_confirm"] is True
    assert not (project / ".git" / "hooks" / "pre-commit").exists()
    installed = install_hook(project, confirmed=True)
    assert installed["applied"] is True
    assert "genius-coder review run --fail-on high" in Path(installed["path"]).read_text(encoding="utf-8")
    report = review(project, model=lambda _diff: "[]", finder=lambda _name: None, runner=lambda argv, _cwd: {"stdout": ""})
    assert report["ok"] is True
    assert "ruff" in report["missing_tools"]


def test_release_version_follows_the_tag(monkeypatch):
    monkeypatch.delenv("GITHUB_REF", raising=False)
    monkeypatch.delenv("GITHUB_REF_NAME", raising=False)
    assert release_version("0.6.0") == "0.6.0"
    monkeypatch.setenv("GITHUB_REF", "refs/tags/v0.7.0")
    monkeypatch.setenv("GITHUB_REF_NAME", "v0.7.0")
    assert release_version("0.6.0") == "0.7.0"


def test_web_deploy_preview_does_not_require_ssh(tmp_path: Path):
    _project(tmp_path / "web", "python")
    client = TestClient(create_app(provider_factory=lambda _config: None))
    response = client.post("/api/deploy/preview", json={"app": "api", "server": "lab", "workspace": str(tmp_path / "web"), "domain": "api.example.com"})
    assert response.status_code == 200
    body = response.json()
    assert body["stack"] == "python"
    assert body["needs_confirm"] is True
    assert body["applied"] is False
    page = client.get("/")
    assert 'data-view="deploy"' in page.text
    assert 'data-view="schedule"' in page.text
    assert 'data-view="review"' in page.text
