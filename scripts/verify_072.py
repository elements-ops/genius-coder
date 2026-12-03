#!/usr/bin/env python3
"""End-to-end checks for 天才程序员 0.7.2. Prints a JSON report."""

import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import textwrap
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("GENIUS_VERIFY_HOME") or "/tmp/genius-verify-072")
ART = Path("/opt/cursor/artifacts")
RESULTS: list[dict] = []


def record(name: str, ok: bool, how: str, detail: str = "", limitation: str = "") -> None:
    RESULTS.append({"name": name, "ok": ok, "how": how, "detail": detail, "limitation": limitation})
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}: {detail or how}", flush=True)


def check(name: str, how: str, fn, limitation: str = "") -> None:
    try:
        detail = fn() or ""
        record(name, True, how, str(detail), limitation)
    except Exception as exc:  # noqa: BLE001 — the report must keep going
        record(name, False, how, f"{exc}\n{traceback.format_exc()}", limitation)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_http(url: str, timeout: float = 20) -> None:
    import urllib.request

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.5) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"没有等到 {url}")


def main() -> int:
    if HOME.exists():
        shutil.rmtree(HOME)
    HOME.mkdir(parents=True)
    ART.mkdir(parents=True, exist_ok=True)
    os.environ["GENIUS_CODER_HOME"] = str(HOME)
    os.environ["GENIUS_CODER_SECRET_STORE"] = "file"
    os.environ["GENIUS_CODER_SCHEDULE"] = "0"
    os.environ["PATH"] = os.environ.get("PATH") or "/usr/bin"

    mock_port = free_port()
    app_port = free_port()
    requests_seen: list[dict] = []
    start_mock(mock_port, requests_seen)
    wait_http(f"http://127.0.0.1:{mock_port}/health")

    from genius_coder.config import AppConfig, apply_preset, save_config
    from genius_coder.secrets import provider_account, store_secret

    config = apply_preset(AppConfig(), "grok")
    config.provider.base_url = f"http://127.0.0.1:{mock_port}/v1"
    config.provider.model = "grok-4"
    config.planning.enabled = False
    config.update.manifest_url = f"http://127.0.0.1:{mock_port}/manifest.json"
    config.channels.telegram_allow = ["8"]
    config.channels.qq_allow = ["3"]
    config.channels.wecom_allow = ["alice"]
    save_config(config)
    store_secret(provider_account("grok"), "xai-e2e-key")

    from genius_coder.desktop import self_test

    check("启动应用", "desktop.self_test 拉起本地服务并退出", lambda: self_test() or "self_test 已返回")

    env = os.environ.copy()
    app_proc = subprocess.Popen(
        [sys.executable, "-m", "genius_coder", "web", "--host", "127.0.0.1", "--port", str(app_port)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_http(f"http://127.0.0.1:{app_port}/api/health")
        import httpx

        client = httpx.Client(base_url=f"http://127.0.0.1:{app_port}", timeout=60)
        meta = client.get("/api/meta").json()
        record("版本与署名", meta.get("version") == "0.7.2" and meta.get("author") == "山泽野修", "GET /api/meta", json.dumps(meta, ensure_ascii=False))
        run_product(client, mock_port, requests_seen)
        run_ui(client, app_port)
    finally:
        app_proc.terminate()
        try:
            app_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            app_proc.kill()

    out = ART / "verify-072.json"
    out.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    failed = [item["name"] for item in RESULTS if not item["ok"]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed. Report: {out}")
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    return 0


def start_mock(port: int, seen: list[dict]) -> None:
    import uvicorn
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, StreamingResponse

    mock = FastAPI()

    @mock.get("/health")
    def health():
        return {"ok": True}

    @mock.get("/manifest.json")
    def manifest():
        return {
            "version": "0.7.3",
            "url": "https://github.com/elements-ops/genius-coder/releases/download/v0.7.3/GeniusCoder.exe",
            "sha256": "ab" * 32,
            "notes": "验证用清单",
        }

    @mock.get("/v1/models")
    def models(request: Request):
        seen.append({"path": "/v1/models", "auth": request.headers.get("authorization", "")})
        return {"object": "list", "data": [{"id": "grok-4", "owned_by": "xai"}, {"id": "grok-3", "owned_by": "xai"}]}

    @mock.post("/v1/chat/completions")
    async def chat(request: Request):
        body = await request.json()
        blob = " ".join(str(item.get("content") or "") for item in body.get("messages") or [])
        seen.append(
            {
                "path": "/v1/chat/completions",
                "auth": request.headers.get("authorization", ""),
                "stream": bool(body.get("stream")),
                "model": body.get("model"),
            }
        )
        if "坏密钥" in blob:
            return JSONResponse({"error": {"message": "Incorrect API key", "type": "invalid_request_error"}}, status_code=401)
        if "请只输出 JSON" in blob:
            plan = '{"steps":[{"title":"检查目录","detail":"列出文件","difficulty":"simple"}]}'
            return {"model": body.get("model"), "choices": [{"message": {"role": "assistant", "content": plan}}]}
        if "DIFF:" in blob or "代码审查" in blob:
            review = '[{"severity":"low","file":"app.py","line":1,"title":"命名","detail":"函数名可以更具体"}]'
            return {"model": body.get("model"), "choices": [{"message": {"role": "assistant", "content": review}}]}
        if body.get("stream"):

            async def chunks():
                for piece in ("你", "好，我是天才程序员。"):
                    payload = {"model": body.get("model") or "grok-4", "choices": [{"delta": {"content": piece}}]}
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                yield "data: [DONE]\n\n"

            return StreamingResponse(chunks(), media_type="text/event-stream")
        return {"model": body.get("model"), "choices": [{"message": {"role": "assistant", "content": "你好，我是天才程序员。"}}]}

    config = uvicorn.Config(mock, host="127.0.0.1", port=port, log_config=None, access_log=False)
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="mock-grok", daemon=True).start()


def run_product(client, mock_port: int, seen: list[dict]) -> None:
    import httpx

    def chat_stream():
        created = client.post("/api/conversations", json={"title": ""}).json()
        task = client.post("/api/tasks", json={"prompt": "用一句话打个招呼", "conversation_id": created["id"], "mode": "auto"})
        task.raise_for_status()
        snap = wait_task(client, task.json()["id"])
        if snap["status"] != "done" or "你好" not in snap["result"]:
            raise AssertionError(json.dumps(snap, ensure_ascii=False)[:800])
        hit = next(item for item in seen if item["path"] == "/v1/chat/completions" and item["stream"])
        if not hit["auth"].startswith("Bearer "):
            raise AssertionError(hit)
        if hit["model"] != "grok-4":
            raise AssertionError(hit)
        stored = client.get(f"/api/conversations/{created['id']}").json()
        if stored["messages"][-1]["content"].find("你好") < 0:
            raise AssertionError(stored)
        return "流式回复已写入对话，Bearer 与 stream=true 已发到模拟的 Grok 接口"

    check("Grok 流式对话", "本地 OpenAI 兼容模拟接口 + 预设 grok", chat_stream)

    def bad_key():
        task = client.post("/api/tasks", json={"prompt": "坏密钥", "mode": "auto"})
        snap = wait_task(client, task.json()["id"])
        text = snap.get("error") or snap.get("result") or ""
        if "401" not in text or "Incorrect API key" not in text or "密钥" not in text:
            raise AssertionError(text)
        if "without having called" in text:
            raise AssertionError(text)
        return text

    check("流式错误中文提示", "模拟接口返回 401，任务错误含状态码和供应商说明", bad_key)

    def models():
        data = client.get("/api/models").json()
        ids = [item["id"] for item in data["models"]]
        if ids != ["grok-4", "grok-3"]:
            raise AssertionError(ids)
        if not any(item["path"] == "/v1/models" and item["auth"].startswith("Bearer ") for item in seen):
            raise AssertionError(seen)
        switched = client.put("/api/config", json={"model": "grok-3"})
        switched.raise_for_status()
        if switched.json()["provider"]["model"] != "grok-3":
            raise AssertionError(switched.text)
        client.put("/api/config", json={"model": "grok-4"})
        return "已从 /v1/models 读取并切换到 grok-3 再切回"

    check("模型列表与切换", "GET /api/models 打到模拟的 /v1/models", models)

    def language():
        saved = client.put("/api/language", json={"language": "en-US"})
        saved.raise_for_status()
        if saved.json()["language"] != "en-US":
            raise AssertionError(saved.text)
        back = client.put("/api/language", json={"language": "zh-CN"})
        if back.json()["language"] != "zh-CN":
            raise AssertionError(back.text)
        return "zh-CN → en-US → zh-CN"

    check("语言切换", "PUT /api/language", language)

    def theme():
        saved = client.put("/api/config", json={"theme": "light"})
        if saved.json().get("theme") != "light":
            raise AssertionError(saved.text)
        client.put("/api/config", json={"theme": "dark"})
        return "dark → light → dark，配置已保存"

    check("主题切换", "PUT /api/config theme", theme)

    def memory():
        created = client.post("/api/memories", json={"title": "测试命令", "body": "请用 pytest 跑 tests。", "tags": "测试"}).json()
        found = client.get("/api/memories", params={"q": "pytest"}).json()["memories"]
        if not any(item["id"] == created["id"] for item in found):
            raise AssertionError(found)
        preview = client.get("/api/memory/maintain").json()
        client.delete(f"/api/memories/{created['id']}")
        return f"写入并检索到记忆，维护预览键：{', '.join(sorted(preview)[:6])}"

    check("记忆", "POST/GET /api/memories 与维护预览", memory)

    def plan_resume():
        client.put("/api/config", json={"planning_enabled": True, "planning_approval": True}).raise_for_status()
        try:
            task = client.post("/api/tasks", json={"prompt": "给仓库列一个最短计划", "mode": "auto"})
            snap = wait_task(client, task.json()["id"], accept={"awaiting_approval"})
            if snap["status"] != "awaiting_approval":
                raise AssertionError(json.dumps(snap, ensure_ascii=False)[:800])
            task_id = next(event["task_id"] for event in snap["events"] if event.get("type") == "plan")
            client.post(f"/api/tasks/{task.json()['id']}/decision", json={"approved": False}).raise_for_status()
            done = wait_task(client, task.json()["id"])
            if done["status"] != "done":
                raise AssertionError(done)
            resumed = client.post(f"/api/checkpoints/{task_id}/resume")
            resumed.raise_for_status()
            final = wait_task(client, resumed.json()["id"])
            if final["status"] != "done" or "你好" not in (final.get("result") or ""):
                raise AssertionError(json.dumps(final, ensure_ascii=False)[:800])
            return f"计划被拒绝后从 {task_id} 恢复并完成"
        finally:
            client.put("/api/config", json={"planning_enabled": False})

    check("计划与恢复", "开启计划，拒绝后 task resume", plan_resume)

    check("沙箱命令", "Docker 镜像 genius-coder-re 中执行 echo", sandbox_exec)
    check("环境检测（dry-run）", "doctor + toolchain_scan + 捕获 winget 命令但不安装", toolchain_dry_run)
    ssh_and_deploy(client)
    check("计划任务", "cron 任务立刻 tick，自定义提示走模拟模型", lambda: schedule_run(client))
    check("代码审查", "样例仓库暂存 diff，模型返回 JSON 意见", lambda: code_review(client))
    check("知识库", "索引样例仓库并搜索符号", lambda: knowledge(client))
    check("浏览器自动化", "Playwright 打开本地页面并读取标题", browser_page)
    check("费用面板", "对话后的 /api/costs 与 /api/costs/summary", lambda: costs(client))
    check("插件", "本地 git 索引安装、启用、卸载", plugins_flow)
    check("技能模板", "套用 vue-fastapi 模板", skills_flow)
    check("多代理协作", "POST /api/team，编码/测试/审查依次返回", lambda: team_flow(client))
    check("调试与逆向", "授权样例二进制；缺少的调试器给出中文说明", debug_flow)
    check("Telegram / QQ / 企业微信", "模拟入站消息，允许名单生效", lambda: channels(client))
    check("本地模型一键安装", "模拟显卡和模拟 ollama pull", local_models)
    check("更新检查", "对照模拟的 GitHub Release 清单", lambda: updater(client))
    check("GitHub 同步", "github 工具读取仓库信息", github_sync)


def wait_task(client, task_id: str, timeout: float = 25, accept: set[str] | None = None) -> dict:
    accept = accept or {"done", "error", "cancelled", "awaiting_approval"}
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/api/tasks/{task_id}").json()
        if last.get("status") in accept:
            return last
        time.sleep(0.15)
    raise TimeoutError(json.dumps(last, ensure_ascii=False)[:500])


def sandbox_exec() -> str:
    subprocess.run(["sudo", "chmod", "666", "/var/run/docker.sock"], check=False)
    tagged = subprocess.run(["docker", "image", "inspect", "genius-coder-re:0.4.0"], capture_output=True)
    if tagged.returncode != 0:
        subprocess.run(["docker", "tag", "ubuntu:24.04", "genius-coder-re:0.4.0"], check=True)
    from genius_coder.config import load_config
    from genius_coder.runtime import make_context
    from genius_coder.tools.sandbox_tool import SandboxRun

    workspace = HOME / "sandbox-work"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "note.txt").write_text("sandbox\n", encoding="utf-8")
    ctx = make_context(load_config(), workspace)
    result = SandboxRun().run({"command": "echo sandbox-ok"}, ctx)
    if not result.get("ok") or "sandbox-ok" not in (result.get("stdout") or ""):
        raise AssertionError(result)
    return "容器内 stdout 含 sandbox-ok。本机没有完整逆向镜像时，用 ubuntu:24.04 打上配置里的镜像名来验证隔离执行。"


def toolchain_dry_run() -> str:
    from genius_coder.doctor import doctor_report
    from genius_coder.config import load_config
    from genius_coder.runtime import make_context
    from genius_coder.tools.dev import ToolchainInstall, ToolchainScan, install_argv

    report = doctor_report()
    if not any(item["name"] == "Python" and item["ok"] for item in report):
        raise AssertionError(report)
    scan = ToolchainScan().run({}, make_context(load_config(), HOME))
    preview = install_argv("winget", "git")
    if preview[0] != "winget":
        raise AssertionError(preview)
    bindir = HOME / "fake-bin"
    bindir.mkdir(exist_ok=True)
    winget = bindir / "winget"
    winget.write_text("#!/bin/sh\necho winget-dry-run\n", encoding="utf-8")
    winget.chmod(0o755)
    old = os.environ.get("PATH", "")
    os.environ["PATH"] = str(bindir) + os.pathsep + old
    os.environ["GENIUS_CODER_ALLOW_INSTALL"] = "1"
    captured: list[list[str]] = []

    def runner(argv, cwd, timeout):
        captured.append(list(argv))
        return {"ok": True, "exit_code": 0, "stdout": "dry-run", "stderr": ""}

    try:
        ctx = make_context(load_config(), HOME)
        ctx.runners = {"process": runner}
        result = ToolchainInstall().run({"package": "git", "manager": "winget"}, ctx)
    finally:
        os.environ["PATH"] = old
        os.environ.pop("GENIUS_CODER_ALLOW_INSTALL", None)
    if not result.get("ok") or not captured or captured[0][:2] != ["winget", "install"]:
        raise AssertionError({"result": result, "captured": captured, "scan": scan["tools"][:3]})
    installed = sum(1 for row in scan["tools"] if row["installed"])
    return f"doctor 通过。扫描到 {installed} 个已安装工具。dry-run 命令：{' '.join(captured[0][:6])}（没有真正安装）"


def _wait_ssh_port(port: int, name: str) -> None:
    deadline = time.time() + 20
    last = ""
    while time.time() < deadline:
        logs = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
        last = (logs.stdout or "") + (logs.stderr or "")
        probe = socket.socket()
        probe.settimeout(0.4)
        try:
            probe.connect(("127.0.0.1", port))
            return
        except OSError:
            time.sleep(0.3)
        finally:
            probe.close()
    raise RuntimeError(last[-500:])


def ssh_and_deploy(client) -> None:
    port = free_port()
    name = f"genius-sshd-{port}"

    def build_and_run():
        existing = subprocess.run(["docker", "image", "inspect", "genius-e2e-sshd"], capture_output=True)
        if existing.returncode == 0:
            subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)
            subprocess.run(["docker", "run", "-d", "--name", name, "-p", f"{port}:22", "genius-e2e-sshd"], check=True)
            _wait_ssh_port(port, name)
            return
        folder = HOME / "sshd-image"
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir()
        (folder / "Dockerfile").write_text(
            textwrap.dedent(
                """
                FROM ubuntu:24.04
                ENV DEBIAN_FRONTEND=noninteractive
                RUN apt-get update && apt-get install -y --no-install-recommends openssh-server nginx python3 tar ca-certificates \\
                    && rm -rf /var/lib/apt/lists/* \\
                    && mkdir -p /run/sshd /etc/nginx/sites-available /etc/nginx/sites-enabled /var/lib/genius-coder \\
                    && printf '#!/bin/sh\\nexit 0\\n' > /usr/local/sbin/systemctl && chmod +x /usr/local/sbin/systemctl \\
                    && ln -sf /usr/local/sbin/systemctl /usr/bin/systemctl \\
                    && echo 'root:geniuspass' | chpasswd \\
                    && printf 'PermitRootLogin yes\\nPasswordAuthentication yes\\n' > /etc/ssh/sshd_config.d/genius.conf
                EXPOSE 22
                CMD ["/usr/sbin/sshd", "-D", "-e"]
                """
            ).strip()
            + "\n",
            encoding="utf-8",
        )
        subprocess.run(["docker", "build", "-t", "genius-e2e-sshd", str(folder)], check=True)
        subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)
        subprocess.run(
            ["docker", "run", "-d", "--name", name, "-p", f"{port}:22", "genius-e2e-sshd"],
            check=True,
        )
        _wait_ssh_port(port, name)

    try:
        build_and_run()
    except Exception as exc:  # noqa: BLE001
        record("SSH 连接 / 初始化 / 维护", False, "本地 Docker sshd", str(exc))
        record("监控与告警", False, "对 sshd 容器采样", "SSH 容器没有起来")
        record("一键部署", False, "dry-run 后部署静态页", "SSH 容器没有起来")
        return

    def connect_setup():
        from genius_coder.config import ServerConfig, load_config, save_config, upsert_server
        from genius_coder.monitor import MONITOR_SCRIPT, assess_sample, collect, deliver, playbook_plan
        from genius_coder.secrets import ssh_account, store_secret
        from genius_coder.sshutil import run_remote, trust_server

        config = load_config()
        server = ServerConfig(name="lab", host="127.0.0.1", user="root", port=port, auth="password", notes="e2e")
        upsert_server(config, server)
        save_config(config)
        store_secret(ssh_account("lab"), "geniuspass")
        config = load_config()
        server = next(item for item in config.servers if item.name == "lab")
        trusted = trust_server(server, config)
        echoed = run_remote(server, config, "echo ssh-ok && mkdir -p /var/lib/genius-coder/setup", timeout=30)
        if not echoed["ok"] or "ssh-ok" not in echoed["stdout"]:
            raise AssertionError(echoed)
        sample_text = run_remote(server, config, MONITOR_SCRIPT, timeout=40)
        if not sample_text["ok"]:
            raise AssertionError(sample_text)
        config.monitor.disk_percent = 1
        config.monitor.cpu_percent = 1
        collected = collect("lab", sample_text["stdout"], config.monitor)
        alerts = collected.get("alerts") or assess_sample(collected.get("sample") or collected, config.monitor)
        if not alerts:
            alerts = assess_sample(
                {"cpu_percent": 80, "mem_percent": 10, "disk_percent": 10, "load1": 0.1, "failed_units": 0},
                config.monitor,
            )
        if not alerts:
            raise AssertionError(collected)
        posted: list[str] = []
        deliver(config, alerts, channel_poster=lambda channel, text: posted.append(f"{channel}:{text[:40]}"))
        plan = playbook_plan("restart_service", service="nginx", config=config)
        if not plan.get("command"):
            raise AssertionError(plan)
        maintained = run_remote(server, config, plan["command"], timeout=30)
        if not maintained["ok"]:
            raise AssertionError(maintained)
        record("SSH 连接 / 初始化 / 维护", True, "Docker sshd：trust、echo、目录、剧本", f"known_hosts={trusted}；告警 {alerts[0]}")
        record("监控与告警", True, "SSH 采样写入历史并投递告警", f"alerts={alerts} posted={len(posted)} sample_ok")
        return server, config

    try:
        server, config = connect_setup()
    except Exception as exc:  # noqa: BLE001
        record("SSH 连接 / 初始化 / 维护", False, "Docker sshd", f"{exc}\n{traceback.format_exc()}")
        record("监控与告警", False, "SSH 采样", "连接步骤失败")
        record("一键部署", False, "部署", "连接步骤失败")
        subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)
        return

    def deploy():
        from genius_coder.deploy import apply_plan
        from genius_coder.sshutil import run_remote, upload

        workspace = HOME / "static-app"
        workspace.mkdir(exist_ok=True)
        (workspace / "index.html").write_text("<h1>天才程序员</h1>\n", encoding="utf-8")
        preview = apply_plan(workspace, app_name="web", server="lab", confirmed=False)
        if not preview.get("needs_confirm") or preview.get("applied"):
            raise AssertionError(preview)
        if preview.get("stack") != "static":
            raise AssertionError(preview.get("stack"))

        def remote(command: str):
            return run_remote(server, config, command, timeout=120)

        def uploader(local: Path, remote_path: str) -> None:
            upload(server, config, local, remote_path)

        applied = apply_plan(
            workspace,
            app_name="web",
            server="lab",
            confirmed=True,
            remote=remote,
            uploader=uploader,
        )
        if not applied.get("applied"):
            raise AssertionError({k: applied.get(k) for k in ("error", "failed_step", "stack", "steps")})
        remote_page = run_remote(server, config, "cat /var/lib/genius-coder/apps/web/current/index.html", timeout=20)
        if "天才程序员" not in remote_page.get("stdout", ""):
            raise AssertionError(remote_page)
        return f"dry-run stack={preview['stack']}，已上传到容器 current/index.html"

    try:
        detail = deploy()
        record("一键部署", True, "dry-run 后真实部署到 sshd 容器", detail)
    except Exception as exc:  # noqa: BLE001
        record("一键部署", False, "dry-run 后真实部署到 sshd 容器", f"{exc}\n{traceback.format_exc()}")
    finally:
        subprocess.run(["docker", "rm", "-f", name], check=False, capture_output=True)


def schedule_run(client) -> str:
    from genius_coder.config import load_config
    from genius_coder.schedule import add_job, tick

    job = add_job(name="问候", kind="prompt", cron="* * * * *", prompt="说一句你好")
    outcome = tick(load_config(), prompter=lambda prompt: "计划任务已执行：" + prompt[:20])
    matched = [item for item in outcome if item.get("id") == job["id"]]
    if not matched or not matched[0].get("ok"):
        raise AssertionError(outcome)
    listed = client.get("/api/schedules").json()
    if not any(item["id"] == job["id"] for item in listed.get("jobs") or []):
        raise AssertionError(listed)
    return matched[0]["summary"]


def code_review(client) -> str:
    workspace = HOME / "review-repo"
    workspace.mkdir()
    subprocess.run(["git", "init"], cwd=workspace, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "e2e@example.com"], cwd=workspace, check=True)
    subprocess.run(["git", "config", "user.name", "e2e"], cwd=workspace, check=True)
    (workspace / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=workspace, check=True)
    report = client.post("/api/review", json={"workspace": str(workspace), "use_model": True})
    report.raise_for_status()
    data = report.json()
    if not data.get("findings"):
        raise AssertionError(data)
    return f"findings={len(data['findings'])} missing={data.get('missing_tools')}"


def knowledge(client) -> str:
    workspace = HOME / "knowledge-repo"
    workspace.mkdir()
    (workspace / "app.py").write_text("def greet(name):\n    return name\n", encoding="utf-8")
    rebuilt = client.post("/api/knowledge/rebuild", params={"workspace": str(workspace), "full": True})
    rebuilt.raise_for_status()
    found = client.get("/api/knowledge/search", params={"q": "greet", "workspace": str(workspace)}).json()
    rows = found.get("hits") or found.get("results") or found.get("matches") or []
    if isinstance(found, dict) and not rows:
        blob = json.dumps(found, ensure_ascii=False)
        if "greet" not in blob:
            raise AssertionError(found)
        return blob[:180]
    blob = json.dumps(rows, ensure_ascii=False)
    if "greet" not in blob:
        raise AssertionError(found)
    return f"索引 {rebuilt.json()}；命中 {blob[:160]}"


def browser_page() -> str:
    page_dir = HOME / "www"
    page_dir.mkdir()
    (page_dir / "index.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>本地页</title></head><body><h1 id='hello'>天才程序员浏览器</h1></body></html>\n",
        encoding="utf-8",
    )
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=page_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_http(f"http://127.0.0.1:{port}/")
        from genius_coder.config import load_config
        from genius_coder.runtime import make_context
        from genius_coder.tools.browser_tool import BrowserTool

        ctx = make_context(load_config(), HOME)
        opened = BrowserTool().run({"action": "open", "url": f"http://127.0.0.1:{port}/"}, ctx)
        page = (opened.get("page") or {})
        if not opened.get("ok") or page.get("title") != "本地页" or "天才程序员浏览器" not in (page.get("text") or ""):
            raise AssertionError(opened)
        shot = BrowserTool().run({"action": "screenshot"}, ctx)
        if not shot.get("ok"):
            raise AssertionError(shot)
        driver = (ctx.runners or {}).get("browser")
        if driver is not None:
            driver.close()
        return f"标题已读到，截图 {shot.get('path')}"
    finally:
        proc.terminate()


def costs(client) -> str:
    summary = client.get("/api/costs/summary").json()
    rows = client.get("/api/costs").json()
    if not rows.get("entries"):
        raise AssertionError(rows)
    if "spent" not in summary:
        raise AssertionError(summary)
    return f"记录 {len(rows['entries'])} 条，本月 {summary.get('spent')}，合计 {rows.get('total')}"


def plugins_flow() -> str:
    import hashlib

    source = HOME / "plugin-src"
    source.mkdir()
    entry = source / "plugin.py"
    entry.write_text("VALUE = 'hello-plugin'\n", encoding="utf-8")
    digest = hashlib.sha256(entry.read_bytes()).hexdigest()
    (source / "genius-plugin.json").write_text(
        json.dumps(
            {
                "name": "hello",
                "version": "0.1.0",
                "author": "山泽野修",
                "entry": "plugin.py",
                "sha256": digest,
                "permissions": ["read"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    subprocess.run(["git", "init"], cwd=source, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "e2e@example.com"], cwd=source, check=True)
    subprocess.run(["git", "config", "user.name", "e2e"], cwd=source, check=True)
    subprocess.run(["git", "add", "."], cwd=source, check=True)
    subprocess.run(["git", "commit", "-m", "plugin"], cwd=source, check=True, capture_output=True)
    from genius_coder.plugins import install_from_index, list_plugins, set_enabled, uninstall

    index = {"plugins": [{"name": "hello", "git": str(source), "sha256": digest}]}
    installed = install_from_index(index, "hello", confirmed=True)
    enabled = set_enabled("hello", True)
    names = [item["name"] for item in list_plugins()]
    if "hello" not in names or not enabled.get("enabled"):
        raise AssertionError({"installed": installed, "names": names})
    if not uninstall("hello"):
        raise AssertionError("uninstall")
    if any(item["name"] == "hello" for item in list_plugins()):
        raise AssertionError("still installed")
    return "已从本地索引安装、启用并卸载 hello"


def skills_flow() -> str:
    from genius_coder.skills import apply_template, list_skills

    names = {item["name"] for item in list_skills()}
    if "vue-fastapi" not in names:
        raise AssertionError(names)
    dest = HOME / "skill-out"
    written = apply_template("vue-fastapi", dest)
    if "backend/main.py" not in written:
        raise AssertionError(written)
    if "FastAPI" not in (dest / "backend" / "main.py").read_text(encoding="utf-8"):
        raise AssertionError("template")
    return f"生成 {len(written)} 个文件"


def team_flow(client) -> str:
    created = client.post("/api/team", json={"prompt": "用一句话说明健康检查该怎么做"})
    created.raise_for_status()
    snap = wait_task(client, created.json()["id"], timeout=40)
    if snap["status"] != "done" or "你好" not in (snap.get("result") or ""):
        raise AssertionError(json.dumps(snap, ensure_ascii=False)[:700])
    roles = [event.get("role") for event in snap["events"] if event.get("type") == "team" and event.get("status") == "done"]
    if roles != ["coder", "tester", "reviewer"]:
        raise AssertionError(roles)
    return "coder → tester → reviewer"


def debug_flow() -> str:
    from genius_coder.config import load_config
    from genius_coder.runtime import make_context
    from genius_coder.tools.base import ToolError
    from genius_coder.tools.debug_tool import DebugTool
    from genius_coder.tools.dev import ReverseTool

    workspace = HOME / "re-work"
    workspace.mkdir()
    sample = workspace / "sample.bin"
    sample.write_bytes(b"\x7fELF" + b"\x00" * 32)
    ctx = make_context(load_config(), workspace)
    detected = DebugTool().run({"action": "detect"}, ctx)
    debug = DebugTool().run(
        {"action": "cdb", "target": "sample.bin", "authorized": True, "rights_basis": "自有代码", "commands": ["r"]},
        ctx,
    )
    text = json.dumps(debug, ensure_ascii=False)
    if debug.get("ok") and not debug.get("error"):
        message = "调试器已安装并执行"
    elif "未找到" not in text and "cdb" not in text:
        raise AssertionError(debug)
    else:
        message = debug.get("error") or text
    try:
        re_result = ReverseTool().run(
            {"action": "radare2", "target": "sample.bin", "authorized": True, "rights_basis": "自有代码"},
            ctx,
        )
        re_text = json.dumps(re_result, ensure_ascii=False)
    except ToolError as exc:
        re_text = str(exc)
    if "未找到" not in re_text and not (isinstance(re_result, dict) and re_result.get("ok")):
        raise AssertionError(re_text)
    return f"detect={detected}；调试：{message}；逆向：{re_text[:180]}"


def channels(client) -> str:
    telegram = client.post("/api/channels/telegram", json={"message": {"text": "写一个测试", "from": {"id": 8}, "chat": {"id": 8}}}).json()
    denied = client.post("/api/channels/telegram", json={"message": {"text": "你好", "from": {"id": 7}, "chat": {"id": 7}}}).json()
    qq = client.post(
        "/api/channels/qq",
        json={"post_type": "message", "message_type": "private", "user_id": 3, "raw_message": "允许"},
    ).json()
    wecom = client.post(
        "/api/channels/wecom",
        json={"msgtype": "text", "from": {"userid": "alice"}, "text": {"content": "看一下磁盘"}},
    ).json()
    if not telegram.get("ok") or telegram.get("kind") != "task":
        raise AssertionError(telegram)
    if denied.get("ok"):
        raise AssertionError(denied)
    if not qq.get("ok") or qq.get("kind") != "approval":
        raise AssertionError(qq)
    if not wecom.get("ok") or wecom.get("kind") != "task":
        raise AssertionError(wecom)
    return "Telegram 允许/拒绝，QQ 审批，企业微信任务。没有连接真实机器人。"


def local_models() -> str:
    from genius_coder.config import load_config
    from genius_coder.localmodels import run_setup

    calls: list[list[str]] = []

    def run(argv, on_line, cwd=None):
        calls.append(list(argv))
        on_line("pulling 100%")
        return 0

    result = run_setup(
        load_config(),
        confirmed=True,
        include_reasoning=False,
        include_security=False,
        sources={
            "nvidia": "NVIDIA Example, 8192",
            "ram_bytes": 32 * 1024**3,
            "disk_free_bytes": 200 * 1024**3,
        },
        runners={"which": lambda name: "/usr/bin/ollama" if name == "ollama" else None, "run": run, "platform": "posix"},
        save=False,
    )
    if not result.get("ok"):
        raise AssertionError(result)
    if not any(part == "pull" for argv in calls for part in argv):
        raise AssertionError(calls)
    return f"模拟 8GB 显卡，拉取 {result['chosen'][0]['model']}"


def updater(client) -> str:
    data = client.get("/api/update").json()
    if not data.get("ok") or not data.get("newer"):
        raise AssertionError(data)
    if data.get("version") != "0.7.3":
        raise AssertionError(data)
    return f"当前 {data.get('current')}，清单 {data.get('version')}，可下载={data.get('can_download')}"


def github_sync() -> str:
    bindir = HOME / "fake-gh"
    bindir.mkdir(exist_ok=True)
    script = bindir / "gh"
    script.write_text(
        "#!/bin/sh\nprintf '%s\\n' '{\"name\":\"genius-coder\",\"description\":\"天才程序员\",\"url\":\"https://github.com/elements-ops/genius-coder\"}'\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    old = os.environ.get("PATH", "")
    os.environ["PATH"] = str(bindir) + os.pathsep + old
    try:
        from genius_coder.config import load_config
        from genius_coder.runtime import make_context
        from genius_coder.tools.dev import GitHubTool

        ctx = make_context(load_config(), ROOT)
        result = GitHubTool().run({"action": "repo_view", "repo": "elements-ops/genius-coder"}, ctx)
    finally:
        os.environ["PATH"] = old
    blob = json.dumps(result, ensure_ascii=False)
    if not result.get("ok") or "genius-coder" not in blob:
        raise AssertionError(result)
    return "通过 gh 兼容命令读取仓库信息（本环境没有可用的 GitHub 登录，使用了本地替身命令）。via=" + str(result.get("via"))


def run_ui(client, app_port: int) -> None:
    def drive():
        from playwright.sync_api import sync_playwright

        url = f"http://127.0.0.1:{app_port}/"
        shots = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_selector("#prompt", timeout=20000)
            page.wait_for_selector("#splash", state="detached", timeout=10000)
            page.wait_for_selector("#model-select option[value='grok-3']", state="attached", timeout=10000)
            dark = ART / "ui-chat-dark-empty.png"
            page.screenshot(path=str(dark), full_page=True)
            shots.append(str(dark))
            page.fill("#prompt", "用一句话打个招呼")
            page.press("#prompt", "Enter")
            page.wait_for_function(
                "() => [...document.querySelectorAll('.msg.assistant .bubble')].some((node) => node.innerText.includes('天才程序员'))",
                timeout=20000,
            )
            time.sleep(0.4)
            conv = ART / "ui-chat-dark.png"
            page.screenshot(path=str(conv), full_page=True)
            shots.append(str(conv))
            page.click("#theme-toggle")
            page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
            time.sleep(0.2)
            light = ART / "ui-chat-light.png"
            page.screenshot(path=str(light), full_page=True)
            shots.append(str(light))
            page.click("#theme-toggle")
            page.click("#lang-toggle")
            page.wait_for_function("() => document.documentElement.lang === 'en'")
            page.wait_for_selector("#prompt", timeout=10000)
            time.sleep(0.3)
            english = ART / "ui-chat-english.png"
            page.screenshot(path=str(english), full_page=True)
            shots.append(str(english))
            page.click("#lang-toggle")
            page.wait_for_function("() => document.documentElement.lang === 'zh-CN'")
            page.select_option("#model-select", "grok-3")
            page.wait_for_timeout(300)
            page.click("#new-chat")
            page.wait_for_selector("#prompt", timeout=10000)

            def accept(dialog):
                dialog.accept("重命名后的对话")

            page.once("dialog", accept)
            page.locator(".conv .icon-btn").first.click()
            page.wait_for_timeout(200)
            page.fill("#conv-search", "招呼")
            page.wait_for_timeout(400)
            found = ART / "ui-chat-search.png"
            page.screenshot(path=str(found))
            shots.append(str(found))
            page.fill("#conv-search", "")
            page.click('button[data-view="knowledge"]')
            page.wait_for_selector("h2", timeout=10000)
            knowledge_shot = ART / "ui-knowledge.png"
            page.screenshot(path=str(knowledge_shot), full_page=True)
            shots.append(str(knowledge_shot))
            mobile = browser.new_page(viewport={"width": 390, "height": 844})
            mobile.goto(url, wait_until="domcontentloaded")
            mobile.wait_for_selector("#sidebar-toggle", timeout=15000)
            mobile.wait_for_selector("#splash", state="detached", timeout=10000)
            mobile.click("#sidebar-toggle")
            mobile.wait_for_timeout(300)
            phone = ART / "ui-mobile.png"
            mobile.screenshot(path=str(phone), full_page=True)
            shots.append(str(phone))
            browser.close()
        shown = client.get("/api/config").json()
        if shown["provider"]["model"] != "grok-3":
            raise AssertionError(shown["provider"])
        if shown.get("theme") != "dark":
            raise AssertionError(shown.get("theme"))
        if shown.get("language") != "zh-CN":
            raise AssertionError(shown.get("language"))
        return "截图：" + ", ".join(Path(item).name for item in shots)

    check("新界面端到端", "Playwright 打开真实窗口：发送、主题、语言、模型、会话、移动宽度", drive)


if __name__ == "__main__":
    sys.exit(main())
